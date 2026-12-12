"""Backend test fixtures.

Integration tests run against a real Postgres database: DOTRIX_TEST_DATABASE_URL
if set, otherwise DOTRIX_DATABASE_URL (from .env) with the database name
swapped to `dotrix_test`. Each run creates its own database named after that one
(`dotrix_test_<random>`) and drops it at the end, so runs in different checkouts (or
side by side in one) never drop each other's database mid-test. The schema is migrated
once per session with Alembic and cloned into a fresh database per test. Clones
isolate tests while still letting the app, runner, and test use independent sessions.
"""
from __future__ import annotations

import asyncio
import os
import uuid
from collections.abc import AsyncIterator, Awaitable, Callable, Iterator
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlparse

import pytest
from alembic import command
from alembic.config import Config
from arq import create_pool
from arq.connections import RedisSettings
from cryptography.fernet import Fernet
from httpx import ASGITransport, AsyncClient
from sqlalchemy import make_url, text
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, create_async_engine

from dotrix_backend.core.crypto import Secrets
from dotrix_backend.core.email import OutboxEmailSender, get_email_sender
from dotrix_backend.core.jobs import InlineJobs, JobContext
from dotrix_backend.core.settings import Settings, get_database_settings
from dotrix_backend.core.storage import MemoryBlobStorage, get_storage, optional_storage
from dotrix_backend.db.session import create_sessionmaker
from dotrix_backend.jobs import JOBS
from dotrix_backend.main import create_app
from dotrix_backend.modules.identity.auth.schemas import TermsVersion
from dotrix_backend.modules.intelligence.agents.llm import ModelUnavailable
from dotrix_backend.modules.intelligence.agents.runner import AgentRunner
from dotrix_backend.modules.knowledge.code.checkouts import CodeCheckouts
from dotrix_backend.modules.workspace.workspaces.models import Membership, Role
from dotrix_engine.testing import ScriptedModel, ScriptedServer

BACKEND_DIR = Path(__file__).resolve().parents[1]
# For tests that never open a connection; no credentials.
UNUSED_DATABASE_URL = "postgresql+asyncpg://localhost/unused"


def resolve_test_database_url() -> str:
    """This run's own database: the configured test database's name plus a random suffix."""
    if url := os.environ.get("DOTRIX_TEST_DATABASE_URL"):
        base = make_url(url)
    else:
        base = make_url(get_database_settings().database_url).set(database="dotrix_test")
    run_database = f"{base.database}_{uuid.uuid4().hex[:8]}"
    return base.set(database=run_database).render_as_string(hide_password=False)


async def _admin(url: str, *statements: str) -> None:
    admin = create_async_engine(make_url(url).set(database="postgres"), isolation_level="AUTOCOMMIT")
    async with admin.connect() as conn:
        for statement in statements:
            await conn.execute(text(statement))
    await admin.dispose()


@pytest.fixture(scope="session")
def migrated_database() -> Iterator[str]:
    """This run's database at Alembic head, dropped afterwards. Sync, so Alembic can run its
    own loop."""
    url = resolve_test_database_url()
    name = make_url(url).database
    asyncio.run(_admin(url, f'CREATE DATABASE "{name}"'))
    try:
        config = Config(str(BACKEND_DIR / "alembic.ini"))
        config.set_main_option("script_location", str(BACKEND_DIR / "migrations"))
        # "%" must be escaped for ConfigParser (passwords may contain it).
        config.set_main_option("sqlalchemy.url", url.replace("%", "%%"))
        config.attributes["configure_logger"] = False
        command.upgrade(config, "head")
        yield url
    finally:
        # Only this run ever connects to it, so forcing out leftover connections is safe.
        asyncio.run(_admin(url, f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)'))


@pytest.fixture
async def engine(migrated_database: str) -> AsyncIterator[AsyncEngine]:
    """Clone the migrated template per test; FX uses separate concurrent DB sessions."""
    template = make_url(migrated_database)
    name = f"dotrix_case_{uuid.uuid4().hex}"
    url = template.set(database=name).render_as_string(hide_password=False)
    await _admin(url, f'CREATE DATABASE "{name}" TEMPLATE "{template.database}"')
    # A test accidentally holding an open transaction must fail rather than hang CI.
    engine = create_async_engine(url, connect_args={"server_settings": {"lock_timeout": "10s"}})
    try:
        yield engine
    finally:
        await engine.dispose()
        await _admin(url, f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)')


@pytest.fixture
async def db_session(engine: AsyncEngine) -> AsyncIterator[AsyncSession]:
    async with create_sessionmaker(engine)() as session:
        yield session


def make_settings(database_url: str = UNUSED_DATABASE_URL, **overrides: Any) -> Settings:
    """Explicit test settings, so tests never depend on a developer's .env or CI secrets."""
    return Settings(
        env="test",
        log_json=False,
        database_url=database_url,
        jwt_secret="test-only-jwt-secret-not-used-anywhere-else",  # type: ignore[arg-type]
        app_url="http://app.test",
        email_backend="console",
        default_model="anthropic:claude-sonnet-5",
        # Tests that check limits install a limiter themselves (`rate_limited` fixture).
        rate_limits="off",
        # No real embedding calls; search tests install a fake embedder.
        embedding_model="",
        # Not offered unless a test sets it up (a developer's .env may have it).
        github_client_id=None,
        github_client_secret=None,
        # No real web searches (a developer's .env may have a SearXNG key).
        **overrides,
    )


@pytest.fixture
async def client() -> AsyncIterator[AsyncClient]:
    """HTTP client for endpoints that don't touch the database."""
    app = create_app(make_settings())
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
        yield c


REDIS_URL = os.environ.get("DOTRIX_TEST_REDIS_URL", "redis://127.0.0.1:6379/15")


@pytest.fixture
async def redis() -> AsyncIterator[Any]:
    """An arq Redis pool on $DOTRIX_TEST_REDIS_URL (or local database 15); the test is
    skipped if Redis isn't reachable. Use unique key prefixes / queue names per test."""
    try:
        pool = await create_pool(RedisSettings.from_dsn(REDIS_URL), retry=0)
        await pool.ping()
    except Exception as exc:  # noqa: BLE001
        pytest.skip(f"Redis not reachable at {REDIS_URL}: {exc}")
    yield pool
    await pool.aclose()


@pytest.fixture
def outbox() -> OutboxEmailSender:
    return OutboxEmailSender()


@pytest.fixture
def storage() -> MemoryBlobStorage:
    return MemoryBlobStorage()


class AgentScript:
    """What the agents' model will say in this test: `agent_script.say("hi", tool_call(...))`."""

    def __init__(self) -> None:
        self.servers: tuple[ScriptedServer, ...] = ()
        self.model: ScriptedModel | None = None
        self.specialist: ScriptedModel | None = None
        self.models_used: list[str | None] = []  # the model each run (or check) asked for
        self.keys_used: list[dict | None] = []  # the workspace keys each was given

    def say(self, *replies: object) -> ScriptedModel:
        self.model = ScriptedModel.of(*replies)  # type: ignore[arg-type]
        return self.model

    def specialists_say(self, *replies: object) -> ScriptedModel:
        """A separate (cheaper) model for the specialists and summaries."""
        self.specialist = ScriptedModel.of(*replies)  # type: ignore[arg-type]
        return self.specialist

    def factory(self, project: object, model: str | None = None, keys: dict | None = None,
                *, agent: str = "pm", child: bool = False):
        from dotrix_backend.modules.intelligence.agents.fx_pilot import _Connection

        self.models_used.append(model)
        self.keys_used.append(keys)
        if self.model is None:
            raise ModelUnavailable("No API key for the test model")
        if not self.servers:
            usage = {"input_tokens": 1, "output_tokens": 1}
            self.servers = (
                ScriptedServer(lambda _: self.model, default_usage=usage),
                ScriptedServer(lambda _: self.specialist or self.model, default_usage=usage),
            )
        server = self.servers[int(child)]
        return _Connection((model or "test:scripted").partition(":")[2], server.url, "fake-test-key")

    def close(self) -> None:
        for server in self.servers:
            server.close()


@pytest.fixture
def agent_script() -> Iterator[AgentScript]:
    script = AgentScript()
    try:
        yield script
    finally:
        script.close()


@pytest.fixture
def checkouts(tmp_path: Path) -> CodeCheckouts:
    """Connected repos' checkouts, in a folder of the test's own; set `.remote` to fetch."""
    return CodeCheckouts(tmp_path / "code", None, max_bytes=50_000_000)


@pytest.fixture
async def db_client(
    engine: AsyncEngine,
    outbox: OutboxEmailSender,
    storage: MemoryBlobStorage,
    agent_script: AgentScript,
    checkouts: CodeCheckouts,
) -> AsyncIterator[AsyncClient]:
    """HTTP client and FX runner use independent sessions in the same isolated test database."""
    app = create_app(make_settings(engine.url.render_as_string(hide_password=False),
                                   encryption_key=Fernet.generate_key().decode()))
    app.state.sessionmaker = sessions = create_sessionmaker(engine)
    app.dependency_overrides[get_email_sender] = lambda: outbox
    app.dependency_overrides[get_storage] = lambda: storage
    app.dependency_overrides[optional_storage] = lambda: storage

    # Inline: jobs and runs finish (or pause) before the request that started them returns.
    app.state.checkouts = checkouts
    app.state.runner = runner = AgentRunner(
        session_factory=sessions,
        model_factory=agent_script.factory,
        inline=True,
        checkouts=checkouts,
        secrets=app.state.secrets,
        settings=app.state.settings,
    )
    app.state.jobs = InlineJobs(
        JobContext(sessions, app.state.settings, outbox, storage, checkouts=checkouts, runner=runner), JOBS
    )
    runner.jobs = app.state.jobs
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
        try:
            yield c
        finally:
            await app.state.runner.shutdown()


@pytest.fixture
def admin_without_two_factor(db_client: AsyncClient, monkeypatch: pytest.MonkeyPatch) -> None:
    """These admin tests exercise the unencrypted setup; dedicated MFA tests use app encryption."""
    monkeypatch.setattr(db_client._transport.app.state, "secrets", Secrets(None))


class SignedUp:
    """A user created through the API, with their tokens and auth header."""

    def __init__(self, body: dict[str, Any], password: str) -> None:
        self.user = body["user"]
        self.id: str = body["user"]["id"]
        self.email: str = body["user"]["email"]
        self.password = password
        self.tokens = body["tokens"]
        self.headers = {"Authorization": f"Bearer {self.tokens['access_token']}"}


@pytest.fixture
def signup(db_client: AsyncClient) -> Callable[..., Awaitable[SignedUp]]:
    async def _signup(
        email: str = "ada@example.com", password: str = "correct horse battery", name: str = "Ada"
    ) -> SignedUp:
        res = await db_client.post(
            "/v1/auth/signup", json={"email": email, "password": password, "display_name": name, "terms_version": TermsVersion.CURRENT}
        )
        assert res.status_code == 201, res.text
        return SignedUp(res.json(), password)

    return _signup


@pytest.fixture
def email_token(outbox: OutboxEmailSender) -> Callable[[str], str]:
    """Token from the newest emailed link whose path is `path`, e.g. "/verify-email"."""

    def _token(path: str) -> str:
        for message in reversed(outbox.messages):
            for word in message.body.split():
                url = urlparse(word)
                if url.path == path:
                    return parse_qs(url.query)["token"][0]
        raise AssertionError(f"no email with a {path} link")

    return _token


@pytest.fixture
def create_team(db_client: AsyncClient) -> Callable[..., Awaitable[dict[str, Any]]]:
    async def _create(headers: dict[str, str], name: str = "Kunemi") -> dict[str, Any]:
        """An organisation you own (a workspace that can invite people)."""
        res = await db_client.post("/v1/workspaces", json={"name": name}, headers=headers)
        assert res.status_code == 201, res.text
        return res.json()

    return _create


@pytest.fixture
def add_member(db_session: AsyncSession) -> Callable[[str, str, Role], Awaitable[None]]:
    """Insert a membership directly, for tests that aren't about invites."""

    async def _add(workspace_id: str, user_id: str, role: Role) -> None:
        db_session.add(
            Membership(workspace_id=uuid.UUID(workspace_id), user_id=uuid.UUID(user_id), role=role)
        )
        await db_session.commit()

    return _add

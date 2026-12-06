"""The backend for end-to-end (browser) tests: `uv run python apps/backend/scripts/e2e_server.py`.

Recreates a throwaway `dotrix_e2e` database (next to the dev one, or $DOTRIX_E2E_DATABASE_URL),
migrates it, then serves the API on port 8100 with the deterministic "e2e:rules" model, so
agent runs need no API key and always behave the same. Never point this at real data.
"""
from __future__ import annotations

import asyncio
import json
import os
import subprocess
import sys
from pathlib import Path

from cryptography.fernet import Fernet
from sqlalchemy import text
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import create_async_engine

from dotrix_backend.core.settings import Settings, get_database_settings

BACKEND = Path(__file__).resolve().parents[1]
PORT = os.environ.get("DOTRIX_E2E_PORT", "8100")
WEB_URL = os.environ.get("DOTRIX_E2E_WEB_URL", "http://localhost:3100")


def e2e_database_url() -> str:
    if url := os.environ.get("DOTRIX_E2E_DATABASE_URL"):
        return url
    dev = make_url(get_database_settings().database_url)
    return dev.set(database="dotrix_e2e").render_as_string(hide_password=False)


async def recreate(url: str) -> None:
    target = make_url(url)
    assert target.database and target.database.endswith("_e2e"), "refusing to reset a non-e2e database"
    admin = create_async_engine(target.set(database="postgres"), isolation_level="AUTOCOMMIT")
    async with admin.connect() as conn:
        await conn.execute(text(f'DROP DATABASE IF EXISTS "{target.database}" WITH (FORCE)'))
        await conn.execute(text(f'CREATE DATABASE "{target.database}"'))
    await admin.dispose()


def main() -> None:
    url = e2e_database_url()
    asyncio.run(recreate(url))
    env = {
        **os.environ,
        "DOTRIX_DATABASE_URL": url,
        "DOTRIX_E2E_MODELS": "true",
        # The browser fixtures script libfx responses and exercise its existing conversations.
        "DOTRIX_ONE_AGENT_ACP": "false",
        "DOTRIX_DEFAULT_MODEL": "e2e:rules",
        # Switch models in-place without a real provider; keep normal catalog entries for setup tests.
        "DOTRIX_MODELS": json.dumps(["e2e:rules", "e2e:alternate", *Settings.model_fields["models"].default]),
        "DOTRIX_APP_URL": WEB_URL,
        "DOTRIX_CORS_ORIGINS": f'["{WEB_URL}"]',
        "DOTRIX_LOG_JSON": "false",
        # Every test signs up a fresh account from the same machine (backend tests cover limits).
        "DOTRIX_RATE_LIMITS": "off",
        # Test sign-ups mustn't reach a real email provider, even if .env configures one.
        "DOTRIX_EMAIL_BACKEND": "console",
        # A canned web: no SearXNG calls with a developer's key.
        "DOTRIX_SEARCH_PROVIDER": "fake",
        # Search by keywords only: no embedding calls with a developer's key.
        "DOTRIX_EMBEDDING_MODEL": "",
        # Tests cover the not-set-up states: a developer's GitHub config must not leak in.
        "DOTRIX_GITHUB_APP_ID": "",
        "DOTRIX_GITHUB_APP_SLUG": "",
        "DOTRIX_GITHUB_APP_PRIVATE_KEY_PATH": "",
        "DOTRIX_GITHUB_WEBHOOK_SECRET": "",
        "DOTRIX_GITHUB_CLIENT_ID": "",
        "DOTRIX_GITHUB_CLIENT_SECRET": "",
        # Only used if no secret is configured (e.g. CI); this server holds throwaway data.
        # A fresh key each run (the database is thrown away too): organisations' model keys.
        "DOTRIX_ENCRYPTION_KEY": Fernet.generate_key().decode(),
        "DOTRIX_JWT_SECRET": os.environ.get("DOTRIX_JWT_SECRET") or "e2e-only-secret-for-throwaway-test-data",
    }
    subprocess.run([sys.executable, "-m", "alembic", "upgrade", "head"], cwd=BACKEND, env=env, check=True)
    print(f"e2e backend: {make_url(url).database} on :{PORT}", flush=True)
    raise SystemExit(
        subprocess.call([sys.executable, "-m", "dotrix_backend.serve", "--port", PORT], env=env)
    )


if __name__ == "__main__":
    main()

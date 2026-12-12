"""Coding runs (step 5c): asked for, approved, run in a sandbox, pushed to a new branch, and
opened as a PR. GitHub's API is faked (conftest.FakeGitHub), the repo is a local git repo, and the
"sandbox" is the local one with a scripted fx ACP driver in place of the real CLI."""
import asyncio
import base64
import dataclasses
import json
import shlex
import subprocess
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from cryptography.fernet import Fernet
from httpx import AsyncClient
from pydantic import SecretStr
from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError

from apps.backend.scripts.reconcile_code_sessions import reconcile
from apps.backend.tests.integration.test_runtime_tools import (
    nova_pilot_world,  # noqa: F401 (fixture)
)
from dotrix_backend.core.crypto import Secrets
from dotrix_backend.modules.execution.coding.models import (
    CodingRepositoryBinding,
    CodingRun,
    CodingRunner,
    CodingRunStatus,
    CodingSession,
    PrState,
)
from dotrix_backend.modules.execution.coding.recovery import recover_uncertain_runs
from dotrix_backend.modules.execution.coding.runner import (
    _LEASE,
    SHOTS_LIST,
    CodingWorker,
    _ReconciliationRequired,
)
from dotrix_backend.modules.execution.coding.sandbox import ExecResult, LocalSandbox, LocalSession
from dotrix_backend.modules.execution.coding.warm import WarmPool
from dotrix_backend.modules.execution.service import expire_coding_leases
from dotrix_backend.modules.integrations.connectors.github_app import get_github_app
from dotrix_backend.modules.integrations.connectors.models import ConnectedRepo
from dotrix_engine.testing import tool_call


def _git_bytes(root: Path, *args: str) -> bytes:
    return subprocess.run(["git", "-C", str(root), *args], check=True, capture_output=True).stdout


def _git(root: Path, *args: str) -> str:
    return subprocess.run(["git", "-C", str(root), *args], check=True, capture_output=True, text=True).stdout.strip()


class ScriptedClaude:
    """Stands in for `node /opt/dotrix/fx-acp.mjs`: makes `edits` in the repo and prints fx events."""

    def __init__(self) -> None:
        self.edits: dict[str, str | bytes] = {}
        self.result = "Added refunds to the payment provider and a test; pytest passes."
        self.input_tokens: int = 1000
        self.output_tokens: int = 200
        self.error: str | None = None
        self.stop_reason: str = "end_turn"
        self.briefs: list[str] = []
        self.argv: list[str] = []
        self.env: dict[str, str] = {}
        self.checks: list[list[str]] = []
        self.check_events: list[dict] = []

    def lines(self) -> list[str]:
        count = max(len(self.edits), 1)
        events: list[dict[str, Any]] = [{"type": "started", "model": "fx-test", "resumed": False}]
        for path in self.edits:
            events.append({"type": "text", "text": f"Editing {path}"})
            events.append({"type": "tool", "id": f"t-{path}", "name": "edit_file",
                           "input": {"path": f"/sandbox/repo/{path}"}})
        events.extend(self.check_events)
        if self.error:
            events.append({"type": "done", "stopReason": "end_turn", "usage": {
                "inputTokens": self.input_tokens * count, "outputTokens": self.output_tokens * count}})
            events.append({"type": "error", "message": self.error})
        elif self.stop_reason != "end_turn":
            events.append({"type": "done", "stopReason": self.stop_reason, "usage": {
                "inputTokens": self.input_tokens * count, "outputTokens": self.output_tokens * count}})
        else:
            events.append({"type": "done", "stopReason": "end_turn", "final": self.result, "usage": {
                "inputTokens": self.input_tokens * count, "outputTokens": self.output_tokens * count}})
        return [json.dumps(e) + "\n" for e in events]


def _fx(argv: list[str]) -> list[str] | None:
    """fx driver's own arguments in a command, after any `env -- VAR=val ...` wrapper."""
    if argv[:1] == ["env"] and "--" in argv:
        argv = argv[argv.index("--") + 1:]
        while argv and "=" in argv[0] and not argv[0].startswith("-"):
            argv = argv[1:]
    if len(argv) >= 2 and argv[0] == "node" and argv[1].endswith("fx-acp.mjs"):
        return argv
    return None


class ScriptedSession(LocalSession):
    def __init__(self, root: Path, env: dict[str, str], agent: ScriptedClaude) -> None:
        super().__init__(root, env)
        self.agent = agent

    async def exec(self, argv, *, stdin=None, on_line=None, timeout, cancel=None) -> ExecResult:
        # Simulate the runtime below the enforced wrapper; its syscall boundary has a separate test.
        if argv[:2] == ["python3", "-c"] and "Landlock" in argv[2]:
            argv = argv[3:]
        if argv[:2] == ["sh", "-c"] and len(argv) > 6 and argv[4] == "/opt/dotrix/mcp-check.mjs":
            argv = argv[6:]  # MCP startup wrapper has a separate real-engine regression test
        if _fx(argv) is None:
            return await super().exec(argv, stdin=stdin, on_line=on_line, timeout=timeout, cancel=cancel)
        self.agent.argv, self.agent.env = argv, dict(self.env)
        self.agent.briefs.append((stdin or b"").decode())
        for path, text in self.agent.edits.items():
            target = self.root / "repo" / path
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(text) if isinstance(text, bytes) else target.write_text(text)  # bytes: not UTF-8 text
        for index, command in enumerate(self.agent.checks):
            checked = await super().exec(command, timeout=timeout, cancel=cancel)
            ref = f"check-{index}"
            self.agent.check_events.extend([
                {"type": "tool", "id": ref, "name": "shell", "input": {"command": shlex.join(command)}},
                {"type": "tool_result", "id": ref, "status": "failed" if checked.code != 0 else "completed",
                 "output": checked.stdout + checked.stderr},
            ])
            assert checked.code == 0, checked.stderr
        for line in self.agent.lines():
            assert on_line is not None
            await on_line(line)
        return ExecResult(code=0, stdout="", stderr="")


class ScriptedSandbox(LocalSandbox):
    def __init__(self, agent: ScriptedClaude) -> None:
        self.agent = agent
        self.opened = 0

    async def open(self, run_id, source, tool, model_key):
        self.opened += 1
        session = await super().open(run_id, source, tool, model_key)
        assert isinstance(session, LocalSession)
        return ScriptedSession(session.root, session.env, self.agent)


async def _approve(
    db_client: AsyncClient, base: str, run: dict, headers: dict, *, requester_headers: dict | None = None,
) -> dict:
    """Approve a turn; in Manual its checked changes then wait (`changes_ready`), and are accepted too."""
    for _ in range(2):
        res = await db_client.post(f"{base}/coding/runs/{run['id']}/decision", json={"decision": "approve"}, headers=headers)
        assert res.status_code == 200, res.text
        read = (await db_client.get(f"{base}/coding/runs/{run['id']}", headers=requester_headers or headers)).json()
        if read["status"] != "changes_ready":
            break
    return read


@pytest.fixture
def origin(tmp_path: Path) -> Path:
    """kunemi/api on "GitHub"."""
    root = tmp_path / "origin"
    root.mkdir()
    _git(root, "init", "-q", "-b", "main")
    (root / "src").mkdir()
    (root / "src/payments.py").write_text("class PaymentProvider:\n    pass\n")
    _git(root, "add", "-A")
    _git(root, "-c", "user.email=a@b.c", "-c", "user.name=A", "commit", "-qm", "first")
    _git(root, "config", "receive.denyCurrentBranch", "refuse")
    return root


@pytest.fixture
def claude() -> ScriptedClaude:
    return ScriptedClaude()


async def _save_key(client: AsyncClient, headers, provider: str, key: str) -> None:
    response = await client.put(f"/v1/me/model-keys/{provider}", json={"api_key": key}, headers=headers)
    assert response.status_code == 200, response.text


@pytest.fixture
async def coding(db_client: AsyncClient, github, github_world, origin: Path, claude: ScriptedClaude, request, signup):
    """Ada (owner) and Cat (member); KUN connected to kunemi/api; coding on, with fx."""
    app = db_client._transport.app  # type: ignore[attr-defined]
    settings = app.state.settings
    client = app.dependency_overrides[get_github_app]()
    app.state.runner.github = client
    github.branch_heads = _heads(origin)
    settings.coding_sandbox = "local"
    settings.coding_agent = "fx"
    settings.encryption_key = SecretStr(Fernet.generate_key().decode())
    app.state.secrets = app.state.runner.secrets = Secrets.from_settings(settings)
    settings.github_app_id, settings.github_app_slug = "4242", "dotrix-test"
    settings.github_app_private_key = SecretStr(client.private_key)
    if getattr(request, "param", None) == "personal":
        ada = await signup()
        [workspace] = (await db_client.get("/v1/workspaces", headers=ada.headers)).json()
        ws = f"/v1/workspaces/{workspace['id']}"
        kun = (await db_client.post(f"{ws}/projects", json={"key": "KUN", "name": "K"}, headers=ada.headers)).json()
        cat = mob = None
    else:
        ada, cat, ws, kun, mob = await github_world()
    for person in (ada, cat) if cat else (ada,):
        await _save_key(db_client, person.headers, "anthropic", "test-anthropic-personal-key-" + str(person.id))
    installation = (await db_client.post(f"{ws}/github/installations", json={"installation_id": 111, "code": "code-1"},
                                          headers=ada.headers)).json()
    connected = await db_client.put(f"{ws}/projects/{kun['id']}/repository",
                                    json={"installation_ref": installation["id"], "github_repo_id": 9001},
                                    headers=ada.headers)
    assert connected.status_code == 200, connected.text

    async def repo_url(ref) -> str:
        assert ref.full_name == "kunemi/api"
        return str(origin)

    sandbox = ScriptedSandbox(claude)
    jobs = app.state.jobs
    jobs.ctx = dataclasses.replace(jobs.ctx, coding=CodingWorker(
        jobs.ctx.session_factory, settings, sandbox, client, repo_url=repo_url, reviewer=app.state.runner,
        secrets=app.state.secrets, pool=WarmPool(3600, 0),  # each turn starts fresh here; the warm sandbox has a test of its own
    ))
    yield ada, cat, ws, kun, mob, sandbox


async def test_an_approved_run_opens_a_pr_on_a_new_branch(
    db_client: AsyncClient, coding, github, origin: Path, claude: ScriptedClaude, agent_script
) -> None:
    ada, cat, ws, kun, _, _ = coding
    base = f"{ws}/projects/{kun['id']}"
    await db_client.put(f"{base}/knowledge/files/requirements/refunds.md", headers=ada.headers,
                        json={"content": "# Refunds\n\nRefund within a week of purchase.\n"})
    story = (await db_client.post(f"{base}/issues", headers=ada.headers, json={
        "type": "story", "title": "Refund a payment", "assignee_user_id": ada.id,
        "description": "Implements requirements/refunds.md.\n\nAcceptance: refund() returns the amount.",
    })).json()

    availability = (await db_client.get(f"{base}/coding", headers=cat.headers)).json()
    expected = {"available": True, "agent": "fx", "sandbox": "local", "reason": None,
                "local_available": False, "local_runner": None,
                "local_reason": "Run `dotrix runner` in a checkout of KUN on your computer first"}
    assert {name: availability[name] for name in expected} == expected
    assert availability["default_tool"] == "fx" and availability["local_tools"] == []
    assert {tool["agent"]: tool["available"] for tool in availability["tools"]} == {"fx": True}
    # Members can use Codes on issues assigned to them.
    assert (await db_client.post(f"{base}/coding/issues/{story['key']}/runs", json={},
                                 headers=cat.headers)).status_code == 403

    started = await db_client.post(f"{base}/coding/issues/{story['key']}/runs", headers=ada.headers,
                                   json={"note": "Keep it small."})
    assert started.status_code == 201, started.text
    run = started.json()
    assert run["status"] == "awaiting_approval" and run["agent"] == "fx" and run["can_decide"]
    assert "Acceptance: refund() returns the amount." in run["brief"] and "Keep it small." in run["brief"]
    assert "Refund within a week of purchase." in run["brief"]  # the requirement it implements, as data
    again = await db_client.post(f"{base}/coding/issues/{story['key']}/runs", json={}, headers=ada.headers)
    assert again.status_code == 409 and again.json()["type"].endswith("/coding_busy")
    # Sessions are private like conversations: Cat (who may neither approve nor see Ada's) gets nothing.
    assert (await db_client.get(f"{base}/coding/runs/{run['id']}", headers=cat.headers)).status_code == 404
    assert (await db_client.get(f"{base}/coding/runs", headers=cat.headers)).json() == []
    assert (await db_client.get(f"{ws}/coding/sessions", headers=cat.headers)).json() == []
    assert (await db_client.post(f"{base}/coding/runs/{run['id']}/decision", json={"decision": "approve"},
                                 headers=cat.headers)).status_code == 404

    claude.edits = {
        "src/payments.py": "class PaymentProvider:\n    def refund(self, amount):\n        return amount\n",
        "tests/test_refund.py": "def test_refund():\n    assert True\n",
    }
    agent_script.say("Looks right: refund() returns the amount, and there's a test. Ready to merge.")
    done = await db_client.post(f"{base}/coding/runs/{run['id']}/decision", json={"decision": "approve"},
                                headers=ada.headers)
    assert done.status_code == 200, done.text
    # Manual: the turn's checked changes wait for a person; nothing has reached GitHub yet.
    ready = (await db_client.get(f"{base}/coding/runs/{run['id']}", headers=ada.headers)).json()
    assert ready["status"] == "changes_ready" and ready["can_decide"] and ready["branch"] is None, ready
    assert {f["path"] for f in ready["files_changed"]} == {"src/payments.py", "tests/test_refund.py"}
    assert ready["summary"].startswith("Added refunds") and github.pulls == []
    assert _git(origin, "branch", "--list", "dotrix/*") == ""
    [waiting] = (await db_client.get(f"{ws}/notifications", params={"kind": "approval"}, headers=ada.headers)).json()[:1]
    assert waiting["title"].startswith("Changes ready for") and not waiting["resolved"], waiting
    accepted = await db_client.post(f"{base}/coding/runs/{run['id']}/decision", json={"decision": "approve"},
                                    headers=ada.headers)
    assert accepted.status_code == 200, accepted.text
    run = (await db_client.get(f"{base}/coding/runs/{run['id']}", headers=ada.headers)).json()
    assert run["status"] == "pr_opened" and run["accepted_by_id"] == ada.id and run["can_revert"], run
    assert run["pr_number"] == 1 and run["pr_url"] == "https://github.com/kunemi/api/pull/1"
    assert run["branch"].startswith(f"dotrix/{story['key'].lower()}-refund-a-payment-")
    assert {f["path"] for f in run["files_changed"]} == {"src/payments.py", "tests/test_refund.py"}
    assert run["summary"].startswith("Added refunds") and run["input_tokens"] == 2000
    assert "Edited src/payments.py" in [e["text"] for e in run["events"]]

    # The branch is on the remote with the agent's change; the default branch is untouched.
    assert _git(origin, "show", f"{run['branch']}:src/payments.py").endswith("return amount")
    assert _git(origin, "rev-parse", "main") == run["base_sha"] != run["commit_sha"]
    assert _git(origin, "rev-parse", run["branch"]) == run["commit_sha"]
    [pr] = github.pulls
    assert pr["head"] == run["branch"] and pr["base"] == "main" and pr["title"] == f"{story['key']}: Refund a payment"
    # The token was for this repo only, with push and PR rights; the agent never had it.
    # (then Juno's review is posted on the PR with a token that may only comment there)
    assert github.token_requests[-2:] == [
        {"repository_ids": [9001], "permissions": {"metadata": "read", "contents": "write", "pull_requests": "write"}},
        {"repository_ids": [9001], "permissions": {"metadata": "read", "contents": "read", "pull_requests": "write"}},
    ]
    assert github.reviews and github.reviews[0]["event"] == "COMMENT"
    assert set(claude.env) == {"PATH", "HOME", "LANG", "ANTHROPIC_API_KEY"}
    assert claude.env["ANTHROPIC_API_KEY"] == "test-anthropic-personal-key-" + str(ada.id)
    fx_argv = _fx(claude.argv)
    assert fx_argv is not None and fx_argv[:2] == ["node", "/opt/dotrix/fx-acp.mjs"]
    assert "--base-url" in fx_argv and "https://api.anthropic.com/v1" in fx_argv

    # The human assignee keeps the issue, with the PR linked for review.
    issue = (await db_client.get(f"{base}/issues/{story['key']}", headers=ada.headers)).json()
    assert issue["status"] == "review" and issue["assignee_agent"] is None and issue["assignee_user_id"] == ada.id
    assert {"kind": "pr", "url": run["pr_url"], "title": "PR #1: Refund a payment"} in issue["links"]

    # The Reviewer read the PR in a conversation of its own.
    review = (await db_client.get(f"{base}/agent/runs/{run['review_run_id']}", headers=ada.headers)).json()
    assert review["status"] == "completed" and review["reply"].startswith("Looks right")
    assert "src/payments.py (+2 -1)" in review["message"] and "<repo_content" in review["message"]
    assert "## Definition of done" in review["message"] and "Added refunds" in review["message"]  # Kai's report
    assert "read review-a-backend-change, security-review, threat-model-a-feature with read_skill" in review["message"]

    actions = [e["action"] for e in (await db_client.get(f"{ws}/audit", headers=ada.headers)).json()]
    assert {"coding.requested", "coding.approved", "coding.changes_ready", "coding.changes_accepted",
            "coding.pr_opened"} <= set(actions)

    # Ada hears how her turn ended, with its session to open; Cat, who didn't ask, doesn't.
    [ended] = (await db_client.get(f"{ws}/notifications", params={"kind": "coding"}, headers=ada.headers)).json()
    assert ended["title"] == f"Kai's turn on {story['key']} is on PR #1" and ended["actor_agent"] == "fx"
    assert ended["coding_session_id"] == run["session_id"] and ended["issue_key"] == story["key"]
    assert (await db_client.get(f"{ws}/notifications", params={"kind": "coding"}, headers=cat.headers)).json() == []


async def test_an_approver_can_approve_another_members_team_coding_run(
    db_client: AsyncClient, coding, claude: ScriptedClaude
) -> None:
    ada, cat, ws, kun, _, _ = coding
    base = f"{ws}/projects/{kun['id']}"
    # A Team member with approval rights can approve a run they could not start.
    assert (await db_client.patch(ws, json={"member_permissions": ["agents:approve"]}, headers=ada.headers)).status_code == 200
    story = (await db_client.post(f"{base}/issues", headers=ada.headers, json={"type": "task", "title": "Refund a payment"})).json()
    run = (await db_client.post(f"{base}/coding/issues/{story['key']}/runs", json={}, headers=ada.headers)).json()
    assert (await db_client.post(f"{base}/coding/issues/{story['key']}/runs", json={},
                                 headers=cat.headers)).status_code in (403, 409)

    claude.edits = {"src/payments.py": "class PaymentProvider:\n    def refund(self, amount):\n        return amount\n"}
    done = await db_client.post(f"{base}/coding/runs/{run['id']}/decision", json={"decision": "approve"}, headers=cat.headers)
    assert done.status_code == 200, done.text
    issue = (await db_client.get(f"{base}/issues/{story['key']}", headers=ada.headers)).json()
    assert issue["assignee_agent"] is None
    # Approval rights do not confer issue-assignment rights.
    other = (await db_client.post(f"{base}/issues", headers=ada.headers, json={"type": "task", "title": "t"})).json()
    refused = await db_client.patch(f"{base}/issues/{other['key']}", json={"assignee_agent": "coding-agent"}, headers=cat.headers)
    assert refused.status_code == 403


async def test_changes_to_dotrix_or_workflows_are_never_pushed(
    db_client: AsyncClient, coding, github, origin: Path, claude: ScriptedClaude
) -> None:
    ada, _, ws, kun, _, _ = coding
    base = f"{ws}/projects/{kun['id']}"
    task = (await db_client.post(f"{base}/issues", json={"type": "task", "title": "Tidy"}, headers=ada.headers)).json()
    claude.edits = {"src/payments.py": "# tidy\n", ".dotrix/requirements/x.md": "# sneaky\n"}
    run = (await db_client.post(f"{base}/coding/issues/{task['key']}/runs", json={}, headers=ada.headers)).json()
    await _approve(db_client, base, run, ada.headers)
    run = (await db_client.get(f"{base}/coding/runs/{run['id']}", headers=ada.headers)).json()
    assert run["status"] == "failed" and ".dotrix/ stays on the platform" in run["error"]
    assert run["branch"] is None and github.pulls == []
    assert _git(origin, "branch", "--list", "dotrix/*") == ""

    # Workflows likewise; and a run that changes nothing ends without a PR.
    claude.edits = {".github/workflows/ci.yml": "on: push\n"}
    run = (await db_client.post(f"{base}/coding/issues/{task['key']}/runs", json={}, headers=ada.headers)).json()
    await _approve(db_client, base, run, ada.headers)
    run = (await db_client.get(f"{base}/coding/runs/{run['id']}", headers=ada.headers)).json()
    assert run["status"] == "failed" and "CI configuration" in run["error"]
    claude.edits = {}
    run = (await db_client.post(f"{base}/coding/issues/{task['key']}/runs", json={}, headers=ada.headers)).json()
    await _approve(db_client, base, run, ada.headers)
    run = (await db_client.get(f"{base}/coding/runs/{run['id']}", headers=ada.headers)).json()
    assert run["status"] == "no_changes" and github.pulls == []


async def test_a_turn_that_writes_the_model_key_is_never_pushed(
    db_client: AsyncClient, coding, github, origin: Path, claude: ScriptedClaude
) -> None:
    """A sandbox can give the agent the person's key in its environment (local, or a placeholder elsewhere): a turn that copies it
    into a file, encoded or not, or into its summary (the PR body) fails before anything is committed."""
    import base64

    ada, _, ws, kun, _, _ = coding
    base = f"{ws}/projects/{kun['id']}"
    key = "test-anthropic-personal-key-" + str(ada.id)
    task = (await db_client.post(f"{base}/issues", json={"type": "task", "title": "Config"}, headers=ada.headers)).json()
    for edits, result in (
        ({"src/config.py": f"API_KEY = {key!r}\n"}, "Added the config."),
        ({"src/config.py": f"API_KEY = {base64.b64encode(key.encode()).decode()!r}\n"}, "Added the config."),
        ({"src/config.py": "API_KEY = None\n"}, f"Added the config; it reads {key} from the environment."),
    ):
        claude.edits, claude.result = edits, result
        run = (await db_client.post(f"{base}/coding/issues/{task['key']}/runs", json={}, headers=ada.headers)).json()
        await _approve(db_client, base, run, ada.headers)
        run = (await db_client.get(f"{base}/coding/runs/{run['id']}", headers=ada.headers)).json()
        assert run["status"] == "failed" and "contain your model key" in run["error"], run
        assert key not in run["error"] and run["branch"] is None
    assert github.pulls == [] and _git(origin, "branch", "--list", "dotrix/*") == ""
    ended = (await db_client.get(f"{ws}/notifications", params={"kind": "coding"}, headers=ada.headers)).json()
    assert len(ended) == 3 and ended[0]["title"] == f"Kai didn't finish {task['key']}"
    assert "contain your model key" in ended[0]["excerpt"] and key not in ended[0]["excerpt"]


async def test_rejecting_stopping_and_when_it_isnt_available(
    db_client: AsyncClient, coding, add_member
) -> None:
    ada, cat, ws, kun, mob, sandbox = coding
    base = f"{ws}/projects/{kun['id']}"
    task = (await db_client.post(f"{base}/issues", json={"type": "task", "title": "Tidy"}, headers=ada.headers)).json()
    run = (await db_client.post(f"{base}/coding/issues/{task['key']}/runs", json={}, headers=ada.headers)).json()
    rejected = await db_client.post(f"{base}/coding/runs/{run['id']}/decision",
                                    json={"decision": "reject", "reason": "Not yet"}, headers=ada.headers)
    assert rejected.json()["status"] == "rejected" and rejected.json()["decision_reason"] == "Not yet"
    assert (await db_client.post(f"{base}/coding/runs/{run['id']}/decision", json={"decision": "approve"},
                                 headers=ada.headers)).status_code == 409

    # Stopped before it starts: whoever asked (Cat, the assignee), or an owner.
    await db_client.patch(f"{base}/issues/{task['key']}", json={"assignee_user_id": cat.id}, headers=ada.headers)
    run = (await db_client.post(f"{base}/coding/issues/{task['key']}/runs", json={}, headers=cat.headers)).json()
    assert run["can_stop"] and run["can_decide"]
    stopped = (await db_client.post(f"{base}/coding/runs/{run['id']}/stop", headers=cat.headers)).json()
    assert stopped["status"] == "stopped" and sandbox.opened == 0
    assert (await db_client.post(f"{base}/coding/runs/{run['id']}/stop", headers=cat.headers)).status_code == 409
    # Cat sees their own turn on the issue, not Ada's (sessions are private, like conversations).
    assert [r["status"] for r in (await db_client.get(f"{base}/coding/runs", params={"issue": task["key"]},
                                                       headers=cat.headers)).json()] == ["stopped"]

    # MOB has no connected repo; epics are too big; nothing runs without a model key.
    mob_task = (await db_client.post(f"{ws}/projects/{mob['id']}/issues", json={"type": "task", "title": "x"},
                                     headers=ada.headers)).json()
    refused = await db_client.post(f"{ws}/projects/{mob['id']}/coding/issues/{mob_task['key']}/runs", json={},
                                   headers=ada.headers)
    assert refused.status_code == 409 and refused.json()["type"].endswith("/coding_unavailable")
    epic = (await db_client.post(f"{base}/issues", json={"type": "epic", "title": "Big"}, headers=ada.headers)).json()
    assert (await db_client.post(f"{base}/coding/issues/{epic['key']}/runs", json={},
                                 headers=ada.headers)).status_code == 422
    await db_client.delete("/v1/me/model-keys/anthropic", headers=ada.headers)
    reason = (await db_client.get(f"{base}/coding", headers=ada.headers)).json()["reason"]
    assert "Connect your own model provider" in reason


async def test_a_running_agent_is_stopped_and_nothing_is_pushed(
    db_client: AsyncClient, coding, github, claude: ScriptedClaude, monkeypatch
) -> None:
    """The worker polls for Stop while the agent works, and kills it."""
    from dotrix_backend.modules.execution.coding import runner as runner_module

    ada, _, ws, kun, _, _ = coding
    base = f"{ws}/projects/{kun['id']}"
    monkeypatch.setattr(runner_module, "STOP_POLL_SECONDS", 0.05)
    task = (await db_client.post(f"{base}/issues", json={"type": "task", "title": "Slow"}, headers=ada.headers)).json()
    run = (await db_client.post(f"{base}/coding/issues/{task['key']}/runs", json={}, headers=ada.headers)).json()
    pressed = asyncio.Event()

    async def stop_requested(self, run_id) -> bool:  # someone pressed Stop while it worked
        return pressed.is_set()

    async def slow_exec(self, argv, *, stdin=None, on_line=None, timeout, cancel=None):
        if _fx(argv) is None:
            return await LocalSession.exec(self, argv, stdin=stdin, on_line=on_line, timeout=timeout, cancel=cancel)
        pressed.set()
        assert cancel is not None
        await asyncio.wait_for(cancel.wait(), 5)
        return ExecResult(code=None, stdout="", stderr="", cancelled=True)

    monkeypatch.setattr(CodingWorker, "stop_requested", stop_requested)
    monkeypatch.setattr(ScriptedSession, "exec", slow_exec)
    await _approve(db_client, base, run, ada.headers)
    run = (await db_client.get(f"{base}/coding/runs/{run['id']}", headers=ada.headers)).json()
    assert run["status"] == "stopped" and run["error"] == "Stopped by a person" and github.pulls == []
    # She stopped it herself: nothing to tell her.
    assert (await db_client.get(f"{ws}/notifications", params={"kind": "coding"}, headers=ada.headers)).json() == []


async def test_with_a_fork_owner_branches_go_to_the_apps_fork(
    db_client: AsyncClient, coding, github, origin: Path, tmp_path: Path, claude: ScriptedClaude, agent_script
) -> None:
    ada, _, ws, kun, _, _ = coding
    base = f"{ws}/projects/{kun['id']}"
    app = db_client._transport.app  # type: ignore[attr-defined]
    app.state.settings.coding_fork_owner = "dotrix-fork"
    fork = tmp_path / "fork"
    _git(tmp_path, "clone", "-q", "--bare", str(origin), str(fork))
    folders = {"kunemi/api": origin, "dotrix-fork/kunemi-api": fork}

    async def repo_url(ref) -> str:
        return str(folders[ref.full_name])

    jobs = app.state.jobs
    jobs.ctx = dataclasses.replace(jobs.ctx, coding=dataclasses.replace(jobs.ctx.coding, repo_url=repo_url))
    task = (await db_client.post(f"{base}/issues", json={"type": "task", "title": "Refunds"}, headers=ada.headers)).json()
    claude.edits = {"src/refunds.py": "def refund(amount):\n    return amount\n"}
    agent_script.say("Fine.", "Fine again.")
    first = (await db_client.post(f"{base}/coding/issues/{task['key']}/runs", json={}, headers=ada.headers)).json()
    first = await _approve(db_client, base, first, ada.headers)
    assert first["status"] == "pr_opened", first

    # The branch is on the fork, not the repo; the PR is the repo's, from the fork's branch.
    assert _git(fork, "rev-parse", first["branch"]) == first["commit_sha"]
    assert first["branch"] not in _git(origin, "branch", "--list")
    # (found again each time the worker takes the turn: once to code, once to push what was accepted)
    assert github.forks == 2 * [{"repo": "kunemi/api", "organization": "dotrix-fork", "name": "kunemi-api",
                                 "default_branch_only": True}]
    assert github.synced == [("dotrix-fork/kunemi-api", "main")]
    [pr] = github.pulls
    assert pr["repo"] == "kunemi/api" and pr["head"] == f"dotrix-fork:{first['branch']}" and not pr["maintainer_can_modify"]
    # The repo's token reads and opens the PR, no more; only the fork's token pushes.
    assert github.token_requests[-4:] == [
        {"repository_ids": [9001], "permissions": {"metadata": "read", "contents": "read", "pull_requests": "write"}},
        {},  # the fork organisation's, to fork
        {"repository_ids": [9700], "permissions": {"metadata": "read", "contents": "write", "pull_requests": "write"}},
        # Juno's review, posted on the upstream PR
        {"repository_ids": [9001], "permissions": {"metadata": "read", "contents": "read", "pull_requests": "write"}},
    ]

    # A follow-up continues on the fork's branch, with the same fork and PR.
    claude.edits = {"src/refunds.py": "def refund(amount):\n    return -amount\n"}
    second = (await db_client.post(f"{base}/coding/sessions/{first['session_id']}/turns",
                                   json={"message": "Negative"}, headers=ada.headers)).json()
    second = await _approve(db_client, base, second, ada.headers)
    assert second["status"] == "pr_opened" and second["base_sha"] == first["commit_sha"]
    assert _git(fork, "rev-parse", f"{first['branch']}~1") == first["commit_sha"]
    assert len(github.pulls) == 1 and len(github.forks) == 4 and len(github.synced) == 1


async def test_a_session_continues_on_its_branch_and_pr(
    db_client: AsyncClient, coding, github, origin: Path, claude: ScriptedClaude, agent_script
) -> None:
    ada, cat, ws, kun, _, _ = coding
    base = f"{ws}/projects/{kun['id']}"
    task = (await db_client.post(f"{base}/issues", json={"type": "task", "title": "Refunds"}, headers=ada.headers)).json()
    claude.edits = {"src/refunds.py": "def refund(amount):\n    return amount\n"}
    agent_script.say("Fine.", "Fine again.")
    first = (await db_client.post(f"{base}/coding/issues/{task['key']}/runs", json={}, headers=ada.headers)).json()
    assert first["session_id"] == first["id"] and first["turn"] == 1 and first["origin"] == "start"
    first = await _approve(db_client, base, first, ada.headers)
    assert first["status"] == "pr_opened" and first["pr_state"] == "open"

    # A follow-up: the same agent, told what was done so far, on the same branch and PR.
    claude.result = "Refunds over £500 now need a manager."
    claude.edits = {"src/refunds.py": "def refund(amount):\n    if amount > 500:\n        raise PermissionError\n    return amount\n"}
    turns = f"{base}/coding/sessions/{first['session_id']}/turns"
    assert (await db_client.post(turns, json={"message": "Large refunds"}, headers=cat.headers)).status_code == 404
    second = await db_client.post(turns, json={"message": "Refunds over £500 need a manager"}, headers=ada.headers)
    assert second.status_code == 201, second.text
    second = second.json()
    assert (second["turn"], second["origin"], second["session_id"]) == (2, "follow_up", first["session_id"])
    assert second["branch"] == first["branch"] and second["pr_number"] == first["pr_number"]
    assert "## Earlier in this session" in second["brief"] and "Added refunds" in second["brief"]
    assert "## What to do in this turn" in second["brief"] and "over £500 need a manager" in second["brief"]
    assert (await db_client.post(turns, json={"message": "more"}, headers=ada.headers)).status_code == 409  # one waits

    second = await _approve(db_client, base, second, ada.headers)
    assert second["status"] == "pr_opened" and second["pr_number"] == first["pr_number"]
    assert len(github.pulls) == 1  # no second PR: the branch moved on
    assert _git(origin, "rev-parse", f"{first['branch']}~1") == first["commit_sha"]
    assert "PermissionError" in _git(origin, "show", f"{first['branch']}:src/refunds.py")
    assert second["base_sha"] == first["commit_sha"]  # it started from the branch, not main
    issue = (await db_client.get(f"{base}/issues/{task['key']}", headers=ada.headers)).json()
    assert [link["url"] for link in issue["links"]].count(first["pr_url"]) == 1
    assert any("Pushed turn 2 to PR #1" in (e.get("body") or "") for e in issue["log"])

    # The session's turns, and the workspace's sessions (Chat's Coding tab).
    listed = (await db_client.get(f"{base}/coding/sessions/{first['session_id']}", headers=ada.headers)).json()
    assert [t["turn"] for t in listed] == [1, 2]
    assert (await db_client.get(f"{base}/coding/sessions/{first['session_id']}", headers=cat.headers)).status_code == 404
    [session] = (await db_client.get(f"{ws}/coding/sessions", headers=ada.headers)).json()
    assert session["session_id"] == first["session_id"] and session["turns"] == 2 and session["project_key"] == "KUN"
    assert session["issue_title"] == "Refunds" and session["status"] == "pr_opened" and session["pr_number"] == 1


@pytest.mark.parametrize("coding", ["personal"], indirect=True)
async def test_personal_owner_assigning_to_a_coding_tool_starts_a_session(db_client: AsyncClient, coding) -> None:
    ada, _, ws, kun, _, _ = coding
    base = f"{ws}/projects/{kun['id']}"
    created = await db_client.post(f"{base}/issues", headers=ada.headers,
                                   json={"title": "Import", "assignee_agent": "coding-agent"})
    assert created.status_code == 201 and created.json()["assignee_agent"] == "coding-agent"
    task = (await db_client.post(f"{base}/issues", json={"title": "Export"}, headers=ada.headers)).json()
    assigned = await db_client.patch(f"{base}/issues/{task['key']}", headers=ada.headers,
                                     json={"assignee_agent": "coding-agent"})
    assert assigned.status_code == 200
    [run] = (await db_client.get(f"{base}/coding/runs", params={"issue": task["key"]}, headers=ada.headers)).json()
    assert run["origin"] == "assigned" and run["status"] == "awaiting_approval"
    notes = (await db_client.get(f"{ws}/notifications", params={"kind": "approval"}, headers=ada.headers)).json()
    waiting = next(n for n in notes if n["coding_run_id"] == run["id"])
    assert waiting["title"] == f"Coding {task['key']}: Export" and not waiting["resolved"]


async def test_team_member_can_use_codes_without_transferring_the_issue(
    db_client: AsyncClient, coding, agent_script, claude: ScriptedClaude,
) -> None:
    ada, cat, ws, kun, _, _ = coding
    base = f"{ws}/projects/{kun['id']}"
    task = (await db_client.post(f"{base}/issues", headers=ada.headers,
                                 json={"title": "Export", "assignee_user_id": cat.id})).json()
    claude.edits = {"src/exports.py": "READY = True\n"}
    agent_script.say("Looks right.")
    res = await db_client.post(f"{base}/coding/issues/{task['key']}/runs", headers=cat.headers, json={})
    assert res.status_code == 201, res.text
    run = await _approve(db_client, base, res.json(), cat.headers)
    assert run["status"] == "pr_opened", run
    issue = (await db_client.get(f"{base}/issues/{task['key']}", headers=cat.headers)).json()
    assert issue["status"] == "review"
    assert issue["assignee_user_id"] == cat.id and issue["assignee_agent"] is None

    pending = await db_client.post(f"{base}/coding/issues/{task['key']}/runs", headers=cat.headers, json={})
    assert pending.status_code == 201
    reassigned = await db_client.patch(f"{base}/issues/{task['key']}", headers=ada.headers,
                                       json={"assignee_user_id": ada.id})
    assert reassigned.status_code == 200
    decision = await db_client.post(f"{base}/coding/runs/{pending.json()['id']}/decision", headers=ada.headers,
                                    json={"decision": "approve"})
    assert decision.status_code == 403


async def test_a_merged_pr_is_recorded_on_the_session_and_the_issue(
    db_client: AsyncClient, coding, github, claude: ScriptedClaude, agent_script, deliver
) -> None:
    ada, colleague, ws, kun, _, _ = coding
    base = f"{ws}/projects/{kun['id']}"
    task = (await db_client.post(f"{base}/issues", json={"type": "task", "title": "Ship"}, headers=ada.headers)).json()
    claude.edits = {"src/ship.py": "SHIP = True\n"}
    agent_script.say("Fine.")
    run = (await db_client.post(f"{base}/coding/issues/{task['key']}/runs", json={}, headers=ada.headers)).json()
    run = await _approve(db_client, base, run, ada.headers)
    shared = f"{base}/coding/issues/{task['key']}/outcomes"
    [published] = (await db_client.get(shared, headers=colleague.headers)).json()
    assert published["pr_state"] == "open" and published["session_id"] is None
    assert (await db_client.get(f"{base}/coding/runs/{run['id']}", headers=colleague.headers)).status_code == 404
    payload = {"action": "closed", "pull_request": {"number": run["pr_number"], "merged": True},
               "repository": {"id": 9001, "full_name": "kunemi/api"}}
    assert (await deliver("pull_request", payload)).status_code == 202
    run = (await db_client.get(f"{base}/coding/runs/{run['id']}", headers=ada.headers)).json()
    assert run["pr_state"] == "merged"
    [published] = (await db_client.get(shared, headers=colleague.headers)).json()
    assert published["pr_state"] == "merged" and published["pr_url"] == run["pr_url"]
    issue = (await db_client.get(f"{base}/issues/{task['key']}", headers=ada.headers)).json()
    assert issue["status"] == "review"  # a person closes it
    assert any(e.get("body") == f"PR #{run['pr_number']} was merged on GitHub" for e in issue["log"])

    # The session stays open: more work starts from the default branch, on a new branch and PR.
    [listed] = (await db_client.get(f"{ws}/coding/sessions", headers=ada.headers)).json()
    assert listed["state"] != "closed"
    agent_script.say("Fine again.")
    claude.edits = {"src/ship.py": "SHIP = True\nVERSION = 2\n"}
    turns = f"{base}/coding/sessions/{run['session_id']}/turns"
    more = (await db_client.post(turns, json={"message": "Add a version"}, headers=ada.headers)).json()
    assert more["branch"] is None and more["pr_number"] is None
    more = await _approve(db_client, base, more, ada.headers)
    assert more["status"] == "pr_opened", more.get("error")
    assert more["branch"] != run["branch"] and more["pr_number"] != run["pr_number"]
    assert len(github.pulls) == 2 and github.pulls[-1]["base"] == "main"


PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 40


class ShootingSession(ScriptedSession):
    """A sandbox where the agent's browser left a screenshot, a copy of it, and a file that only looks like one."""

    async def exec(self, argv, *, stdin=None, on_line=None, timeout, cancel=None) -> ExecResult:
        if argv[:2] == ["sh", "-c"] and argv[2] == SHOTS_LIST:
            return ExecResult(code=0, stdout="/tmp/playwright/page-subtract.png\n/tmp/page-subtract.png\n/tmp/notes.png\n", stderr="")
        if argv[:2] == ["sh", "-c"] and "base64 -w0" in argv[2]:
            data = PNG if "page-subtract.png" in argv[2] else b"not an image at all"
            return ExecResult(code=0, stdout=base64.b64encode(data).decode(), stderr="")
        return await super().exec(argv, stdin=stdin, on_line=on_line, timeout=timeout, cancel=cancel)


class ShootingSandbox(ScriptedSandbox):
    kind = "openshell"  # screenshots are kept from the coding image's sandboxes, never the local one

    async def open(self, run_id, source, tool, model_key):
        session = await super().open(run_id, source, tool, model_key)
        return ShootingSession(session.root, session.env, self.agent)


async def test_the_agent_s_screenshots_are_kept_and_shown(
    db_client: AsyncClient, coding, claude: ScriptedClaude, agent_script, storage
) -> None:
    ada, cat, ws, kun, _, _ = coding
    app = db_client._transport.app  # type: ignore[attr-defined]
    jobs = app.state.jobs
    jobs.ctx = dataclasses.replace(jobs.ctx, coding=dataclasses.replace(jobs.ctx.coding, sandbox=ShootingSandbox(claude), storage=storage))
    base = f"{ws}/projects/{kun['id']}"
    issue = (await db_client.post(f"{base}/issues", headers=ada.headers, json={"title": "Add a Subtract button"})).json()
    run = (await db_client.post(f"{base}/coding/issues/{issue['key']}/runs", json={}, headers=ada.headers)).json()
    claude.edits = {"src/payments.py": "class PaymentProvider:\n    def subtract(self): ...\n"}
    agent_script.say("Looks right.")
    run = await _approve(db_client, base, run, ada.headers)
    assert run["status"] == "pr_opened", run.get("error")
    assert "browser" in json.loads(claude.argv[claude.argv.index("--mcp-config") + 1])["mcpServers"]
    assert "headless browser" in claude.briefs[-1]
    # Images only, whatever the name says, and each once; listed on the run, served to whoever's session it is.
    assert run["screenshots"] == [{"index": 0, "name": "page-subtract.png", "size": len(PNG), "content_type": "image/png"}]
    assert any(e["text"] == "Kept 1 screenshot from the browser" for e in run["events"])
    shot = await db_client.get(f"{base}/coding/runs/{run['id']}/screenshots/0", headers=ada.headers)
    assert shot.status_code == 200 and shot.content == PNG and shot.headers["content-type"] == "image/png"
    assert (await db_client.get(f"{base}/coding/runs/{run['id']}/screenshots/1", headers=ada.headers)).status_code == 404
    assert (await db_client.get(f"{base}/coding/runs/{run['id']}/screenshots/0", headers=cat.headers)).status_code == 404


async def test_every_event_is_kept_and_read_a_page_at_a_time(
    db_client: AsyncClient, coding, claude: ScriptedClaude, agent_script
) -> None:
    """The run keeps its latest 300 events for quick reads; coding_events keeps every one, in order.
    The events come from the agent while it works: a finished run takes no more (#139)."""
    ada, _, ws, kun, _, _ = coding
    base = f"{ws}/projects/{kun['id']}"
    issue = (await db_client.post(f"{base}/issues", headers=ada.headers, json={"title": "Tidy payments"})).json()
    run = (await db_client.post(f"{base}/coding/issues/{issue['key']}/runs", json={}, headers=ada.headers)).json()
    claude.edits = {"src/payments.py": "# tidy\n"}
    steps = [json.dumps({"type": "tool", "id": f"s{i}", "name": "shell", "input": {"command": f"step {i}"}}) + "\n"
             for i in range(350)]
    scripted = claude.lines
    claude.lines = lambda: [*scripted()[:1], *steps, *scripted()[1:]]  # type: ignore[method-assign]
    agent_script.say("Fine.")
    read = await _approve(db_client, base, run, ada.headers)
    assert read["status"] == "pr_opened", read
    total = read["event_count"]
    assert total > 350 and len(read["events"]) == 300 and "Ran step 349" in [e["text"] for e in read["events"]]
    first = (await db_client.get(f"{base}/coding/runs/{run['id']}/events", params={"limit": 100}, headers=ada.headers)).json()
    assert [e["seq"] for e in first["events"]] == list(range(100)) and first["next"] == 99
    seen, after = list(first["events"]), first["next"]
    while after is not None:
        page = (await db_client.get(f"{base}/coding/runs/{run['id']}/events", params={"after": after, "limit": 1000},
                                    headers=ada.headers)).json()
        seen += page["events"]
        after = page["next"]
    assert len(seen) == total and [e["seq"] for e in seen] == list(range(total))
    texts = [e["text"] for e in seen]
    assert [t for t in texts if t.startswith("Ran step ")] == [f"Ran step {i}" for i in range(350)]


class TranscriptSession(ScriptedSession):
    """fx keeps its conversation under ~/.fx: this one writes a transcript there, and notes whether one
    was already there when a turn started (a warm sandbox, or one restored)."""

    async def exec(self, argv, *, stdin=None, on_line=None, timeout, cancel=None) -> ExecResult:
        if _fx(argv) is not None:
            transcript = Path(self.env["HOME"]) / ".fx" / "sessions" / "conversation.jsonl"
            self.agent.found_transcript.append(transcript.read_text() if transcript.exists() else None)
            transcript.parent.mkdir(parents=True, exist_ok=True)
            transcript.write_text((transcript.read_text() if transcript.exists() else "") + f"turn {len(self.agent.found_transcript)}\n")
            self.agent.argvs.append(list(argv))
        return await super().exec(argv, stdin=stdin, on_line=on_line, timeout=timeout, cancel=cancel)


class TranscriptSandbox(ScriptedSandbox):
    async def open(self, run_id, source, tool, model_key):
        session = await super().open(run_id, source, tool, model_key)
        return TranscriptSession(session.root, session.env, self.agent)


async def test_a_session_keeps_its_sandbox_and_resumes_its_conversation(
    db_client: AsyncClient, coding, github, claude: ScriptedClaude, agent_script, storage
) -> None:
    """Phase B: a follow-up runs in the sandbox the last turn left (warm), resuming fx's
    conversation; after a restart a fresh sandbox gets the saved transcript and still resumes; closing
    the session drops the sandbox and the transcript."""


    ada, _, ws, kun, _, _ = coding
    app = db_client._transport.app  # type: ignore[attr-defined]
    jobs = app.state.jobs
    sandbox = TranscriptSandbox(claude)
    worker = dataclasses.replace(jobs.ctx.coding, sandbox=sandbox, storage=storage,
                                 secrets=app.state.secrets, pool=WarmPool(3600, 3))
    jobs.ctx = dataclasses.replace(jobs.ctx, coding=worker)
    claude.found_transcript, claude.argvs = [], []
    base = f"{ws}/projects/{kun['id']}"
    task = (await db_client.post(f"{base}/issues", json={"type": "task", "title": "Refunds"}, headers=ada.headers)).json()
    agent_script.say("Fine.", "Fine again.", "And again.")

    # Turn 1: a fresh sandbox, a new conversation; the sandbox stays up, the transcript is saved.
    claude.edits = {"src/refunds.py": "def refund(amount):\n    return amount\n"}
    first = (await db_client.post(f"{base}/coding/issues/{task['key']}/runs", json={}, headers=ada.headers)).json()
    first = await _approve(db_client, base, first, ada.headers)
    assert first["status"] == "pr_opened" and sandbox.opened == 1
    session_id = first["session_id"]
    conversation = claude.argvs[0][claude.argvs[0].index("--session") + 1]
    assert "--resume" not in claude.argvs[0]
    [listed] = (await db_client.get(f"{ws}/coding/sessions", headers=ada.headers)).json()
    assert listed["state"] == "warm" and worker.pool.sessions() == [uuid.UUID(session_id)]
    assert any(k.endswith(f"/sessions/{session_id}/transcript") for k in storage.objects)

    # Turn 2: the same sandbox (no new one), resuming the same conversation.
    claude.edits = {"src/refunds.py": "def refund(amount):\n    assert amount > 0\n    return amount\n"}
    turns = f"{base}/coding/sessions/{session_id}/turns"
    second = (await db_client.post(turns, json={"message": "Only positive amounts"}, headers=ada.headers)).json()
    second = await _approve(db_client, base, second, ada.headers)
    assert second["status"] == "pr_opened" and sandbox.opened == 1
    assert claude.argvs[1][claude.argvs[1].index("--session") + 1] == conversation and "--resume" in claude.argvs[1]
    assert claude.found_transcript[1] == "turn 1\n"  # the warm sandbox still had it
    assert any("kept from the last turn" in e["text"] and "continuing the session" in e["text"] for e in second["events"])
    assert second["files_changed"] == [{"path": "src/refunds.py", "added": 1, "removed": 0}]  # only this turn's change

    # A restart: no warm sandbox. Turn 3 gets a fresh one with the transcript restored, and resumes.
    await worker.pool.close_all()
    claude.edits = {"src/refunds.py": "def refund(amount):\n    assert amount > 0, 'positive'\n    return amount\n"}
    third = (await db_client.post(turns, json={"message": "Say why"}, headers=ada.headers)).json()
    third = await _approve(db_client, base, third, ada.headers)
    assert third["status"] == "pr_opened" and sandbox.opened == 2
    assert claude.found_transcript[2] == "turn 1\nturn 2\n"  # restored from storage
    assert claude.argvs[2][claude.argvs[2].index("--session") + 1] == conversation and "--resume" in claude.argvs[2]

    # Closing it by hand: its sandbox goes; its transcript, branch, and PR stay.
    assert (await db_client.post(f"{base}/coding/sessions/{session_id}/close", headers=ada.headers)).status_code == 204
    await worker.reap()
    assert worker.pool.sessions() == [] and any(k.endswith(f"/sessions/{session_id}/transcript") for k in storage.objects)
    [listed] = (await db_client.get(f"{ws}/coding/sessions", headers=ada.headers)).json()
    assert listed["state"] == "closed" and listed["pr_number"] == first["pr_number"]

    # A new turn opens it again and resumes from the transcript.
    agent_script.say("Once more.")
    claude.edits = {"src/refunds.py": "def refund(amount):\n    assert amount > 0, 'must be positive'\n    return amount\n"}
    fourth = (await db_client.post(turns, json={"message": "Clearer message"}, headers=ada.headers)).json()
    fourth = await _approve(db_client, base, fourth, ada.headers)
    assert fourth["status"] == "pr_opened" and claude.found_transcript[3] == "turn 1\nturn 2\nturn 3\n"
    [listed] = (await db_client.get(f"{ws}/coding/sessions", headers=ada.headers)).json()
    assert listed["state"] == "warm"

    # Renamed, pinned, archived (hidden from the list unless asked for).
    patch = f"{base}/coding/sessions/{session_id}"
    assert (await db_client.patch(patch, json={"title": "Refund rules", "pinned": True}, headers=ada.headers)).status_code == 204
    [listed] = (await db_client.get(f"{ws}/coding/sessions", headers=ada.headers)).json()
    assert listed["title"] == "Refund rules" and listed["pinned"] and listed["issue_title"] == "Refunds"
    assert (await db_client.patch(patch, json={"archived": True}, headers=ada.headers)).status_code == 204
    assert (await db_client.get(f"{ws}/coding/sessions", headers=ada.headers)).json() == []
    [listed] = (await db_client.get(f"{ws}/coding/sessions", params={"archived": "only"}, headers=ada.headers)).json()
    assert listed["archived"]

    # Deleting it: its turns and transcript go (and its sandbox); the PR stays on GitHub.
    assert (await db_client.delete(patch, headers=ada.headers)).status_code == 204
    await worker.reap()
    assert not any(k.endswith("/transcript") for k in storage.objects) and worker.pool.sessions() == []
    assert (await db_client.get(f"{ws}/coding/sessions", params={"archived": "include"}, headers=ada.headers)).json() == []
    assert (await db_client.get(f"{base}/coding/runs/{first['id']}", headers=ada.headers)).status_code == 404
    assert len(github.pulls) == 1


async def test_a_warm_sandbox_that_cannot_be_checked_is_closed_and_replaced(
    db_client: AsyncClient, coding, github, claude: ScriptedClaude, agent_script, storage
) -> None:
    ada, _, ws, kun, _, _ = coding
    app = db_client._transport.app  # type: ignore[attr-defined]
    jobs = app.state.jobs
    sandbox = TranscriptSandbox(claude)
    worker = dataclasses.replace(jobs.ctx.coding, sandbox=sandbox, storage=storage,
                                 secrets=app.state.secrets, pool=WarmPool(3600, 3))
    jobs.ctx = dataclasses.replace(jobs.ctx, coding=worker)
    claude.found_transcript, claude.argvs = [], []
    base = f"{ws}/projects/{kun['id']}"
    task = (await db_client.post(f"{base}/issues", json={"type": "task", "title": "Refunds"}, headers=ada.headers)).json()
    agent_script.say("Fine.", "Fine again.")
    claude.edits = {"src/refunds.py": "def refund(amount):\n    return amount\n"}
    first = (await db_client.post(f"{base}/coding/issues/{task['key']}/runs", json={}, headers=ada.headers)).json()
    first = await _approve(db_client, base, first, ada.headers)
    assert first["status"] == "pr_opened" and sandbox.opened == 1
    session_id = first["session_id"]

    # The kept sandbox can no longer be asked anything.
    [warm_box] = [w.box for w in worker.pool._boxes.values()]
    closed: list[int] = []
    real_exec, real_close = warm_box.exec, warm_box.close

    async def broken(argv, **kwargs):
        if argv[:3] == ["git", "rev-parse", "HEAD^{tree}"]:
            raise RuntimeError("the container is gone")
        return await real_exec(argv, **kwargs)

    async def counted() -> None:
        closed.append(1)
        await real_close()

    warm_box.exec, warm_box.close = broken, counted  # type: ignore[method-assign]
    claude.edits = {"src/refunds.py": "def refund(amount):\n    assert amount > 0\n    return amount\n"}
    turns = f"{base}/coding/sessions/{session_id}/turns"
    second = (await db_client.post(turns, json={"message": "Only positive amounts"}, headers=ada.headers)).json()
    second = await _approve(db_client, base, second, ada.headers)
    assert second["status"] == "pr_opened" and sandbox.opened == 2
    assert closed == [1]


async def test_a_fresh_sandbox_is_closed_when_restoring_the_transcript_fails(
    db_client: AsyncClient, coding, github, claude: ScriptedClaude, agent_script, storage
) -> None:
    ada, _, ws, kun, _, _ = coding
    app = db_client._transport.app  # type: ignore[attr-defined]
    jobs = app.state.jobs
    sandbox = TranscriptSandbox(claude)
    worker = dataclasses.replace(jobs.ctx.coding, sandbox=sandbox, storage=storage,
                                 secrets=app.state.secrets, pool=WarmPool(3600, 0))
    jobs.ctx = dataclasses.replace(jobs.ctx, coding=worker)
    claude.found_transcript, claude.argvs = [], []
    base = f"{ws}/projects/{kun['id']}"
    task = (await db_client.post(f"{base}/issues", json={"type": "task", "title": "Refunds"}, headers=ada.headers)).json()
    agent_script.say("Fine.", "Fine again.")
    claude.edits = {"src/refunds.py": "def refund(amount):\n    return amount\n"}
    first = (await db_client.post(f"{base}/coding/issues/{task['key']}/runs", json={}, headers=ada.headers)).json()
    first = await _approve(db_client, base, first, ada.headers)
    assert first["status"] == "pr_opened"

    closes: list[int] = []
    real_open = sandbox.open

    async def open_and_watch(*args, **kwargs):
        box = await real_open(*args, **kwargs)
        real_close = box.close

        async def counted() -> None:
            closes.append(1)
            await real_close()

        box.close = counted  # type: ignore[method-assign]
        return box

    async def failing(*args, **kwargs):
        raise RuntimeError("storage fell over")

    sandbox.open = open_and_watch  # type: ignore[method-assign]
    worker._restore_transcript = failing  # type: ignore[method-assign]
    turns = f"{base}/coding/sessions/{first['session_id']}/turns"
    second = (await db_client.post(turns, json={"message": "Again"}, headers=ada.headers)).json()
    second = await _approve(db_client, base, second, ada.headers)
    assert second["status"] == "failed"
    assert closes == [1]


async def test_fx_codes_on_the_model_the_server_names(
    db_client: AsyncClient, coding, github, origin: Path, agent_script
) -> None:
    ada, _, ws, kun, _, sandbox = coding
    settings = db_client._transport.app.state.settings  # type: ignore[attr-defined]
    settings.coding_agent, settings.coding_fx_model = "fx", "openai:gpt-5.5"
    await _save_key(db_client, ada.headers, "openai", "test-fx-openai-personal-key")
    fx = sandbox.agent = ScriptedClaude()
    fx.edits = {"src/refunds.py": "def refund(amount):\n    return amount\n"}
    fx.result = "Added refund()."
    agent_script.say("Fine.")
    base = f"{ws}/projects/{kun['id']}"
    task = (await db_client.post(f"{base}/issues", json={"type": "task", "title": "Refunds"}, headers=ada.headers)).json()

    assert (await db_client.get(f"{base}/coding", headers=ada.headers)).json()["agent"] == "fx"
    run = (await db_client.post(f"{base}/coding/issues/{task['key']}/runs", json={}, headers=ada.headers)).json()
    assert run["agent"] == "fx" and run["model"] == "openai:gpt-5.5"
    run = await _approve(db_client, base, run, ada.headers)
    assert run["status"] == "pr_opened", run
    assert run["summary"] == "Added refund()." and "Edited src/refunds.py" in [e["text"] for e in run["events"]]
    assert (run["input_tokens"], run["output_tokens"]) == (1000, 200)
    assert fx.argv[:7] == [
        "node", "/opt/dotrix/fx-acp.mjs", "--base-url", "https://api.openai.com/v1", "--key-env", "OPENAI_API_KEY", "--model",
    ]
    assert fx.argv[7] == "gpt-5.5" and "--session" in fx.argv
    assert set(fx.env) == {"PATH", "HOME", "LANG", "OPENAI_API_KEY"}
    assert fx.env["OPENAI_API_KEY"] == "test-fx-openai-personal-key"
    # Codes puts the Team issue in review without changing its assignment.
    issue = (await db_client.get(f"{base}/issues/{task['key']}", headers=ada.headers)).json()
    assert issue["status"] == "review" and issue["assignee_agent"] is None
    [pr] = github.pulls
    assert "Written by Kai in a dotrix coding run" in pr["body"] and "fx" not in pr["body"].lower()


async def _fx_turn(
    db_client: AsyncClient, coding, *, input_tokens: int = 1000, output_tokens: int = 200, error: str | None = None
) -> dict:
    ada, _, ws, kun, _, sandbox = coding
    settings = db_client._transport.app.state.settings  # type: ignore[attr-defined]
    settings.coding_agent, settings.coding_fx_model = "fx", "anthropic:claude-haiku-5-5"
    fx = sandbox.agent = ScriptedClaude()
    fx.input_tokens, fx.output_tokens = input_tokens, output_tokens
    fx.edits, fx.error = {"src/refunds.py": "def refund(amount):\n    return amount\n"}, error
    base = f"{ws}/projects/{kun['id']}"
    task = (await db_client.post(f"{base}/issues", json={"type": "task", "title": "Refunds"}, headers=ada.headers)).json()
    run = (await db_client.post(f"{base}/coding/issues/{task['key']}/runs", json={}, headers=ada.headers)).json()
    return await _approve(db_client, base, run, ada.headers)


async def test_fx_records_large_byok_usage_without_a_platform_cap(db_client: AsyncClient, coding, github, agent_script) -> None:
    agent_script.say("Fine.")
    run = await _fx_turn(db_client, coding, input_tokens=4_000_000, output_tokens=750)
    assert run["status"] == "pr_opened", run
    assert run["input_tokens"] + run["output_tokens"] == 4_000_750 and run["pr_number"] is not None
    assert len(github.pulls) == 1


async def test_a_failed_fx_turn_keeps_its_usage(db_client: AsyncClient, coding, github) -> None:
    run = await _fx_turn(db_client, coding, input_tokens=1500, output_tokens=250, error="invalid x-api-key")
    assert run["status"] == "failed" and "invalid x-api-key" in (run["error"] or ""), run
    assert (run["input_tokens"], run["output_tokens"]) == (1500, 250) and github.pulls == []


async def test_coding_uses_only_the_requesters_own_key(db_client: AsyncClient, coding, claude: ScriptedClaude, agent_script) -> None:
    ada, cat, ws, kun, _, _ = coding
    app = db_client._transport.app  # type: ignore[attr-defined]
    own_key = "test-personal-coding-key-" + "x" * 24
    app.state.settings.anthropic_api_key = SecretStr("legacy-server-key-never-used")
    app.state.settings.server_model_keys = True
    await _save_key(db_client, ada.headers, "anthropic", own_key)
    base = f"{ws}/projects/{kun['id']}"
    claude.edits = {"src/payments.py": "# tidy\n"}
    task = (await db_client.post(f"{base}/issues", json={"type": "task", "title": "Tidy payments"}, headers=ada.headers)).json()
    request = await db_client.post(f"{base}/coding/issues/{task['key']}/runs", json={}, headers=ada.headers)
    agent_script.say("Fine.")
    done = await _approve(db_client, base, request.json(), ada.headers)
    assert done["status"] == "pr_opened" and claude.env["ANTHROPIC_API_KEY"] == own_key
    await db_client.delete("/v1/me/model-keys/anthropic", headers=ada.headers)
    assert not (await db_client.get(f"{base}/coding", headers=ada.headers)).json()["available"]
    assert (await db_client.get(f"{base}/coding", headers=cat.headers)).json()["available"]


# -- recovery: leases, fencing, and settling an uncertain run from what GitHub shows ---------------


async def _set_run(db_client: AsyncClient, run_id: str, **values: Any) -> None:
    factory = db_client._transport.app.state.jobs.ctx.session_factory  # type: ignore[attr-defined]
    async with factory() as session:
        await session.execute(update(CodingRun).where(CodingRun.id == uuid.UUID(run_id)).values(**values))
        await session.commit()


async def _asked(db_client: AsyncClient, coding, title: str = "Refund a payment") -> tuple[str, dict[str, Any]]:
    ada, _, ws, kun, _, _ = coding
    base = f"{ws}/projects/{kun['id']}"
    issue = (await db_client.post(f"{base}/issues", headers=ada.headers, json={"type": "task", "title": title})).json()
    run = (await db_client.post(f"{base}/coding/issues/{issue['key']}/runs", json={}, headers=ada.headers)).json()
    assert run["status"] == "awaiting_approval", run
    return base, run


async def test_tool_choice_personal_default_and_session_tool_are_kept(db_client: AsyncClient, coding) -> None:
    ada, _, ws, kun, _, _ = coding
    await _save_key(db_client, ada.headers, "openai", "test-openai-personal-provider-key")
    await _save_key(db_client, ada.headers, "xai", "test-xai-personal-provider-key")
    base = f"{ws}/projects/{kun['id']}"
    for retired in ("claude-code", "codex", "opencode", "antigravity"):
        assert (await db_client.put("/v1/me/coding-tool", json={"default_coding_tool": retired}, headers=ada.headers)).status_code == 422
    assert (await db_client.put("/v1/me/coding-tool", json={"default_coding_tool": "fx"}, headers=ada.headers)).status_code == 200
    available = (await db_client.get(f"{base}/coding", headers=ada.headers)).json()
    assert available["default_tool"] == "fx"
    assert {t["agent"] for t in available["tools"] if t["available"]} == {"fx"}
    task = (await db_client.post(f"{base}/issues", json={"type": "task", "title": "Tool choice"}, headers=ada.headers)).json()
    rejected = await db_client.post(f"{base}/coding/issues/{task['key']}/runs",
                                    json={"agent": "opencode", "model": "xai:grok-4.7"}, headers=ada.headers)
    assert rejected.status_code == 422
    first = await db_client.post(f"{base}/coding/issues/{task['key']}/runs",
                                 json={"agent": "fx", "model": "xai:grok-4.7"}, headers=ada.headers)
    assert first.status_code == 201, first.text
    run = first.json()
    assert (run["agent"], run["model"]) == ("fx", "xai:grok-4.7")
    await db_client.post(f"{base}/coding/runs/{run['id']}/decision", json={"decision": "reject"}, headers=ada.headers)
    follow = await db_client.post(f"{base}/coding/sessions/{run['session_id']}/turns",
                                  json={"message": "Try this approach instead"}, headers=ada.headers)
    assert follow.status_code == 201, follow.text
    assert (follow.json()["agent"], follow.json()["model"]) == ("fx", "xai:grok-4.7")


async def test_fx_is_offered_and_keeps_its_model(db_client: AsyncClient, coding) -> None:
    ada, _, ws, kun, _, _ = coding
    await _save_key(db_client, ada.headers, "openai", "test-openai-personal-provider-key")
    base = f"{ws}/projects/{kun['id']}"
    task = (await db_client.post(f"{base}/issues", json={"type": "task", "title": "fx"}, headers=ada.headers)).json()
    settings = db_client._transport.app.state.settings  # type: ignore[attr-defined]
    settings.coding_agent = "auto"
    settings.coding_fx_model = "openai:gpt-6.1"
    on = (await db_client.get(f"{base}/coding", headers=ada.headers)).json()
    fx = next(t for t in on["tools"] if t["agent"] == "fx")
    assert fx["available"] and fx["model"] == "openai:gpt-6.1" and "openai:gpt-6.1" in fx["models"]
    assert on["default_tool"] == "fx"
    wrong = await db_client.post(f"{base}/coding/issues/{task['key']}/runs",
                                 json={"agent": "fx", "model": "google_genai:gemini-3.8-flash"}, headers=ada.headers)
    assert wrong.status_code == 422
    asked = await db_client.post(f"{base}/coding/issues/{task['key']}/runs", json={"agent": "fx"}, headers=ada.headers)
    assert asked.status_code == 201, asked.text
    assert (asked.json()["agent"], asked.json()["model"]) == ("fx", "openai:gpt-6.1")


async def test_a_new_session_codes_on_your_model_and_the_engine_follows_it(db_client: AsyncClient, coding) -> None:
    ada, _, ws, kun, _, _ = coding
    settings = db_client._transport.app.state.settings  # type: ignore[attr-defined]
    settings.coding_agent = "auto"
    await _save_key(db_client, ada.headers, "openai", "test-openai-personal-provider-key")
    await _save_key(db_client, ada.headers, "xai", "test-xai-personal-provider-key")
    await _save_key(db_client, ada.headers, "google_genai", "test-google-personal-provider-key")
    base = f"{ws}/projects/{kun['id']}"
    available = (await db_client.get(f"{base}/coding", headers=ada.headers)).json()
    grok = next(m for m in available["models"] if m.startswith("xai:"))
    gpt = next(m for m in available["models"] if m.startswith("openai:"))
    assert not any(m.startswith("google_genai:") for m in available["models"])
    saved = await db_client.put("/v1/me/models", json={"default_model": grok}, headers=ada.headers)
    assert saved.status_code == 200, saved.text
    assert (await db_client.get(f"{base}/coding", headers=ada.headers)).json()["default_model"] == grok

    async def start(body: dict) -> dict:
        issue = (await db_client.post(f"{base}/issues", json={"type": "task", "title": "Model"}, headers=ada.headers)).json()
        made = await db_client.post(f"{base}/coding/issues/{issue['key']}/runs", json=body, headers=ada.headers)
        assert made.status_code == 201, made.text
        return made.json()

    run = await start({})  # nothing picked: your default model, on fx
    assert (run["agent"], run["model"]) == ("fx", grok)
    run = await start({"model": gpt})
    assert (run["agent"], run["model"]) == ("fx", gpt)
    gemini_issue = (await db_client.post(f"{base}/issues", json={"type": "task", "title": "g"}, headers=ada.headers)).json()
    assert (await db_client.post(f"{base}/coding/issues/{gemini_issue['key']}/runs",
                                 json={"model": "google_genai:gemini-3.8-flash"}, headers=ada.headers)).status_code == 422
    refused = await db_client.post(f"{base}/coding/issues/{(await db_client.post(f'{base}/issues', json={'type': 'task', 'title': 'x'}, headers=ada.headers)).json()['key']}/runs",
                                   json={"model": "openai:not-a-catalogue-model"}, headers=ada.headers)
    assert refused.status_code == 422  # not one of your models


async def test_a_turn_runs_at_an_effort_level_its_model_takes(db_client: AsyncClient, coding) -> None:
    ada, _, ws, kun, _, _ = coding
    settings = db_client._transport.app.state.settings  # type: ignore[attr-defined]
    settings.coding_agent = "auto"
    await _save_key(db_client, ada.headers, "openai", "test-openai-personal-provider-key")
    await _save_key(db_client, ada.headers, "xai", "test-xai-personal-provider-key")
    base = f"{ws}/projects/{kun['id']}"
    available = (await db_client.get(f"{base}/coding", headers=ada.headers)).json()
    gpt = next(m for m in available["models"] if m.startswith("openai:gpt-5.5"))
    grok = next(m for m in available["models"] if m.startswith("xai:"))
    assert [level["name"] for level in available["efforts"][gpt]["levels"]] == ["low", "medium", "high", "xhigh"]
    assert grok not in available["efforts"]  # xAI hasn't been asked here, and its documentation lists none

    async def start(body: dict):
        issue = (await db_client.post(f"{base}/issues", json={"type": "task", "title": "Effort"}, headers=ada.headers)).json()
        return await db_client.post(f"{base}/coding/issues/{issue['key']}/runs", json=body, headers=ada.headers)

    run = (await start({"model": gpt, "effort": "high"})).json()
    assert (run["agent"], run["effort"]) == ("fx", "high")
    assert (await start({"model": gpt, "effort": "max"})).status_code == 422  # not one of its levels
    assert (await start({"model": grok, "effort": "high"})).status_code == 422
    assert (await start({"model": grok, "effort": "default"})).json()["effort"] is None
    await db_client.post(f"{base}/coding/runs/{run['id']}/decision", json={"decision": "reject"}, headers=ada.headers)
    kept = await db_client.post(f"{base}/coding/sessions/{run['session_id']}/turns", json={"message": "Again"}, headers=ada.headers)
    assert kept.status_code == 201, kept.text
    assert kept.json()["effort"] == "high"  # the session's last level
    await db_client.post(f"{base}/coding/runs/{kept.json()['id']}/decision", json={"decision": "reject"}, headers=ada.headers)
    cleared = await db_client.post(f"{base}/coding/sessions/{run['session_id']}/turns",
                                   json={"message": "Lighter", "effort": "default"}, headers=ada.headers)
    assert cleared.json()["effort"] is None


async def test_kai_s_workers_are_tuned_per_workspace_and_project_and_pinned_by_the_session(
    db_client: AsyncClient, coding, db_session,
) -> None:
    from dotrix_backend.modules.execution.coding.models import CodingRun
    from dotrix_backend.modules.governance.audit.models import AuditEvent

    ada, bob, ws, kun, _, _ = coding
    settings = db_client._transport.app.state.settings  # type: ignore[attr-defined]
    settings.coding_agent = "auto"
    await _save_key(db_client, ada.headers, "openai", "test-openai-personal-provider-key")
    base = f"{ws}/projects/{kun['id']}"
    listed = (await db_client.get(f"{ws}/coding/workers", headers=ada.headers)).json()
    assert [w["name"] for w in listed["workers"]] == ["explorer", "tester", "triage", "reviewer"]
    assert {w["name"]: w["runs_commands"] for w in listed["workers"]} == {
        "explorer": False, "tester": True, "triage": True, "reviewer": False}
    assert (await db_client.put(f"{ws}/coding/workers", json={"workers": {"explorer": {"model": "openai:nope"}}},
                                headers=ada.headers)).status_code == 422
    assert (await db_client.put(f"{ws}/coding/workers", json={"workers": {"builder": {}}}, headers=ada.headers)).status_code == 422
    saved = await db_client.put(f"{ws}/coding/workers", headers=ada.headers, json={"workers": {
        "explorer": {"model": "openai:gpt-5.4-mini", "effort": "low"},
        "reviewer": {"model": "anthropic:claude-haiku-5-5"},  # another provider: an OpenAI session leaves it out
    }})
    assert saved.status_code == 200, saved.text
    project = await db_client.put(f"{base}/coding/workers", headers=ada.headers,
                                  json={"workers": {"explorer": {"effort": "medium"}, "tester": {"effort": "xhigh"}}})
    shown = {w["name"]: w for w in project.json()["workers"]}
    assert (shown["explorer"]["model"], shown["explorer"]["effort"], shown["explorer"]["workspace_effort"]) == (
        "openai:gpt-5.4-mini", "medium", "low")
    assert await db_session.scalar(select(AuditEvent.id).where(AuditEvent.action == "coding_workers.updated").limit(1))

    issue = (await db_client.post(f"{base}/issues", json={"type": "task", "title": "Workers"}, headers=ada.headers)).json()
    run = (await db_client.post(f"{base}/coding/issues/{issue['key']}/runs", json={"model": "openai:gpt-5.5"},
                                headers=ada.headers)).json()
    assert run["agent"] == "fx"
    pinned = await db_session.scalar(select(CodingRun.workers_snapshot).where(CodingRun.id == uuid.UUID(run["id"])))
    assert pinned == {"explorer": {"model": "openai:gpt-5.4-mini", "effort": "medium"}, "tester": {"effort": "xhigh"}}

    # A change now is for new sessions: this one keeps what it pinned.
    await db_client.put(f"{base}/coding/workers", json={"workers": {}}, headers=ada.headers)
    await db_client.put(f"{ws}/coding/workers", json={"workers": {}}, headers=ada.headers)
    await db_client.post(f"{base}/coding/runs/{run['id']}/decision", json={"decision": "reject"}, headers=ada.headers)
    follow = (await db_client.post(f"{base}/coding/sessions/{run['session_id']}/turns", json={"message": "Again"},
                                   headers=ada.headers)).json()
    kept = await db_session.scalar(select(CodingRun.workers_snapshot).where(CodingRun.id == uuid.UUID(follow["id"])))
    assert kept == pinned

    # Retired coding engines are rejected at admission.
    await db_client.put(f"{ws}/coding/workers", json={"workers": {"explorer": {"model": "openai:gpt-5.4-mini"}}}, headers=ada.headers)
    other = (await db_client.post(f"{base}/issues", json={"type": "task", "title": "Codex"}, headers=ada.headers)).json()
    codex = await db_client.post(f"{base}/coding/issues/{other['key']}/runs", json={"model": "openai:gpt-5.5", "agent": "codex"},
                                 headers=ada.headers)
    assert codex.status_code == 422
    # /triage in Code: the turn's brief hands the request to that worker; a Plan turn has none that runs commands.
    asked = (await db_client.post(f"{base}/issues", json={"type": "task", "title": "Flaky"}, headers=ada.headers)).json()
    triage = await db_client.post(f"{base}/coding/issues/{asked['key']}/runs", json={"helper": "triage"}, headers=ada.headers)
    assert triage.status_code == 201 and "asked for your triage worker" in triage.json()["brief"]
    fresh = (await db_client.post(f"{base}/issues", json={"type": "task", "title": "Plan"}, headers=ada.headers)).json()
    planned = await db_client.post(f"{base}/coding/issues/{fresh['key']}/runs", json={"helper": "tester", "work_mode": "plan"},
                                   headers=ada.headers)
    assert planned.status_code == 422 and "no tester worker" in planned.text
    if bob is not None:  # a member who isn't an owner or admin reads but doesn't change them
        assert (await db_client.get(f"{ws}/coding/workers", headers=bob.headers)).status_code == 200
        assert (await db_client.put(f"{ws}/coding/workers", json={"workers": {}}, headers=bob.headers)).status_code in (403, 404)


async def test_approval_needs_the_recorded_tools_key_even_if_another_tool_is_available(db_client: AsyncClient, coding) -> None:
    ada, _, ws, kun, _, _ = coding
    await _save_key(db_client, ada.headers, "openai", "test-openai-personal-provider-key")
    base = f"{ws}/projects/{kun['id']}"
    task = (await db_client.post(f"{base}/issues", json={"type": "task", "title": "Recorded provider"}, headers=ada.headers)).json()
    request = await db_client.post(f"{base}/coding/issues/{task['key']}/runs",
                                   json={"agent": "fx", "model": "openai:gpt-5.5"}, headers=ada.headers)
    assert request.status_code == 201, request.text
    await db_client.delete("/v1/me/model-keys/openai", headers=ada.headers)
    result = await db_client.post(f"{base}/coding/runs/{request.json()['id']}/decision",
                                  json={"decision": "approve"}, headers=ada.headers)
    assert result.status_code == 409 and "provider key" in result.text and "fx" not in result.text.lower()


def _heads(origin: Path):
    def head(full_name: str, branch: str) -> str | None:
        found = subprocess.run(["git", "-C", str(origin), "rev-parse", "--verify", "-q", f"refs/heads/{branch}"],
                               capture_output=True, text=True)
        return found.stdout.strip() or None
    return head


async def test_a_run_cut_off_before_it_published_runs_again(
    db_client: AsyncClient, coding, github, origin: Path, claude: ScriptedClaude
) -> None:
    ada, cat, *_ = coding
    github.branch_heads = _heads(origin)
    base, run = await _asked(db_client, coding)
    # Its worker took it and died: the lease ran out, nothing reached GitHub.
    await _set_run(db_client, run["id"], status=CodingRunStatus.RUNNING, lease_token=1, decided_by_id=ada.id,
                   lease_expires_at=datetime.now(UTC) - timedelta(seconds=5), started_at=datetime.now(UTC))
    assert await expire_coding_leases(db_client._transport.app.state.jobs.ctx.session_factory) == 1  # type: ignore[attr-defined]
    seen = (await db_client.get(f"{base}/coding/runs/{run['id']}", headers=ada.headers)).json()
    assert seen["status"] == "recovery_required" and seen["can_recover"] and not seen["can_stop"]
    assert "lease" in seen["error"]
    # Cat didn't ask for it (and doesn't see it); Stop isn't how it's settled.
    assert (await db_client.get(f"{base}/coding/runs/{run['id']}", headers=cat.headers)).status_code == 404
    assert (await db_client.post(f"{base}/coding/runs/{run['id']}/recover", json={"action": "check"},
                                 headers=cat.headers)).status_code == 404
    assert (await db_client.post(f"{base}/coding/runs/{run['id']}/stop", headers=ada.headers)).status_code == 409

    claude.edits = {"src/payments.py": "class PaymentProvider:\n    def refund(self, amount):\n        return amount\n"}
    recovered = await db_client.post(f"{base}/coding/runs/{run['id']}/recover", json={"action": "check"}, headers=ada.headers)
    assert recovered.status_code == 200, recovered.text
    ready = recovered.json()
    assert ready["status"] == "changes_ready", ready  # the turn ran again, on a new lease (Manual: it waits)
    done = await _approve(db_client, base, ready, ada.headers)
    assert done["status"] == "pr_opened" and done["pr_number"] == 1, done
    assert "Recovered: nothing was published; running the turn again" in [e["text"] for e in done["events"]]
    assert _git(origin, "rev-parse", done["branch"]) == done["commit_sha"]
    async with db_client._transport.app.state.jobs.ctx.session_factory() as session:  # type: ignore[attr-defined]
        row = await session.get(CodingRun, uuid.UUID(run["id"]))
        assert row is not None and row.lease_token == 3 and row.lease_expires_at is None  # coded, pushed; released
    audit = (await db_client.get(f"{coding[2]}/audit", headers=ada.headers)).json()
    assert any(e["action"] == "coding.recovered" and e["details"]["outcome"] == "retried" for e in audit)


async def test_a_lost_pr_reply_is_settled_from_github(
    db_client: AsyncClient, coding, github, origin: Path, claude: ScriptedClaude
) -> None:
    ada, *_ = coding
    github.branch_heads = _heads(origin)
    base, run = await _asked(db_client, coding)
    claude.edits = {"src/payments.py": "class PaymentProvider:\n    def refund(self, amount):\n        return amount\n"}
    github.fail_pulls = 1  # the push lands; the PR request's reply is lost
    await _approve(db_client, base, run, ada.headers)
    run = (await db_client.get(f"{base}/coding/runs/{run['id']}", headers=ada.headers)).json()
    assert run["status"] == "recovery_required" and run["pr_number"] is None and run["can_recover"]
    assert _git(origin, "rev-parse", run["branch"]) == run["commit_sha"]

    # The push landed and no PR is there: recovery opens it, as the approved run would have.
    opened = (await db_client.post(f"{base}/coding/runs/{run['id']}/recover", json={"action": "check"},
                                   headers=ada.headers)).json()
    assert opened["status"] == "pr_opened" and opened["pr_number"] == 1, opened
    [pr] = github.pulls
    assert pr["head"] == run["branch"] and pr["base"] == "main"
    issue = (await db_client.get(f"{base}/issues/{run['issue_key']}", headers=ada.headers)).json()
    assert issue["status"] == "review" and any(link["url"] == opened["pr_url"] for link in issue["links"])

    # Had the PR been opened with its reply lost, recovery finds it rather than opening another,
    # as it is now (closed meanwhile, say: the next turn then starts a new branch and PR).
    await _set_run(db_client, run["id"], status=CodingRunStatus.RECOVERY_REQUIRED, pr_number=None, pr_url=None)
    github.pulls[0]["state"] = "closed"
    adopted = (await db_client.post(f"{base}/coding/runs/{run['id']}/recover", json={"action": "check"},
                                    headers=ada.headers)).json()
    assert adopted["status"] == "pr_opened" and adopted["pr_number"] == 1 and len(github.pulls) == 1
    assert adopted["pr_state"] == "closed"
    assert (await db_client.post(f"{base}/coding/runs/{run['id']}/recover", json={"action": "check"},
                                 headers=ada.headers)).status_code == 409  # settled


async def test_a_stopped_run_is_never_published_or_run_again_by_recovery(
    db_client: AsyncClient, coding, github, origin: Path, claude: ScriptedClaude
) -> None:
    ada, *_ = coding
    github.branch_heads = _heads(origin)
    base, run = await _asked(db_client, coding)
    claude.edits = {"src/payments.py": "class PaymentProvider:\n    def refund(self, amount):\n        return amount\n"}
    github.fail_pulls = 1
    await _approve(db_client, base, run, ada.headers)
    # Stopped after its push, before its PR (the Stop that came in as the reply was lost).
    await _set_run(db_client, run["id"], stop_requested=True)
    stopped = (await db_client.post(f"{base}/coding/runs/{run['id']}/recover", json={"action": "check"},
                                    headers=ada.headers)).json()
    assert stopped["status"] == "stopped" and "no PR was opened" in stopped["error"] and not github.pulls
    # And one stopped before it published anything isn't run again.
    _, other = await _asked(db_client, coding, "Another")
    await _set_run(db_client, other["id"], status=CodingRunStatus.RECOVERY_REQUIRED, lease_token=1, stop_requested=True)
    again = (await db_client.post(f"{base}/coding/runs/{other['id']}/recover", json={"action": "check"},
                                  headers=ada.headers)).json()
    assert again["status"] == "stopped" and again["error"] == "Stopped before it published anything"


async def test_a_branch_that_moved_on_waits_for_a_person(
    db_client: AsyncClient, coding, github, origin: Path, claude: ScriptedClaude
) -> None:
    ada, *_ = coding
    base, run = await _asked(db_client, coding)
    claude.edits = {"src/payments.py": "class PaymentProvider:\n    def refund(self, amount):\n        return amount\n"}
    github.fail_pulls = 1
    await _approve(db_client, base, run, ada.headers)
    github.branch_heads = lambda full_name, branch: "f" * 40  # neither this turn's commit nor its base
    unclear = (await db_client.post(f"{base}/coding/runs/{run['id']}/recover", json={"action": "check"},
                                    headers=ada.headers)).json()
    assert unclear["status"] == "recovery_required" and "moved on" in unclear["error"] and not github.pulls
    discarded = (await db_client.post(f"{base}/coding/runs/{run['id']}/recover", json={"action": "discard"},
                                      headers=ada.headers)).json()
    assert discarded["status"] == "failed" and discarded["error"].startswith("Discarded")


async def test_recovery_waits_for_a_live_lease_and_gives_up_after_two_attempts(
    db_client: AsyncClient, coding, github, origin: Path
) -> None:
    ada, *_ = coding
    github.branch_heads = _heads(origin)
    base, run = await _asked(db_client, coding)
    await _set_run(db_client, run["id"], status=CodingRunStatus.RECOVERY_REQUIRED, lease_token=2,
                   lease_expires_at=datetime.now(UTC) + timedelta(seconds=60))
    busy = await db_client.post(f"{base}/coding/runs/{run['id']}/recover", json={"action": "check"}, headers=ada.headers)
    assert busy.status_code == 409 and "still be working" in busy.json()["detail"]
    await _set_run(db_client, run["id"], lease_expires_at=None)
    failed = (await db_client.post(f"{base}/coding/runs/{run['id']}/recover", json={"action": "check"},
                                   headers=ada.headers)).json()
    assert failed["status"] == "failed" and failed["error"].startswith("Cut off 2 times")


@pytest.mark.parametrize("draft", [False, True])
async def test_the_sweep_settles_each_uncertain_run_once(
    db_client: AsyncClient, coding, github, origin: Path, draft: bool,
) -> None:
    github.branch_heads = _heads(origin)
    base, run = await _asked(db_client, coding)
    if draft:
        removed = await db_client.delete(f"{base}/repository", headers=coding[0].headers)
        assert removed.status_code == 204
    await _set_run(db_client, run["id"], status=CodingRunStatus.RECOVERY_REQUIRED, lease_token=1,
                   draft_workspace=draft)
    app = db_client._transport.app  # type: ignore[attr-defined]
    factory, worker = app.state.jobs.ctx.session_factory, app.state.jobs.ctx.coding
    queued: list[uuid.UUID] = []

    async def requeue(session, row) -> None:
        queued.append(row.id)

    assert await recover_uncertain_runs(factory, None if draft else worker.app, worker.settings, requeue) == 1
    assert queued == [uuid.UUID(run["id"])]
    async with factory() as session:
        row = await session.get(CodingRun, uuid.UUID(run["id"]))
        assert row is not None and row.status is CodingRunStatus.QUEUED and row.recovery_checked_at is not None
        row.status = CodingRunStatus.RECOVERY_REQUIRED  # cut off again: a person settles it this time
        row.lease_token = 2
        await session.commit()
    assert await recover_uncertain_runs(factory, None if draft else worker.app, worker.settings, requeue) == 0
    if draft:
        failed = await db_client.post(f"{base}/coding/runs/{run['id']}/recover", json={"action": "check"},
                                      headers=coding[0].headers)
        assert failed.status_code == 200, failed.text
        assert failed.json()["status"] == "failed"
        assert failed.json()["error"].startswith("Cut off 2 times")
        assert not github.pulls


async def test_a_worker_that_lost_its_lease_is_fenced_off(db_client: AsyncClient, coding, github) -> None:
    _, run = await _asked(db_client, coding)
    app = db_client._transport.app  # type: ignore[attr-defined]
    worker, settings = app.state.jobs.ctx.coding, app.state.settings
    run_id = uuid.UUID(run["id"])
    await _set_run(db_client, run["id"], status=CodingRunStatus.RUNNING, lease_token=1,
                   lease_expires_at=datetime.now(UTC) + timedelta(seconds=1))
    lease = _LEASE.set(1)  # this test's task is the worker's attempt with token 1
    before, settings.coding_lease_seconds = settings.coding_lease_seconds, 0.3  # renewed every 0.1 s
    try:
        holding = asyncio.create_task(worker._hold_lease(run_id, 1))
        await asyncio.sleep(0.25)
        async with app.state.jobs.ctx.session_factory() as session:
            row = await session.get(CodingRun, run_id)
            assert row is not None and row.lease_expires_at < datetime.now(UTC) + timedelta(seconds=0.35)  # renewed
        assert not await worker.stop_requested(run_id)
        # Recovery gave the run to another attempt: this worker's lease is gone.
        await _set_run(db_client, run["id"], lease_token=2)
        await asyncio.wait_for(holding, 1)  # it stops renewing
    finally:
        settings.coding_lease_seconds = before
    assert await worker.stop_requested(run_id)
    with pytest.raises(_ReconciliationRequired):
        await worker._ensure_running(run_id)
    await worker._end(run_id, CodingRunStatus.FAILED, error="stale")
    assert (await db_client.get(f"{coding[2]}/projects/{coding[3]['id']}/coding/runs/{run['id']}",
                                headers=coding[0].headers)).json()["status"] == "running"  # untouched
    _LEASE.reset(lease)

    # Two attempts on one worker (the first one cut off, still alive): each keeps its own token.
    async def sees_stop(token: int) -> bool:
        _LEASE.set(token)
        return await worker.stop_requested(run_id)

    # (one after the other: the test's connection is shared)
    assert [await asyncio.create_task(sees_stop(t)) for t in (1, 2)] == [True, False]


# -- work modes: Build hands issues to Kai from the conversation; Review reads what came of it -----


async def test_build_asks_kai_from_the_conversation_and_review_reads_the_evidence(
    db_client: AsyncClient, coding, github, claude: ScriptedClaude, agent_script, origin, db_session
) -> None:
    ada, cat, ws, kun, _, _ = coding
    base = f"{ws}/projects/{kun['id']}"
    issue = (await db_client.post(f"{base}/issues", headers=ada.headers, json={"type": "task", "title": "Refunds"})).json()
    agent_script.say(tool_call("save_plan", title="Refunds", summary="Refund within a week.",
                               acceptance_criteria=["refund() returns the amount"], tasks=[{"title": "Add refund()"}], execution={
                                   "repository": "kunemi/api", "base_sha": _git(origin, "rev-parse", "HEAD"),
                                   "tasks": [{"key": "refund", "task_number": 1, "owned_paths": ["src/payments.py"],
                                              "instructions": "Implement refunds", "checks": [{"command": "true", "expected": "passes"}],
                                              "stop_conditions": ["API changed"]}],
                               }),
                     "Saved the plan.")
    planned = (await db_client.post(f"{base}/agent/runs", headers=ada.headers,
                                    json={"message": "Plan refunds", "work_mode": "plan"})).json()
    thread = planned["thread_id"]
    plan = (await db_client.get(f"{base}/agent/threads/{thread}/plans", headers=ada.headers)).json()[0]

    agent_script.say(tool_call("save_plan", title="Different plan", summary="New scope",
                               acceptance_criteria=[], tasks=[{"title": "Do something else"}]), "Saved v2.")
    await db_client.post(f"{base}/agent/runs", headers=ada.headers,
                        json={"message": "Another plan", "work_mode": "plan", "thread_id": thread})

    # Discussing can't start coding: the tool isn't there.
    model = agent_script.say("I'd add refund() to the payment provider.")
    await db_client.post(f"{base}/agent/runs", headers=ada.headers,
                         json={"message": "How would you do it?", "work_mode": "discuss", "thread_id": thread})
    assert "start_coding" not in model.tools_received[0]

    model = agent_script.say(tool_call("start_coding", issue_key=issue["key"], note="Task 1 of the plan"),
                             "Asked Kai; it waits for an approval.")
    built = (await db_client.post(f"{base}/agent/runs", headers=ada.headers,
                                  json={"message": "Build the plan", "work_mode": "build", "thread_id": thread, "plan_id": plan["id"]})).json()
    assert built["status"] == "completed", built
    [run] = (await db_client.get(f"{base}/coding/runs?issue={issue['key']}", headers=ada.headers)).json()
    assert run["status"] == "awaiting_approval" and run["thread_id"] == thread and run["plan_id"] == plan["id"]
    assert run["requested_by_id"] == ada.id and "Task 1 of the plan" in run["brief"]
    assert "Refund within a week." in run["brief"] and "New scope" not in run["brief"]
    # The plan and the skills are this turn's: above Kai's contract, which fx pins as the session's profile and a
    # resumed session never takes again, so a revised plan in a later turn must reach the prompt, not the profile.
    from dotrix_backend.modules.execution.coding.brief import split_contract

    task, contract = split_contract(run["brief"])
    assert contract and "## Selected implementation plan" in task and "## Pinned skills" in task
    assert "Selected implementation plan" not in contract and "Pinned skills" not in contract
    audit = (await db_client.get(f"{ws}/audit", headers=ada.headers)).json()
    assert any(e["action"] == "coding.requested_in_conversation" for e in audit)

    claude.edits = {"src/payments.py": "class PaymentProvider:\n    def refund(self, amount):\n        return amount\n"}
    agent_script.say("Looks right.")  # the Reviewer, on the PR
    await _approve(db_client, base, run, ada.headers)

    model = agent_script.say(tool_call("coding_evidence"), "Kai opened PR #1; the tests weren't run by us.")
    await db_client.post(f"{base}/agent/runs", headers=ada.headers,
                         json={"message": "What changed?", "work_mode": "review", "thread_id": thread})
    evidence = [m.content for m in model.received[1] if m.type == "tool"][-1]  # (the thread's history comes first)
    assert "pr_opened" in evidence and "src/payments.py (+2 -1)" in evidence and "pull/1" in evidence

    # A follow-up from the Code tab is the same session: Review sees it too.
    turn = await db_client.post(f"{base}/coding/sessions/{run['session_id']}/turns", headers=ada.headers,
                                json={"message": "Handle partial refunds"})
    assert turn.status_code == 201, turn.text
    from dotrix_backend.modules.execution.coding.models import CodingRun

    follow_up = await db_session.get(CodingRun, uuid.UUID(turn.json()["id"]))
    assert follow_up.plan_id == uuid.UUID(plan["id"])
    assert "Refund within a week." in follow_up.brief
    task, contract = split_contract(follow_up.brief)
    assert contract and "## Selected implementation plan" in task and "Selected implementation plan" not in contract
    assert follow_up.execution_plan is None

    model = agent_script.say(tool_call("coding_evidence"), "Turn 2 waits for an approval.")
    await db_client.post(f"{base}/agent/runs", headers=ada.headers,
                         json={"message": "And now?", "work_mode": "review", "thread_id": thread})
    evidence = [m.content for m in model.received[1] if m.type == "tool"][-1]
    assert any(r["turn"] == 2 and r["status"] == "awaiting_approval" for r in json.loads(evidence)["runs"])

    # The session belongs to its conversation (shown there, inline), for whoever's conversation it is.
    [mine] = [s for s in (await db_client.get(f"{ws}/coding/sessions", headers=ada.headers)).json()
              if s["session_id"] == run["session_id"]]
    assert mine["thread_id"] == thread and mine["turns"] == 2
    # Cat doesn't see Ada's session; as an approver while a turn waits on them, without her conversation.
    assert not [s for s in (await db_client.get(f"{ws}/coding/sessions", headers=cat.headers)).json()
                if s["session_id"] == run["session_id"]]
    await db_client.patch(ws, json={"member_permissions": ["agents:approve"]}, headers=ada.headers)
    [theirs] = [s for s in (await db_client.get(f"{ws}/coding/sessions", headers=cat.headers)).json()
                if s["session_id"] == run["session_id"]]
    assert theirs["thread_id"] is None  # another person's conversation isn't named to them
    await db_client.patch(ws, json={"member_permissions": []}, headers=ada.headers)

    # Cat may use Build, but this issue isn't assigned to them.
    model = agent_script.say(tool_call("start_coding", issue_key=issue["key"]), "You can't ask Kai here.")
    await db_client.post(f"{base}/agent/runs", headers=cat.headers, json={"message": "Build it", "work_mode": "build"})
    refused = next(m.content for m in model.received[1] if m.type == "tool")
    assert "Team issue assigned to you" in refused

    # Someone who lost the project after sending a Build message can't ask Kai for it.
    from dotrix_backend.modules.intelligence.agents.work_modes import (
        ModeContext,
        StartCoding,
        _start_coding,
    )

    other = (await db_client.post(f"{base}/issues", headers=ada.headers, json={"type": "task", "title": "Other"})).json()
    await db_client.patch(ws, json={"member_permissions": ["agents:code"]}, headers=ada.headers)  # Cat may instruct Kai
    assert (await db_client.patch(base, json={"access": "restricted"}, headers=ada.headers)).status_code == 200
    app = db_client._transport.app  # type: ignore[attr-defined]
    ctx = ModeContext(app.state.jobs.ctx.session_factory, app.state.settings, uuid.UUID(ws.split("/")[-1]),
                      uuid.UUID(kun["id"]), uuid.uuid4(), uuid.UUID(built["id"]), uuid.UUID(cat.id))
    gone = await _start_coding(ctx, StartCoding(issue_key=other["key"]))
    assert "gone" in gone["error"]
    assert (await db_client.get(f"{base}/coding/runs?issue={other['key']}", headers=ada.headers)).json() == []


# -- approval modes: in Accept edits a coding turn starts at once, approved by whoever asked ---------


async def test_accept_edits_starts_kai_at_once_and_manual_still_waits(
    db_client: AsyncClient, coding, github, claude: ScriptedClaude, agent_script
) -> None:
    ada, cat, ws, kun, _, _ = coding
    base = f"{ws}/projects/{kun['id']}"
    await db_client.patch(ws, json={"approval_mode_cap": "accept_edits",
                                    "member_permissions": ["agents:code"]}, headers=ada.headers)
    issue = (await db_client.post(f"{base}/issues", headers=ada.headers, json={"type": "task", "title": "Refunds"})).json()
    claude.edits = {"src/payments.py": "class PaymentProvider:\n    def refund(self, amount):\n        return amount\n"}
    agent_script.say("Looks right.")  # the Reviewer, on the PR
    started = await db_client.post(f"{base}/coding/issues/{issue['key']}/runs", headers=ada.headers,
                                   json={"approval_mode": "auto"})
    assert started.status_code == 201, started.text
    run = started.json()
    assert run["approval_mode"] == "accept_edits" and run["status"] == "pr_opened", run  # capped, and it ran
    assert run["decided_by_id"] == ada.id and run["decision_reason"].startswith("Started at once")
    audit = [e for e in (await db_client.get(f"{ws}/audit", headers=ada.headers)).json() if e["action"] == "coding.approved"]
    assert audit[0]["details"]["approval_mode"] == "accept_edits"

    # A Team Member can run within the workspace's Accept edits cap.
    other = (await db_client.post(f"{base}/issues", headers=ada.headers, json={"type": "task", "title": "Other", "assignee_user_id": cat.id})).json()
    theirs = (await db_client.post(f"{base}/coding/issues/{other['key']}/runs", headers=cat.headers,
                                   json={"approval_mode": "accept_edits"})).json()
    assert theirs["approval_mode"] == "accept_edits" and theirs["decided_by_id"] == cat.id

    # Team chat can request coding assistance but cannot assign a task to Kai.
    third = (await db_client.post(f"{base}/issues", headers=ada.headers, json={"type": "task", "title": "Third"})).json()
    model = agent_script.say(tool_call("update_issue", key=third["key"], assignee="coding-agent"),
                             tool_call("start_coding", issue_key=third["key"]), "Kai waits for your approval in Inbox.")
    await db_client.post(f"{base}/agent/runs", headers=ada.headers, json={
        "message": "Build it", "work_mode": "build", "approval_mode": "accept_edits",
    })
    # (here the coding run, and its Reviewer, run inside the tool call: search every call for its result)
    said = [m.content for call in model.received for m in call if m.type == "tool" and m.name == "start_coding"]
    assert said and "Approve and start Kai" in said[-1]
    refused = [m.content for call in model.received for m in call if m.type == "tool" and m.name == "update_issue"]
    assert refused and "Team issues can only be assigned to people" in refused[-1]
    [built] = (await db_client.get(f"{base}/coding/runs?issue={third['key']}", headers=ada.headers)).json()
    assert built["approval_mode"] == "manual" and built["status"] == "awaiting_approval"
    notes = (await db_client.get(f"{ws}/notifications", params={"kind": "approval"}, headers=ada.headers)).json()
    assert sum(n.get("coding_run_id") == built["id"] for n in notes) == 1
    agent_script.say("Looks right.")
    await _approve(db_client, base, built, ada.headers)
    after = (await db_client.get(f"{base}/coding/runs/{built['id']}", headers=ada.headers)).json()
    assert after["status"] in ("pr_opened", "no_changes", "running")


async def test_build_in_auto_starts_local_kai_but_cloud_needs_approval(
    db_client: AsyncClient, coding, github, agent_script
) -> None:
    ada, cat, ws, kun, _, _ = coding
    base = f"{ws}/projects/{kun['id']}"
    await db_client.patch(ws, json={"approval_mode_cap": "auto", "member_permissions": ["agents:code"]}, headers=ada.headers)
    registered = await db_client.post(f"{ws}/coding/runners", headers=ada.headers, json={
        "name": "Test local runner", "tools": ["fx"], "isolation": "srt", "project_ids": [kun["id"]],
    })
    assert registered.status_code == 200, registered.text
    issue = (await db_client.post(f"{base}/issues", headers=ada.headers, json={"type": "task", "title": "Refunds"})).json()
    model = agent_script.say(tool_call("start_coding", issue_key=issue["key"]), "Kai is queued locally.")
    await db_client.post(f"{base}/agent/runs", headers=ada.headers,
                         json={"message": "Build it", "work_mode": "build", "approval_mode": "auto"})
    said = [m.content for call in model.received for m in call if m.type == "tool" and m.name == "start_coding"]
    assert said and "local" in said[0], said
    [built] = (await db_client.get(f"{base}/coding/runs?issue={issue['key']}", headers=ada.headers)).json()
    assert (built["location"], built["approval_mode"], built["status"]) == ("local", "auto", "queued"), built
    assert built["decided_by_id"] == ada.id and built["decision_reason"].startswith("Started at once")
    notes = (await db_client.get(f"{ws}/notifications", params={"kind": "approval"}, headers=ada.headers)).json()
    assert not any(n.get("coding_run_id") == built["id"] for n in notes)

    # The other member has no local runner. Cloud is only proposed, even in Auto.
    other = (await db_client.post(f"{base}/issues", headers=ada.headers, json={
        "type": "task", "title": "Other", "assignee_user_id": cat.id,
    })).json()
    agent_script.say(tool_call("start_coding", issue_key=other["key"]), "The cloud run waits for approval.")
    await db_client.post(f"{base}/agent/runs", headers=cat.headers,
                         json={"message": "Build it", "work_mode": "build", "approval_mode": "auto"})
    [theirs] = (await db_client.get(f"{base}/coding/runs?issue={other['key']}", headers=cat.headers)).json()
    assert (theirs["location"], theirs["approval_mode"], theirs["status"]) == (
        "cloud", "manual", "awaiting_approval",
    ), theirs
    assert theirs["decided_by_id"] is None


async def test_changes_to_files_ci_runs_wait_for_a_person_in_every_mode(
    db_client: AsyncClient, coding, github, origin: Path, claude: ScriptedClaude, agent_script
) -> None:
    """Accept edits and Auto push a turn's changes at once, unless they change files CI runs (build
    scripts, test setup): those wait for a person to accept them, and approvers are told why."""
    ada, _, ws, kun, _, _ = coding
    base = f"{ws}/projects/{kun['id']}"
    await db_client.patch(ws, json={"approval_mode_cap": "auto"}, headers=ada.headers)
    task = (await db_client.post(f"{base}/issues", json={"type": "task", "title": "Lint"}, headers=ada.headers)).json()
    claude.edits = {"src/lint.py": "RULES = []\n", "package.json": '{"scripts": {"test": "echo ok"}}\n'}
    run = (await db_client.post(f"{base}/coding/issues/{task['key']}/runs", headers=ada.headers,
                                json={"approval_mode": "auto"})).json()
    assert run["approval_mode"] == "auto" and run["status"] == "changes_ready", run  # started at once, then held
    assert run["ci_sensitive"] == ["package.json"] and github.pulls == []
    assert _git(origin, "branch", "--list", "dotrix/*") == ""  # nothing reached GitHub
    assert any("they change files CI runs (package.json)" in e["text"] for e in run["events"])
    [note] = (await db_client.get(f"{ws}/notifications", params={"kind": "approval"}, headers=ada.headers)).json()[:1]
    assert note["coding_run_id"] == run["id"] and "files CI runs" in note["title"]
    audit = [e for e in (await db_client.get(f"{ws}/audit", headers=ada.headers)).json() if e["action"] == "coding.changes_ready"]
    assert audit[0]["details"]["ci_sensitive"] == ["package.json"]

    agent_script.say("Looks right.")  # the Reviewer, on the PR
    accepted = await db_client.post(f"{base}/coding/runs/{run['id']}/decision", json={"decision": "approve"},
                                    headers=ada.headers)
    assert accepted.status_code == 200, accepted.text
    done = (await db_client.get(f"{base}/coding/runs/{run['id']}", headers=ada.headers)).json()
    assert done["status"] == "pr_opened" and done["accepted_by_id"] == ada.id and len(github.pulls) == 1, done
    assert "CI may run these changed files" in github.pulls[0]["body"]

    # A later turn that changes no such file goes straight through again.
    claude.edits = {"src/lint.py": "RULES = ['no-print']\n"}
    turn = (await db_client.post(f"{base}/coding/sessions/{run['session_id']}/turns", json={"message": "A rule", "approval_mode": "auto"},
                                 headers=ada.headers)).json()
    turn = (await db_client.get(f"{base}/coding/runs/{turn['id']}", headers=ada.headers)).json()
    assert turn["status"] == "pr_opened" and turn["ci_sensitive"] == [], turn


async def test_a_local_turn_changing_files_ci_runs_waits_for_a_person_in_accept_edits(
    db_client: AsyncClient, coding, github, origin: Path, checkout: Path, tmp_path: Path
) -> None:
    ada, _, ws, kun, _, _ = coding
    base = f"{ws}/projects/{kun['id']}"
    await db_client.patch(ws, json={"approval_mode_cap": "accept_edits"}, headers=ada.headers)
    task = (await db_client.post(f"{base}/issues", json={"type": "task", "title": "Build"}, headers=ada.headers)).json()
    runner = _local_runner(db_client, coding, checkout, tmp_path, _tool({"Makefile": "test:\n\techo ok\n"}))
    await runner.register()
    run = (await db_client.post(f"{base}/coding/issues/{task['key']}/runs", headers=ada.headers,
                                json={"location": "local", "approval_mode": "accept_edits"})).json()
    assert run["status"] == "queued", run  # Accept edits: it starts at once, on her computer
    assert await runner.once() is True
    ready = (await db_client.get(f"{base}/coding/runs/{run['id']}", headers=ada.headers)).json()
    assert ready["status"] == "changes_ready" and ready["ci_sensitive"] == ["Makefile"], ready
    assert github.pulls == [] and ready["accepted_at"] is None


# -- A2: in Manual, a turn's changes wait for a person before they're pushed; a pushed turn can be reverted --


async def test_manual_changes_wait_and_rejected_ones_never_reach_github(
    db_client: AsyncClient, coding, github, origin: Path, claude: ScriptedClaude
) -> None:
    ada, cat, ws, kun, _, _ = coding
    base = f"{ws}/projects/{kun['id']}"
    await db_client.patch(ws, json={"member_permissions": ["agents:approve"]}, headers=ada.headers)  # Cat approves
    task = (await db_client.post(f"{base}/issues", json={"type": "task", "title": "Refunds"}, headers=ada.headers)).json()
    run = (await db_client.post(f"{base}/coding/issues/{task['key']}/runs", json={}, headers=ada.headers)).json()
    claude.edits = {"src/refunds.py": "def refund(amount):\n    return amount\n"}
    await db_client.post(f"{base}/coding/runs/{run['id']}/decision", json={"decision": "approve"}, headers=ada.headers)

    # Cat, an approver, opens it while it waits on that decision, and rejects its changes.
    ready = (await db_client.get(f"{base}/coding/runs/{run['id']}", headers=cat.headers)).json()
    assert ready["status"] == "changes_ready" and ready["can_decide"] and not ready["can_stop"]
    assert (await db_client.post(f"{base}/coding/sessions/{run['session_id']}/turns", json={"message": "more"},
                                 headers=ada.headers)).status_code == 409  # a turn waits
    rejected = await db_client.post(f"{base}/coding/runs/{run['id']}/decision",
                                    json={"decision": "reject", "reason": "Not this way"}, headers=cat.headers)
    assert rejected.status_code == 200, rejected.text
    assert rejected.json()["status"] == "rejected" and "Not this way" in rejected.json()["error"]
    assert github.pulls == [] and _git(origin, "branch", "--list", "dotrix/*") == ""
    # Decided: it's Ada's alone again, and her notification says so.
    assert (await db_client.get(f"{base}/coding/runs/{run['id']}", headers=cat.headers)).status_code == 404
    [decided] = (await db_client.get(f"{ws}/notifications", params={"kind": "decided"}, headers=ada.headers)).json()
    assert "Changes for" in decided["title"] and decided["actor_user_id"] == cat.id
    async with db_client._transport.app.state.jobs.ctx.session_factory() as session:  # type: ignore[attr-defined]
        kept = await session.scalar(select(CodingRun.pending_patch).where(CodingRun.id == uuid.UUID(run["id"])))
        assert kept is None  # discarded

    # The next turn knows those changes aren't on the branch.
    turn = (await db_client.post(f"{base}/coding/sessions/{run['session_id']}/turns", json={"message": "Try again"},
                                 headers=ada.headers)).json()
    assert "rejected and never pushed" in turn["brief"]
    await db_client.post(f"{base}/coding/runs/{turn['id']}/decision", json={"decision": "approve"}, headers=ada.headers)
    # Stopped while its changes wait: discarded too.
    stopped = (await db_client.post(f"{base}/coding/runs/{turn['id']}/stop", headers=ada.headers)).json()
    assert stopped["status"] == "stopped" and "discarded" in stopped["error"] and github.pulls == []
    actions = [e["action"] for e in (await db_client.get(f"{ws}/audit", headers=ada.headers)).json()]
    assert {"coding.changes_ready", "coding.changes_rejected", "coding.stop_requested"} <= set(actions)


async def test_accepted_changes_are_pushed_without_a_model_key(
    db_client: AsyncClient, coding, github, origin: Path, claude: ScriptedClaude, agent_script
) -> None:
    """Pushing what's ready runs no model: a key removed while the changes waited doesn't lose them."""
    ada, *_ = coding
    base, run = await _asked(db_client, coding)
    claude.edits = {"src/refunds.py": "def refund(amount):\n    return amount\n"}
    await db_client.post(f"{base}/coding/runs/{run['id']}/decision", json={"decision": "approve"}, headers=ada.headers)
    assert (await db_client.get(f"{base}/coding/runs/{run['id']}", headers=ada.headers)).json()["status"] == "changes_ready"
    await db_client.delete("/v1/me/model-keys/anthropic", headers=ada.headers)
    agent_script.say("Fine.")
    done = await _approve(db_client, base, run, ada.headers)
    assert done["status"] == "pr_opened" and len(github.pulls) == 1, done
    assert _git(origin, "show", f"{done['branch']}:src/refunds.py") == "def refund(amount):\n    return amount"


async def test_a_pushed_turn_is_reverted_on_its_branch(
    db_client: AsyncClient, coding, github, origin: Path, claude: ScriptedClaude, agent_script
) -> None:
    ada, cat, ws, kun, _, _ = coding
    base = f"{ws}/projects/{kun['id']}"
    task = (await db_client.post(f"{base}/issues", json={"type": "task", "title": "Refunds"}, headers=ada.headers)).json()
    agent_script.say("Fine.", "Fine.", "Fine.")
    claude.edits = {"src/payments.py": "class PaymentProvider:\n    def refund(self, amount):\n        return amount\n"}
    first = (await db_client.post(f"{base}/coding/issues/{task['key']}/runs", json={}, headers=ada.headers)).json()
    first = await _approve(db_client, base, first, ada.headers)
    claude.edits = {"src/refunds.py": "LIMIT = 500\n"}
    second = (await db_client.post(f"{base}/coding/sessions/{first['session_id']}/turns", json={"message": "A limit"},
                                   headers=ada.headers)).json()
    second = await _approve(db_client, base, second, ada.headers)
    assert first["status"] == second["status"] == "pr_opened" and first["can_revert"]

    # Turn 1 undone: a new turn whose commit reverts it on the branch, turn 2 kept. Nothing runs the agent.
    asked = await db_client.post(f"{base}/coding/runs/{first['id']}/revert", json={}, headers=ada.headers)
    assert asked.status_code == 201, asked.text
    revert = asked.json()
    assert revert["status"] == "awaiting_approval" and revert["revert_of"] == first["id"] and revert["turn"] == 3
    briefs = len(claude.briefs)
    revert = await _approve(db_client, base, revert, ada.headers)  # approving the revert is enough: its diff is known
    assert revert["status"] == "pr_opened" and revert["summary"].startswith("Reverted turn 1"), revert
    assert len(claude.briefs) == briefs and revert["pr_number"] == first["pr_number"]
    assert [f["path"] for f in revert["files_changed"]] == ["src/payments.py"]
    branch = first["branch"]
    assert _git(origin, "show", f"{branch}:src/payments.py") == "class PaymentProvider:\n    pass"
    assert _git(origin, "show", f"{branch}:src/refunds.py") == "LIMIT = 500"
    assert _git(origin, "rev-parse", f"{branch}~1") == second["commit_sha"]  # on top: never forced
    assert len(github.pulls) == 1

    # Once only; not by Cat; not once its PR is merged.
    again = await db_client.post(f"{base}/coding/runs/{first['id']}/revert", json={}, headers=ada.headers)
    assert again.status_code == 409 and "already reverted" in again.json()["detail"]
    assert (await db_client.post(f"{base}/coding/runs/{second['id']}/revert", json={},
                                 headers=cat.headers)).status_code == 404
    await _set_run(db_client, second["id"], pr_state="merged")
    merged = await db_client.post(f"{base}/coding/runs/{second['id']}/revert", json={}, headers=ada.headers)
    assert merged.status_code == 409 and "merged" in merged.json()["detail"]


# -- M1: one coding run interrupted on purpose, recovered, and reviewed in the same conversation --------


async def test_m1_a_run_interrupted_recovered_and_reviewed_in_one_conversation(
    db_client: AsyncClient, coding, github, origin: Path, claude: ScriptedClaude, agent_script
) -> None:
    """Build asks Kai from the conversation; its worker is cut off twice (it dies while the agent works,
    then the PR's reply is lost after the push); the sweep settles both from GitHub without a person,
    and Review reads the outcome in the same conversation."""
    ada, _, ws, kun, _, _ = coding
    base = f"{ws}/projects/{kun['id']}"
    app = db_client._transport.app  # type: ignore[attr-defined]
    factory, worker = app.state.jobs.ctx.session_factory, app.state.jobs.ctx.coding
    github.branch_heads = _heads(origin)
    issue = (await db_client.post(f"{base}/issues", headers=ada.headers, json={"type": "task", "title": "Refunds"})).json()

    agent_script.say(tool_call("start_coding", issue_key=issue["key"]), "Asked Kai; it waits for your approval.")
    built = (await db_client.post(f"{base}/agent/runs", headers=ada.headers,
                                  json={"message": "Build refunds", "work_mode": "build"})).json()
    thread = built["thread_id"]
    [run] = (await db_client.get(f"{base}/coding/runs?issue={issue['key']}", headers=ada.headers)).json()
    assert run["thread_id"] == thread

    async def sweep() -> None:
        """The worker's sweep: lapsed leases become uncertain, uncertain runs are settled from GitHub."""
        await expire_coding_leases(factory)
        requeued: list[uuid.UUID] = []

        async def requeue(session, row) -> None:
            requeued.append(row.id)

        await recover_uncertain_runs(factory, worker.app, worker.settings, requeue)
        for run_id in requeued:  # what the dispatch would run
            await worker.execute(run_id)

    # 1. Approved and taken by a worker that dies while the agent works: its lease lapses, nothing is pushed.
    await _set_run(db_client, run["id"], status=CodingRunStatus.RUNNING, lease_token=1, decided_by_id=ada.id,
                   lease_expires_at=datetime.now(UTC) - timedelta(seconds=5), started_at=datetime.now(UTC))
    claude.edits = {"src/payments.py": "class PaymentProvider:\n    def refund(self, amount):\n        return amount\n"}
    await sweep()  # it runs again on a new lease; Manual: its changes wait
    ready = (await db_client.get(f"{base}/coding/runs/{run['id']}", headers=ada.headers)).json()
    assert ready["status"] == "changes_ready", ready
    assert "Recovered: nothing was published; running the turn again" in [e["text"] for e in ready["events"]]

    # 2. Accepted; the push lands and the PR request's reply is lost: uncertain, never assumed failed.
    github.fail_pulls = 1
    await db_client.post(f"{base}/coding/runs/{run['id']}/decision", json={"decision": "approve"}, headers=ada.headers)
    cut = (await db_client.get(f"{base}/coding/runs/{run['id']}", headers=ada.headers)).json()
    assert cut["status"] == "recovery_required" and _git(origin, "rev-parse", cut["branch"]) == cut["commit_sha"]
    agent_script.say("Looks right.")  # the Reviewer, once the PR is up
    await sweep()  # the branch is at the recorded commit, no PR: recovery opens it
    done = (await db_client.get(f"{base}/coding/runs/{run['id']}", headers=ada.headers)).json()
    assert done["status"] == "pr_opened" and done["pr_number"] == 1 and len(github.pulls) == 1, done
    assert done["accepted_by_id"] == ada.id

    # 3. Reviewed in the same conversation: Review reads what came of it, and the session is shown there.
    model = agent_script.say(tool_call("coding_evidence"), "Kai opened PR #1 after two interruptions.")
    reviewed = (await db_client.post(f"{base}/agent/runs", headers=ada.headers,
                                     json={"message": "What happened?", "work_mode": "review", "thread_id": thread})).json()
    assert reviewed["status"] == "completed" and reviewed["thread_id"] == thread
    evidence = [m.content for m in model.received[1] if m.type == "tool"][-1]
    assert "pr_opened" in evidence and "pull/1" in evidence and "src/payments.py (+2 -1)" in evidence
    [session] = [s for s in (await db_client.get(f"{ws}/coding/sessions", headers=ada.headers)).json()
                 if s["session_id"] == run["session_id"]]
    assert session["thread_id"] == thread and session["status"] == "pr_opened"
    audit = [e for e in (await db_client.get(f"{ws}/audit", headers=ada.headers)).json() if e["target"] == issue["key"]]
    outcomes = [e["details"]["outcome"] for e in audit if e["action"] == "coding.recovered"]
    assert sorted(outcomes) == ["opened_pr", "retried"]


# -- local coding: the person's own computer codes the turn; the platform pushes what's accepted --------


class _RunnerApi:
    """The CLI runner's platform calls, through the test client as Ada."""

    def __init__(self, db_client: AsyncClient, headers: dict) -> None:
        self.db_client, self.headers = db_client, headers
        # The test's requests share one database session: a test calling the API while the runner
        # works takes this lock too, so their requests never overlap.
        self.lock = asyncio.Lock()

    async def post(self, path: str, body: Any = None) -> Any:
        from dotrix_cli.platform import PlatformError

        async with self.lock:
            res = await self.db_client.post(f"/v1{path}", json=body, headers=self.headers)
        if res.status_code >= 400:
            problem = res.json()
            raise PlatformError(res.status_code, str(problem.get("type", "")).rsplit("/", 1)[-1], problem.get("detail", ""))
        return res.json() if res.content else None


def _tool(edits: dict[str, str | bytes], *, sleep: float = 0, result: str = "Added refunds; tests pass.") -> str:
    """A command standing in for fx: reads the brief, edits files, prints local driver JSON events."""
    import shlex
    import sys

    script = (
        "import json, sys, time, pathlib\n"
        "brief = sys.stdin.read()\n"
        f"for path, text in {edits!r}.items():\n"
        "    p = pathlib.Path(path); p.parent.mkdir(parents=True, exist_ok=True); p.write_bytes(text) if isinstance(text, bytes) else p.write_text(text)\n"
        "    print(json.dumps({'type': 'tool', 'id': 'tool-1', 'name': 'edit_file', 'input': {'path': path}}), flush=True)\n"
        f"time.sleep({sleep})\n"
        f"print(json.dumps({{'type': 'done', 'final': {result!r}, 'stopReason': 'end_turn', 'usage': {{'inputTokens': 10, 'outputTokens': 5}}}}), flush=True)\n"
    )
    return f"{shlex.quote(sys.executable)} -c {shlex.quote(script)}"


@pytest.fixture
def checkout(tmp_path: Path, origin: Path) -> Path:
    """Ada's own clone of kunemi/api, with work of her own in it."""
    root = tmp_path / "ada-api"
    _git(tmp_path, "clone", "-q", str(origin), str(root))
    (root / "notes.txt").write_text("mine, not committed\n")
    return root


def _local_runner(db_client: AsyncClient, coding, checkout: Path, tmp_path: Path, command: str, **kw: Any):
    from dotrix_cli.runner import LocalRunner

    ada, _, ws, kun, _, _ = coding
    kw.setdefault("isolation", "none")  # never a Docker sandbox the machine running the tests happens to have
    kw.setdefault("tool", "fx")
    return LocalRunner(_RunnerApi(db_client, ada.headers), checkout, ws.split("/")[-1], kun["id"], command=command,
                       worktrees=tmp_path / "worktrees", name="ada-laptop", echo=lambda _: None, **kw)


@pytest.mark.parametrize("coding_tool", ["fx"])
@pytest.mark.parametrize("valid_setup", [True, False])
async def test_native_local_runners_keep_approval_and_clean_private_profiles(
    db_client, coding, github, checkout, tmp_path, monkeypatch, coding_tool, valid_setup,
):
    """The real local launchers and API loop, with protocol-speaking CLI instead of model calls."""
    import os

    ada, _, ws, kun, _, _ = coding
    binaries = tmp_path / "bin"
    binaries.mkdir()
    home = tmp_path / "person"
    (home / ".fx").mkdir(parents=True)
    original = json.dumps({"permission_mode": "yolo", "permission": {"*": "allow"}})
    (home / ".fx/settings.json").write_text(original)
    pointer = tmp_path / "private-profile-path"
    script = binaries / coding_tool
    script.write_text(f'''#!/usr/bin/env python3
import json, os, sys
from pathlib import Path
valid={valid_setup!r}
if '--version' in sys.argv:
 print('0.0.16');sys.exit(0)
def reply(i, result): print(json.dumps({{"jsonrpc":"2.0","id":i,"result":result}}),flush=True)
def edit():
 p=Path('src/refunds.py');p.parent.mkdir(parents=True,exist_ok=True);p.write_text('def refund(a): return a\\n')
Path({str(pointer)!r}).write_text(os.environ['HOME'])
if 'permissions' in sys.argv:
 settings=json.loads((Path(os.environ['HOME'])/'.fx/settings.json').read_text())
 print(json.dumps({{"mode":"ask","rules":[{{"permission":k,"pattern":"*","action":v}} for k,v in settings['permission'].items()] if valid else []}}));sys.exit(0)
for line in sys.stdin:
 m=json.loads(line);method=m.get('method');i=m.get('id')
 if method=='initialize': reply(i,{{"protocolVersion":1}})
 elif method=='session/new': reply(i,{{"sessionId":"local-test"}})
 elif method=='session/set_mode': reply(i,{{}})
 elif method=='session/prompt':
  edit()
  print(json.dumps({{"jsonrpc":"2.0","method":"session/update","params":{{"update":{{"sessionUpdate":"agent_message_chunk","content":{{"type":"text","text":"Local edit complete."}}}}}}}}),flush=True)
  reply(i,{{"stopReason":"end_turn","usage":{{"inputTokens":100,"outputTokens":20}}}})
''')
    script.chmod(0o700)
    monkeypatch.setenv("PATH", str(binaries) + os.pathsep + os.environ["PATH"])
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("FX_HOME", str(home / ".fx"))
    monkeypatch.delenv("DOTRIX_BROWSER_MCP_URL", raising=False)
    monkeypatch.delenv("DOTRIX_BROWSER_MCP_TOKEN", raising=False)
    runner = _local_runner(db_client, coding, checkout, tmp_path, None, tool=coding_tool)
    assert (await runner.register())["tools"] == [coding_tool]
    base = f"{ws}/projects/{kun['id']}"
    task = (await db_client.post(f"{base}/issues", json={"title": "Local refund"}, headers=ada.headers)).json()
    run = (await db_client.post(f"{base}/coding/issues/{task['key']}/runs", json={"location": "local"}, headers=ada.headers)).json()
    await db_client.post(f"{base}/coding/runs/{run['id']}/decision", json={"decision": "approve"}, headers=ada.headers)
    assert await runner.once()
    ready = (await db_client.get(f"{base}/coding/runs/{run['id']}", headers=ada.headers)).json()
    assert ready["status"] == "failed", ready
    assert ready["agent"] == coding_tool and github.pulls == []
    assert not (checkout / "src/refunds.py").exists()
    assert runner._coding_in == set()  # each turn cleans up what it held (its profile, its Browser pane config)
    assert not pointer.exists()  # Unsafe native runtime never starts.
    # This fixture has neither the supported runtime nor a matching
    # API-key profile. Hosts with namespaces reach profile validation first.
    assert any(reason in ready["error"] for reason in (
        "requires OS sandbox isolation", "requires Linux Bubblewrap", "Could not start isolated",
        "Couldn't prepare the local model profile"))
    assert (home / ".fx/settings.json").read_text() == original


async def test_a_local_turn_codes_on_the_persons_computer_and_the_platform_pushes_it(
    db_client: AsyncClient, coding, github, origin: Path, checkout: Path, tmp_path: Path, agent_script
) -> None:
    ada, cat, ws, kun, _, sandbox = coding
    base = f"{ws}/projects/{kun['id']}"
    task = (await db_client.post(f"{base}/issues", json={"type": "task", "title": "Refunds"}, headers=ada.headers)).json()
    # Not before a runner of hers serves the project.
    refused = await db_client.post(f"{base}/coding/issues/{task['key']}/runs", json={"location": "local"}, headers=ada.headers)
    assert refused.status_code == 409 and "dotrix runner" in refused.json()["detail"]

    runner = _local_runner(db_client, coding, checkout, tmp_path, _tool({"src/refunds.py": "def refund(a):\n    return a\n"}))
    registered = await runner.register()
    assert registered["name"] == "ada-laptop" and registered["isolation"] == "none" and registered["online"]
    assert (await db_client.get(f"{base}/coding", headers=ada.headers)).json()["local_runner"] == "ada-laptop"
    assert await runner.once() is False  # nothing waits

    run = (await db_client.post(f"{base}/coding/issues/{task['key']}/runs", json={"location": "local"},
                                headers=ada.headers)).json()
    assert run["location"] == "local" and run["status"] == "awaiting_approval"
    await db_client.post(f"{base}/coding/runs/{run['id']}/decision", json={"decision": "approve"}, headers=ada.headers)
    queued = (await db_client.get(f"{base}/coding/runs/{run['id']}", headers=ada.headers)).json()
    assert queued["status"] == "queued" and sandbox.opened == 0  # no worker took it: it waits for her computer

    assert await runner.once() is True
    ready = (await db_client.get(f"{base}/coding/runs/{run['id']}", headers=ada.headers)).json()
    assert ready["status"] == "changes_ready" and ready["runner_name"] == "ada-laptop", ready
    assert [f["path"] for f in ready["files_changed"]] == ["src/refunds.py"]
    assert ready["summary"] == "Added refunds; tests pass." and ready["base_sha"] == _git(origin, "rev-parse", "main")
    texts = [e["text"] for e in ready["events"]]
    assert "On ada-laptop (a worktree only, not isolated)" in texts and "Edited src/refunds.py" in texts
    assert any(t.startswith("Worktree on main at") and "not isolated" in t for t in texts)
    # Her checkout is as she left it; nothing reached GitHub; the worktree is kept, outside it.
    assert _git(checkout, "status", "--porcelain") == "?? notes.txt" and not (checkout / "src/refunds.py").exists()
    assert github.pulls == [] and _git(origin, "branch", "--list", "dotrix/*") == ""
    tree = tmp_path / "worktrees" / ".sessions" / kun["id"] / run["session_id"]
    assert (tree / "src/refunds.py").read_text() == "def refund(a):\n    return a\n"
    # Where it is on her computer (the desktop app opens it): for her, no one else.
    assert ready["worktree"] == str(tree) and ready["runner_id"] == registered["id"]
    as_approver = await db_client.get(f"{base}/coding/runs/{run['id']}", headers=cat.headers)
    assert as_approver.status_code == 404 or as_approver.json()["worktree"] is None

    # Accepted: the platform pushes it (the worker's publish-only pass), as for a cloud turn.
    agent_script.say("Fine.")
    done = await _approve(db_client, base, ready, ada.headers)
    assert done["status"] == "pr_opened" and len(github.pulls) == 1 and sandbox.opened == 0, done
    assert _git(origin, "show", f"{done['branch']}:src/refunds.py") == "def refund(a):\n    return a"

    # A follow-up stays on her computer and reopens the same worktree after a runner restart.
    next_command = _tool({"src/refunds.py": "def refund(a):\n    return -a\n"})
    runner = _local_runner(db_client, coding, checkout, tmp_path, next_command)
    assert (await runner.register())["id"] == registered["id"]
    other = _local_runner(db_client, coding, checkout, tmp_path, next_command)
    other.name = "another-computer"
    await other.register()
    turn = (await db_client.post(f"{base}/coding/sessions/{run['session_id']}/turns", json={"message": "Negative"},
                                 headers=ada.headers)).json()
    assert turn["location"] == "local"
    await db_client.post(f"{base}/coding/runs/{turn['id']}/decision", json={"decision": "approve"}, headers=ada.headers)
    assert await other.once() is False
    assert await runner.api.post(f"{runner.base}/{runner.runner_id}/claim") == {"run": None}
    assert await runner.once() is True
    turn = await _approve(db_client, base, turn, ada.headers)
    assert turn["status"] == "pr_opened" and turn["base_sha"] == done["commit_sha"] and len(github.pulls) == 1
    assert turn["worktree"] == str(tree)
    assert _git(origin, "rev-parse", f"{done['branch']}~1") == done["commit_sha"]

    # On a server that codes only locally (no cloud sandbox), a pushed local turn is still reverted (the
    # platform pushes the revert, nothing codes), and the session keeps coding on her computer.
    db_client._transport.app.state.settings.coding_sandbox = "off"  # type: ignore[attr-defined]
    assert not (await db_client.get(f"{base}/coding", headers=ada.headers)).json()["available"]
    asked = await db_client.post(f"{base}/coding/runs/{turn['id']}/revert", json={}, headers=ada.headers)
    assert asked.status_code == 201, asked.text
    agent_script.say("Fine.")
    reverted = await _approve(db_client, base, asked.json(), ada.headers)
    assert reverted["status"] == "pr_opened" and reverted["location"] == "cloud", reverted
    assert _git(origin, "show", f"{done['branch']}:src/refunds.py") == "def refund(a):\n    return a"
    after = (await db_client.post(f"{base}/coding/sessions/{run['session_id']}/turns", json={"message": "Again"},
                                  headers=ada.headers)).json()
    assert after["location"] == "local", after
    await db_client.post(f"{base}/coding/runs/{after['id']}/stop", headers=ada.headers)

    # Her runner claims only her turns: Cat's (on the platform) isn't one of them; revoked, it claims nothing.
    assert (await db_client.get(f"{ws}/coding/runners", headers=cat.headers)).json() == []
    assert (await db_client.delete(f"{ws}/coding/runners/{registered['id']}", headers=ada.headers)).status_code == 204
    with pytest.raises(Exception, match="Runner not found"):
        await runner.once()


async def test_one_runner_codes_two_sessions_turns_side_by_side_each_in_its_own_worktree(
    db_client: AsyncClient, coding, github, origin: Path, checkout: Path, tmp_path: Path
) -> None:
    """Two sessions' local turns run at once on one computer, each in its own worktree."""
    import asyncio
    import shlex
    import sys

    ada, _, ws, kun, _, _ = coding
    base = f"{ws}/projects/{kun['id']}"
    started = tmp_path / "started"
    started.mkdir()
    # Each turn notes it started, waits a while for the other to start beside it, then says how many it saw.
    script = (
        "import json, os, pathlib, sys, time\n"
        "sys.stdin.read()\n"
        f"started = pathlib.Path({str(started)!r})\n"
        "(started / os.path.basename(os.getcwd())).touch()\n"
        "deadline = time.time() + 20\n"
        "while time.time() < deadline and len(list(started.iterdir())) < 2:\n"
        "    time.sleep(0.05)\n"
        "seen = len(list(started.iterdir()))\n"
        "pathlib.Path('src').mkdir(exist_ok=True)\n"
        "pathlib.Path('src/turn.txt').write_text(os.path.basename(os.getcwd()) + '\\n')\n"
        "print(json.dumps({'type': 'done', 'final': f'Saw {seen} turns running.', 'stopReason': 'end_turn', "
        "'usage': {'inputTokens': 10, 'outputTokens': 5}}), flush=True)\n"
    )
    runner = _local_runner(db_client, coding, checkout, tmp_path, f"{shlex.quote(sys.executable)} -c {shlex.quote(script)}",
                           parallel=2)
    await runner.register()
    runs = []
    for title in ("Refunds", "Invoices"):
        task = (await db_client.post(f"{base}/issues", json={"type": "task", "title": title}, headers=ada.headers)).json()
        run = (await db_client.post(f"{base}/coding/issues/{task['key']}/runs", json={"location": "local"},
                                    headers=ada.headers)).json()
        await db_client.post(f"{base}/coding/runs/{run['id']}/decision", json={"decision": "approve"}, headers=ada.headers)
        runs.append(run)

    stop = asyncio.Event()
    serving = asyncio.create_task(runner.serve(poll_seconds=0.05, stop=stop))
    try:
        for _ in range(600):
            async with runner.api.lock:  # the test's requests share one database session with the runner's
                ready = [(await db_client.get(f"{base}/coding/runs/{run['id']}", headers=ada.headers)).json()
                         for run in runs]
            if all(r["status"] not in ("queued", "running") for r in ready):
                break
            await asyncio.sleep(0.1)
    finally:
        stop.set()
        await asyncio.wait_for(serving, 30)
    assert [r["status"] for r in ready] == ["changes_ready", "changes_ready"], ready
    assert [r["summary"] for r in ready] == ["Saw 2 turns running.", "Saw 2 turns running."]  # at the same time
    trees = [tmp_path / "worktrees" / ".sessions" / kun["id"] / run["session_id"] for run in runs]
    assert [r["worktree"] for r in ready] == [str(tree) for tree in trees] and trees[0] != trees[1]
    for tree in trees:  # each wrote only its own worktree
        assert (tree / "src/turn.txt").read_text() == f"{tree.name}\n"
    assert not (checkout / "src/turn.txt").exists() and github.pulls == []
    assert runner._coding_in == set()


async def test_a_local_turn_is_checked_stopped_fenced_and_recovered(
    db_client: AsyncClient, coding, github, origin: Path, checkout: Path, tmp_path: Path
) -> None:
    from dotrix_cli.runner import LeaseLost

    ada, _, ws, kun, _, sandbox = coding
    base = f"{ws}/projects/{kun['id']}"
    runner = _local_runner(db_client, coding, checkout, tmp_path, _tool({".github/workflows/ci.yml": "on: push\n"}),
                           beat_seconds=0.1)
    await runner.register()

    async def local_turn(title: str) -> dict:
        task = (await db_client.post(f"{base}/issues", json={"type": "task", "title": title}, headers=ada.headers)).json()
        run = (await db_client.post(f"{base}/coding/issues/{task['key']}/runs", json={"location": "local"},
                                    headers=ada.headers)).json()
        await db_client.post(f"{base}/coding/runs/{run['id']}/decision", json={"decision": "approve"}, headers=ada.headers)
        return run

    # The guard holds on the platform: CI configuration is never pushed, whoever coded it.
    run = await local_turn("Tidy CI")
    await runner.once()
    failed = (await db_client.get(f"{base}/coding/runs/{run['id']}", headers=ada.headers)).json()
    assert failed["status"] == "failed" and "CI configuration" in failed["error"]

    # Stop reaches the tool through the heartbeat; what it did is discarded, nothing pushed.
    runner.command = _tool({"src/slow.py": "x = 1\n"}, sleep=30)
    run = await local_turn("Slow")
    working = asyncio.create_task(runner.once())
    for _ in range(400):  # until its runner holds it (a loaded machine takes a while to fetch and add the worktree)
        await asyncio.sleep(0.05)
        async with runner.api.lock:
            seen = (await db_client.get(f"{base}/coding/runs/{run['id']}", headers=ada.headers)).json()["status"]
        if seen == "running":
            break
    async with runner.api.lock:
        await db_client.post(f"{base}/coding/runs/{run['id']}/stop", headers=ada.headers)
    await asyncio.wait_for(working, 60)  # the tool would sleep 30 s: Stop ends it well before
    stopped = (await db_client.get(f"{base}/coding/runs/{run['id']}", headers=ada.headers)).json()
    assert stopped["status"] == "stopped" and github.pulls == []

    # Fenced: once the turn is another attempt's, this runner stops writing (and keeps its worktree).
    run = await local_turn("Fenced")
    claimed = await runner.api.post(f"{runner.base}/{runner.runner_id}/claim")
    await _set_run(db_client, run["id"], lease_token=claimed["run"]["lease_token"] + 1)
    with pytest.raises(LeaseLost):
        await runner.work(claimed["run"])

    # Cut off (its computer went away mid-turn): the lease lapses, recovery runs it again on her computer.
    run = await local_turn("Cut off")
    await runner.api.post(f"{runner.base}/{runner.runner_id}/claim")
    await _set_run(db_client, run["id"], lease_expires_at=datetime.now(UTC) - timedelta(seconds=5))
    github.branch_heads = _heads(origin)
    assert await expire_coding_leases(db_client._transport.app.state.jobs.ctx.session_factory) == 1  # type: ignore[attr-defined]
    again = (await db_client.post(f"{base}/coding/runs/{run['id']}/recover", json={"action": "check"},
                                  headers=ada.headers)).json()
    assert again["status"] == "queued" and sandbox.opened == 0, again  # for her runner, not a worker
    runner.command = _tool({"src/fenced.py": "y = 2\n"})
    assert await runner.once() is True
    assert (await db_client.get(f"{base}/coding/runs/{run['id']}", headers=ada.headers)).json()["status"] == "changes_ready"


# -- the session's Changes, Files, and Terminal: a turn's diff, its tree, files before and after, output --


async def test_a_turns_files_diff_and_command_output_are_kept_for_the_panels(
    db_client: AsyncClient, coding, github, origin: Path, claude: ScriptedClaude, checkouts, agent_script
) -> None:
    ada, cat, ws, kun, _, _ = coding

    async def remote(ref) -> tuple[str, None]:
        return str(origin), None

    checkouts.remote = remote
    base = f"{ws}/projects/{kun['id']}"
    claude.edits = {"src/payments.py": "class PaymentProvider:\n    def refund(self, amount):\n        return amount\n",
                    "tests/test_refund.py": "def test_refund():\n    assert True\n"}
    scripted = claude.lines
    command = [  # it ran the tests: the command, then its output (failed, then passed)
        json.dumps({"type": "tool", "id": "toolu_1", "name": "shell", "input": {"command": "pytest -q"}}) + "\n",
        json.dumps({"type": "tool", "id": "toolu_2", "name": "read_file", "input": {"path": "/sandbox/repo/src/payments.py"}}) + "\n",
        json.dumps({"type": "tool_result", "id": "toolu_2", "status": "completed", "output": "class PaymentProvider: ..."}) + "\n",
        json.dumps({"type": "tool_result", "id": "toolu_1", "status": "failed", "output": "1 failed in 0.02s"}) + "\n",
    ]
    claude.lines = lambda: [*scripted()[:-1], *command, scripted()[-1]]  # type: ignore[method-assign]
    task = (await db_client.post(f"{base}/issues", json={"type": "task", "title": "Refunds"}, headers=ada.headers)).json()
    run = (await db_client.post(f"{base}/coding/issues/{task['key']}/runs", json={}, headers=ada.headers)).json()
    await db_client.post(f"{base}/coding/runs/{run['id']}/decision", json={"decision": "approve"}, headers=ada.headers)
    ready = (await db_client.get(f"{base}/coding/runs/{run['id']}", headers=ada.headers)).json()
    assert ready["status"] == "changes_ready"

    # Terminal: the command and its output, paired; a file it read isn't output.
    events = (await db_client.get(f"{base}/coding/runs/{run['id']}/events", params={"limit": 500},
                                  headers=ada.headers)).json()["events"]
    ran = next(e for e in events if e["text"] == "Ran pytest -q")
    [out] = [e for e in events if e["kind"].startswith("output")]
    assert ran["ref"] == out["ref"] == "toolu_1" and out["kind"] == "output-error" and out["text"] == "1 failed in 0.02s"

    # Changes: the diff, before anything is pushed. Files: the tree the turn leaves, and a file before and after.
    diff = (await db_client.get(f"{base}/coding/runs/{run['id']}/diff", headers=ada.headers)).json()
    assert "+    def refund(self, amount):" in diff["diff"] and diff["base_sha"] == ready["base_sha"]
    tree = (await db_client.get(f"{base}/coding/runs/{run['id']}/tree", headers=ada.headers)).json()
    assert {(e["path"], e["status"]) for e in tree["entries"]} == {
        ("src/payments.py", "modified"), ("tests/test_refund.py", "added")} and not tree["truncated"]
    file = (await db_client.get(f"{base}/coding/runs/{run['id']}/file", params={"path": "src/payments.py"},
                                headers=ada.headers)).json()
    assert file["before"] == "class PaymentProvider:\n    pass\n" and "def refund" in file["after"]
    assert file["status"] == "modified" and not file["binary"]
    assert (await db_client.get(f"{base}/coding/runs/{run['id']}/file", params={"path": "../etc/passwd"},
                                headers=ada.headers)).status_code == 422
    assert (await db_client.get(f"{base}/coding/runs/{run['id']}/tree", headers=cat.headers)).status_code == 404

    # Pushed, the diff is still the turn's (the patch waiting to be pushed is gone).
    agent_script.say("Fine.")
    done = await _approve(db_client, base, ready, ada.headers)
    assert done["status"] == "pr_opened"
    kept = (await db_client.get(f"{base}/coding/runs/{run['id']}/diff", headers=ada.headers)).json()
    assert kept["diff"] == diff["diff"]
    after = (await db_client.get(f"{base}/coding/runs/{run['id']}/file", params={"path": "tests/test_refund.py"},
                                 headers=ada.headers)).json()
    assert after["status"] == "added" and after["before"] is None and after["after"].startswith("def test_refund")


@pytest.mark.parametrize(("entry", "coding"), [
    ("direct", "team"), ("handoff", "team"), ("assignment", "personal"), ("local", "team"),
], indirect=["coding"])
async def test_empty_default_branch_blocks_new_sessions_from_every_entry(
    db_client: AsyncClient, coding, github, agent_script, entry, checkout: Path, tmp_path: Path
) -> None:
    ada, _, ws, kun, _, sandbox = coding
    base = f"{ws}/projects/{kun['id']}"
    github.branch_heads = lambda repo, branch: None
    issue = (await db_client.post(f"{base}/issues", headers=ada.headers,
                                 json={"type": "task", "title": "First implementation"})).json()
    if entry == "handoff":
        model = agent_script.say(tool_call("start_coding", issue_key=issue["key"]), "Initialise the repository first.")
        response = await db_client.post(f"{base}/agent/runs", headers=ada.headers,
                                       json={"message": "Implement the first task", "work_mode": "build"})
        assert response.status_code == 202 and response.json()["status"] == "completed", response.text
        assert "initial commit" in next(m.content for m in model.received[1] if m.type == "tool")
    elif entry == "assignment":
        response = await db_client.patch(f"{base}/issues/{issue['key']}", headers=ada.headers,
                                        json={"assignee_agent": "coding-agent"})
        assert response.status_code == 200, response.text  # the task is still saved
    else:
        if entry == "local":
            await _local_runner(db_client, coding, checkout, tmp_path, "true").register()
        response = await db_client.post(f"{base}/coding/issues/{issue['key']}/runs", headers=ada.headers,
                                       json={"location": "local" if entry == "local" else "cloud"})
        assert response.status_code == 409 and "initial commit" in response.json()["detail"], response.text
    assert (await db_client.get(f"{base}/coding/runs", headers=ada.headers)).json() == []
    assert sandbox.opened == 0 and github.pulls == []


async def test_admission_uses_a_changed_default_branch_and_rechecks_after_preview(
    db_client: AsyncClient, coding, github, origin: Path
) -> None:
    ada, _, ws, kun, _, sandbox = coding
    base = f"{ws}/projects/{kun['id']}"
    assert (await db_client.get(f"{base}/repository/readiness", headers=ada.headers)).json()["ready"]
    github.branch_heads = lambda repo, branch: None
    issue = (await db_client.post(f"{base}/issues", headers=ada.headers,
                                 json={"type": "task", "title": "Use current default"})).json()
    refused = await db_client.post(f"{base}/coding/issues/{issue['key']}/runs", headers=ada.headers, json={})
    assert refused.status_code == 409 and sandbox.opened == 0
    _git(origin, "branch", "trunk")
    github.branch_heads = _heads(origin)
    github.installations[111]["repos"][0]["default_branch"] = "trunk"
    started = await db_client.post(f"{base}/coding/issues/{issue['key']}/runs", headers=ada.headers, json={})
    assert started.status_code == 201, started.text
    assert started.json()["base_branch"] == "trunk" and started.json()["status"] == "awaiting_approval"


async def test_a_base_deleted_after_admission_fails_before_the_model_runs(
    db_client: AsyncClient, coding, github, origin: Path, claude: ScriptedClaude
) -> None:
    ada, _, ws, kun, _, sandbox = coding
    base = f"{ws}/projects/{kun['id']}"
    issue = (await db_client.post(f"{base}/issues", headers=ada.headers,
                                 json={"type": "task", "title": "Missing base"})).json()
    started = (await db_client.post(f"{base}/coding/issues/{issue['key']}/runs", headers=ada.headers, json={})).json()
    _git(origin, "branch", "-m", "gone")
    failed = await _approve(db_client, base, started, ada.headers)
    assert failed["status"] == "failed" and "initial commit" in failed["error"], failed
    assert sandbox.opened == 0 and claude.briefs == [] and github.pulls == []


@pytest.fixture
async def first_pr_coding(db_client, github, nova_pilot_world, outbox, storage, checkouts, agent_script, account):  # noqa: F811
    """Real committed sessions: fx authorisation and journal callbacks run concurrently."""
    from types import SimpleNamespace

    from apps.backend.tests.integration.test_fx_changes import fx_chat
    from dotrix_backend.core.security import create_access_token
    from dotrix_backend.modules.workspace.workspaces.models import (
        Membership,
        Workspace,
        WorkspaceKind,
    )

    old_app = db_client._transport.app
    settings = old_app.state.settings
    github_client = old_app.dependency_overrides[get_github_app]()
    settings.coding_sandbox = "local"
    settings.coding_agent = "fx"
    settings.encryption_key = SecretStr(Fernet.generate_key().decode())
    settings.github_app_id, settings.github_app_slug = "4242", "dotrix-test"
    settings.github_app_private_key = SecretStr(github_client.private_key)
    existing, sessions, _ = nova_pilot_world
    async with sessions() as session:
        colleague = await session.scalar(select(Membership.user_id).where(
            Membership.workspace_id == existing.workspace_id, Membership.user_id != existing.requested_by_id))
        if account == "personal":
            workspace = await session.get(Workspace, existing.workspace_id)
            workspace.kind = WorkspaceKind.PERSONAL
            member = await session.scalar(select(Membership).where(
                Membership.workspace_id == existing.workspace_id, Membership.user_id == colleague))
            await session.delete(member)
            await session.commit()
    async with fx_chat(nova_pilot_world, db_client, outbox, storage, checkouts) as fx:
        client = fx.client
        app = client._transport.app
        app.dependency_overrides.update(old_app.dependency_overrides)
        # Request sessions must use the real sessionmaker, not the rollback fixture's connection.
        from dotrix_backend.api.deps import get_session
        app.dependency_overrides.pop(get_session, None)
        app.state.secrets = app.state.runner.secrets = Secrets.from_settings(settings)
        app.state.runner.github = github_client
        # Replace the world's synthetic key with this app's personal credential through the normal API.
        assert (await client.delete("/v1/me/model-keys/openai", headers=fx.headers)).status_code == 200
        await _save_key(client, fx.headers, "anthropic", "test-personal-first-pr-key-123456")
        sandbox = ScriptedSandbox(ScriptedClaude())
        app.state.jobs.ctx = dataclasses.replace(app.state.jobs.ctx, coding=CodingWorker(
            sessions, settings, sandbox, github_client, reviewer=app.state.runner,
            secrets=app.state.secrets, pool=WarmPool(3600, 0),
        ))
        ws = f"/v1/workspaces/{existing.workspace_id}"
        if account == "organisation":
            installed = await client.post(f"{ws}/github/installations", headers=fx.headers,
                                          json={"installation_id": 111, "code": "code-1"})
            assert installed.status_code == 200, installed.text
        token = create_access_token(colleague, secret=settings.jwt_secret.get_secret_value(),
                                    issuer=settings.jwt_issuer, ttl=timedelta(minutes=10))
        ada = SimpleNamespace(id=str(existing.requested_by_id), headers=fx.headers)
        cat = SimpleNamespace(id=str(colleague), headers={"Authorization": f"Bearer {token}"})
        yield client, (ada, cat, ws, None, None, sandbox)


@pytest.mark.parametrize("account", ["personal", "organisation"])
async def test_new_repository_reaches_a_reviewed_pr_in_its_original_conversation(
    db_client: AsyncClient, db_session, first_pr_coding, github, agent_script,
    tmp_path: Path, monkeypatch, account,
) -> None:
    from apps.backend.tests.integration.test_fx_changes import _has_fx, scripted_model
    from dotrix_backend.modules.intelligence.agents import fx_pilot
    from dotrix_backend.modules.intelligence.agents.coding_outcomes import sync_coding_outcomes
    from dotrix_backend.modules.intelligence.agents.models import AgentRun, AgentRuntimeBinding

    if not _has_fx():
        pytest.skip("Install the fx host to check the fx first-PR journey")
    db_client, coding = first_pr_coding
    ada, cat, ws, _, _, sandbox = coding
    claude = sandbox.agent
    app = db_client._transport.app  # type: ignore[attr-defined]
    if account == "personal":
        personal = next(w for w in (await db_client.get("/v1/workspaces", headers=ada.headers)).json() if w["kind"] == "personal")
        ws = f"/v1/workspaces/{personal['id']}"
        installation = (await db_client.post(f"{ws}/github/installations", headers=ada.headers,
                                            json={"installation_id": 333, "code": "code-2"})).json()
        # Personal repository creation happens on GitHub, outside Dotrix. Grant the App access afterwards.
        github.installations[333]["repos"].append({"id": 9600, "full_name": "ada-gh/first", "private": True,
            "default_branch": "main", "html_url": "https://github.com/ada-gh/first"})
        repo = (await db_client.get(f"{ws}/github/repos", headers=ada.headers)).json()[0]
        assert repo["installation_ref"] == installation["id"]
    else:
        installation = (await db_client.get(f"{ws}/github", headers=ada.headers)).json()["installations"][0]
        response = await db_client.post(f"{ws}/github/repos", headers=ada.headers,
                                       json={"installation_ref": installation["id"], "name": "first", "private": True})
        assert response.status_code == 201, response.text
        repo = response.json()
    project = (await db_client.post(f"{ws}/projects", headers=ada.headers,
        json={"key": "FIRST", "name": "First application", "source": "new_repo", "description": "Return a greeting."})).json()
    base = f"{ws}/projects/{project['id']}"
    connected = await db_client.put(f"{base}/repository", headers=ada.headers,
                                   json={"installation_ref": repo["installation_ref"], "github_repo_id": repo["github_repo_id"]})
    assert connected.status_code == 200, connected.text
    remote = tmp_path / "new-origin"
    remote.mkdir()
    _git(remote, "init", "-q", "-b", "main")
    (remote / "README.md").write_text("# First application\n")
    _git(remote, "add", "README.md")
    _git(remote, "-c", "user.email=a@b.c", "-c", "user.name=A", "commit", "-qm", "Initial README")
    _git(remote, "config", "receive.denyCurrentBranch", "refuse")
    initial_sha = _git(remote, "rev-parse", "main")
    github.branch_heads = _heads(remote)

    async def repo_url(ref):
        assert ref.full_name == repo["full_name"] and ref.default_branch == "main"
        return str(remote)

    app.state.jobs.ctx.coding.repo_url = repo_url
    ready = (await db_client.get(f"{base}/repository/readiness", headers=ada.headers)).json()
    assert ready["ready"] and ready["commit_sha"] == initial_sha
    assert (await db_client.put(f"{base}/knowledge/files/requirements/first.md", headers=ada.headers,
        json={"content": "# Requirement\nThe greeting is Hello. Do not add authentication yet."})).status_code == 200
    issue = (await db_client.post(f"{base}/issues", headers=ada.headers,
        json={"type": "task", "title": "Return a greeting", "description": "Implement requirements/first.md. Acceptance: greeting() returns Hello."})).json()
    plan_args = {"title": "First greeting", "summary": "Deliver the smallest greeting implementation.",
                 "acceptance_criteria": ["greeting() returns Hello"], "tasks": [{"title": "Return a greeting"}]}

    async def ask(tool, args, mode, message, thread=None):
        with scripted_model(tool, args) as endpoint:
            monkeypatch.setitem(fx_pilot._FX_ENDPOINTS, "anthropic", endpoint)
            response = await db_client.post(f"{base}/agent/runs", headers=ada.headers,
                json={"message": message, "work_mode": mode, "chat_runtime": "fx", "thread_id": thread})
        assert response.status_code == 202 and response.json()["status"] == "completed", response.text
        return response.json()

    planned = await ask("save_plan", plan_args, "plan", "Plan the first implementation")
    thread = planned["thread_id"]
    plans = (await db_client.get(f"{base}/agent/threads/{thread}/plans", headers=ada.headers)).json()
    assert len(plans) == 1 and sandbox.opened == 0
    built = await ask("start_coding", {"issue_key": issue["key"], "note": "Implement the approved first milestone."},
                      "build", "Implement this task; retain Manual approvals", thread)
    [run] = (await db_client.get(f"{base}/coding/runs", headers=ada.headers)).json()
    assert run["status"] == "awaiting_approval"
    stored_run = await db_session.get(CodingRun, uuid.UUID(run["id"]))
    assert stored_run and stored_run.origin_run_id == uuid.UUID(built["id"])
    assert run["thread_id"] == thread and run["plan_id"] == plans[0]["id"]
    assert "The greeting is Hello" in run["brief"] and "Acceptance: greeting() returns Hello" in run["brief"]
    assert sandbox.opened == 0 and github.pulls == []
    claude.edits = {"app.py": "def greeting():\n    return 'Hello'\n", "tests/test_app.py": "import unittest\nfrom app import greeting\n\nclass GreetingTest(unittest.TestCase):\n    def test_greeting(self):\n        self.assertEqual(greeting(), 'Hello')\n"}
    claude.checks = [["python", "-B", "-m", "unittest", "discover", "-s", "tests", "-v"]]
    claude.result = "Added greeting and its test. One check passed; broader checks are unverified."
    # Juno and Nova are separate scheduled runs; model responses are deterministic evidence, not paid calls.
    agent_script.say(tool_call("submit_specialist_result", summary="Greeting matches the criterion; check execution is unverified.",
                               evidence=["app.py:1", "tests/test_app.py:1"]), "Review complete; checks are unverified.",
                     "Kai opened the first PR. Juno reviewed it; checks are unverified. You decide whether to merge.")
    first = await db_client.post(f"{base}/coding/runs/{run['id']}/decision", headers=ada.headers, json={"decision": "approve"})
    assert first.status_code == 200, first.text
    waiting = (await db_client.get(f"{base}/coding/runs/{run['id']}", headers=ada.headers)).json()
    assert waiting["status"] == "changes_ready" and github.pulls == [], waiting
    assert any("unittest discover" in event["text"] for event in waiting["events"] if event["kind"] == "tool")
    assert any("Ran 1 test" in event["text"] and "OK" in event["text"] for event in waiting["events"] if event["kind"] == "output")
    def connect(project, model, *, keys, agent, child):
        if child:
            return agent_script.factory(project, model, keys=keys, agent=agent, child=child)
        return fx_pilot._connection(model, keys)

    monkeypatch.setattr(app.state.runner, "model_factory", connect)
    outcome_requests = []
    with scripted_model("coding_evidence", {}, requests=outcome_requests) as endpoint:
        monkeypatch.setitem(fx_pilot._FX_ENDPOINTS, "anthropic", endpoint)
        done = await _approve(db_client, base, waiting, ada.headers)
        await sync_coding_outcomes(app.state.runner)  # repeat callback must not duplicate the outcome
    assert done["status"] == "pr_opened" and done["pr_url"] and done["review_run_id"], done
    assert _git(remote, "rev-parse", "main") == initial_sha  # opening a PR never merges it
    assert _git(remote, "show", f"{done['branch']}:app.py").startswith("def greeting()")
    assert _git(remote, "ls-tree", "-r", "--name-only", done["branch"]).splitlines() == ["README.md", "app.py", "tests/test_app.py"]
    assert len(github.pulls) == 1 and github.pulls[0]["base"] == "main"
    outcomes = list(await db_session.scalars(select(AgentRun).where(AgentRun.project_id == uuid.UUID(project["id"]),
                                                                   AgentRun.source == "coding_outcome")))
    assert len(outcomes) == 1 and outcomes[0].thread_id == uuid.UUID(thread)
    assert outcomes[0].status.value == "completed" and outcomes[0].chat_runtime.value == "fx", outcomes[0].error
    binding = await db_session.scalar(select(AgentRuntimeBinding).where(AgentRuntimeBinding.run_id == outcomes[0].id))
    assert binding and binding.runtime == "fx"
    offered = {tool["function"]["name"] for request in outcome_requests for tool in request.get("tools", [])}
    assert "coding_evidence" in offered
    assert not offered & {"delegate_tasks", "write_file", "edit_file", "create_issue", "update_issue", "start_coding"}
    assert "check execution is unverified" in json.dumps(outcome_requests)
    review = await db_session.get(AgentRun, uuid.UUID(done["review_run_id"]))
    assert review and review.agent == "reviewer" and review.status.value == "completed"
    assert review.parent_run_id == outcomes[0].id and review.thread_id != outcomes[0].thread_id
    assert "unverified" in review.reply.lower()
    assert (await db_client.get(f"{base}/issues/{issue['key']}", headers=ada.headers)).json()["status"] == "review"
    assert (await db_client.get(f"{base}/agent/runs/{outcomes[0].id}", headers=ada.headers)).status_code == 200
    assert (await db_client.get(f"{base}/agent/runs/{outcomes[0].id}", headers=cat.headers)).status_code == 404


async def test_a_waiting_run_keeps_its_validated_base_when_a_later_session_refreshes_the_default(
    db_client: AsyncClient, coding, github, origin: Path, claude: ScriptedClaude, agent_script
) -> None:
    ada, _, ws, kun, _, _ = coding
    base = f"{ws}/projects/{kun['id']}"
    first = (await db_client.post(f"{base}/issues", headers=ada.headers,
                                 json={"type": "task", "title": "First base"})).json()
    waiting = (await db_client.post(f"{base}/coding/issues/{first['key']}/runs", headers=ada.headers, json={})).json()
    _git(origin, "branch", "trunk")
    github.installations[111]["repos"][0]["default_branch"] = "trunk"
    second = (await db_client.post(f"{base}/issues", headers=ada.headers,
                                  json={"type": "task", "title": "Later default"})).json()
    later = await db_client.post(f"{base}/coding/issues/{second['key']}/runs", headers=ada.headers, json={})
    assert later.status_code == 201 and later.json()["base_branch"] == "trunk", later.text
    claude.edits = {"src/greeting.py": "def greeting():\n    return 'Hello'\n"}
    agent_script.say("Checked the small change; test execution remains unverified.")
    done = await _approve(db_client, base, waiting, ada.headers)
    assert done["status"] == "pr_opened" and done["base_branch"] == "main", done
    assert github.pulls[0]["base"] == "main"

    follow_up = await db_client.post(f"{base}/coding/sessions/{done['session_id']}/turns",
                                     headers=ada.headers, json={"message": "Continue on the existing PR"})
    assert follow_up.status_code == 201, follow_up.text
    assert follow_up.json()["base_branch"] == "main"


async def test_a_waiting_cloud_turn_cannot_execute_in_a_replacement_repository(
    db_client: AsyncClient, coding, github, db_session, claude: ScriptedClaude,
) -> None:
    ada, _, _, project, _, sandbox = coding
    base, waiting = await _asked(db_client, coding)
    await db_session.execute(update(ConnectedRepo).where(ConnectedRepo.project_id == uuid.UUID(project["id"]))
                             .values(full_name="kunemi/replacement"))
    await db_session.commit()

    run = await _approve(db_client, base, waiting, ada.headers)
    assert run["status"] == "failed", run
    assert "connected repository changed" in run["error"]
    assert not claude.briefs and not github.pulls and sandbox.opened == 0


async def test_nova_assignment_notifies_once_and_inbox_approval_queues_kai(
    db_client: AsyncClient, coding, agent_script, monkeypatch,
) -> None:
    from dotrix_backend.modules.execution.coding.service import CodingService

    async def hold_dispatch(*args):
        pass  # Test admission and approval, without running the external coding sandbox.

    monkeypatch.setattr(CodingService, "_send", hold_dispatch)
    ada, _, ws, kun, _, _ = coding
    base = f"{ws}/projects/{kun['id']}"
    await db_client.patch(ws, json={"approval_mode_cap": "accept_edits"}, headers=ada.headers)
    issue = (await db_client.post(f"{base}/issues", headers=ada.headers,
                                 json={"type": "task", "title": "Notification handoff"})).json()
    note = "Edit README.md only; do not modify calc.py."
    agent_script.say(tool_call("update_issue", key=issue["key"], assignee="coding-agent"),
                     tool_call("start_coding", call_id="handoff-note", issue_key=issue["key"], note=note),
                     tool_call("start_coding", call_id="handoff-note-retry", issue_key=issue["key"], note=note), "Approve Kai in Inbox.")
    response = await db_client.post(f"{base}/agent/runs", headers=ada.headers, json={
        "message": "Implement this issue", "work_mode": "build", "approval_mode": "accept_edits",
    })
    assert response.status_code == 202, response.text
    source = response.json()
    [run] = (await db_client.get(f"{base}/coding/runs?issue={issue['key']}", headers=ada.headers)).json()
    assert run["status"] == "awaiting_approval" and run["approval_mode"] == "manual"
    assert run["thread_id"] == source["thread_id"]
    assert run["note"] == note and run["brief"].count(note) == 1
    notes = (await db_client.get(f"{ws}/notifications", params={"kind": "approval"}, headers=ada.headers)).json()
    assert sum(n.get("coding_run_id") == run["id"] for n in notes) == 1
    approved = await db_client.post(f"{base}/coding/runs/{run['id']}/decision", headers=ada.headers,
                                    json={"decision": "approve"})
    assert approved.status_code == 200, approved.text
    assert approved.json()["status"] == "queued"

    stored = (await db_client.get(f"{base}/coding/runs/{run['id']}", headers=ada.headers)).json()
    assert stored["note"] == note and stored["brief"].count(note) == 1
    model = agent_script.say(tool_call("start_coding", call_id="handoff-rejected", issue_key=issue["key"], note="Also change calc.py."),
                             "The new instructions were not delivered.")
    refused = await db_client.post(f"{base}/agent/runs", headers=ada.headers, json={
        "message": "Change the handoff", "thread_id": source["thread_id"], "work_mode": "build",
    })
    assert refused.status_code == 202, refused.text
    results = [m.content for call in model.received for m in call if m.type == "tool" and m.name == "start_coding"]
    assert results and "not delivered" in results[-1]
    unchanged = (await db_client.get(f"{base}/coding/runs/{run['id']}", headers=ada.headers)).json()
    assert unchanged["note"] == note and unchanged["brief"] == stored["brief"]


async def test_a_session_streams_its_turns_as_they_change(db_client: AsyncClient, coding) -> None:
    """Codes follows a session over server-sent events: its turns first, again each time one moves,
    and the end once nothing waits or works. As private as the session."""
    ada, cat, _, _, _, _ = coding
    base, run = await _asked(db_client, coding)
    stream = f"{base}/coding/sessions/{run['session_id']}/stream"

    async def work() -> None:
        await asyncio.sleep(0.8)
        await _set_run(db_client, run["id"], status=CodingRunStatus.RUNNING)
        await asyncio.sleep(1.2)
        await _set_run(db_client, run["id"], status=CodingRunStatus.NO_CHANGES, summary="Nothing to change")

    working = asyncio.create_task(work())
    response = await db_client.get(stream, headers=ada.headers)
    await working
    assert response.status_code == 200 and response.headers["content-type"].startswith("text/event-stream")
    events = [(block.split("\n")[0].removeprefix("event: "), json.loads(block.split("\n")[1].removeprefix("data: ")))
              for block in response.text.split("\n\n") if block.startswith("event: ")]
    assert [name for name, _ in events] == ["turns", "turns", "turns", "end"]
    assert [data[0]["status"] for name, data in events if name == "turns"] == ["awaiting_approval", "running", "no_changes"]
    assert events[2][1][0]["summary"] == "Nothing to change" and events[2][1][0]["id"] == run["id"]

    # Finished: the turns once, then the end.
    again = await db_client.get(stream, headers=ada.headers)
    assert [b.split("\n")[0] for b in again.text.split("\n\n") if b] == ["event: turns", "event: end"]
    # Someone else's session, and one that doesn't exist.
    assert (await db_client.get(stream, headers=cat.headers)).status_code == 404
    assert (await db_client.get(f"{base}/coding/sessions/{uuid.uuid4()}/stream", headers=ada.headers)).status_code == 404


async def test_a_session_streams_the_message_kai_is_writing(db_client: AsyncClient, coding) -> None:
    """While a turn works, the stream sends the message Kai is writing as it grows (`live`), and an
    empty one once it's recorded; nothing for a turn that isn't working."""
    from dotrix_backend.modules.execution.coding.live import live_replies

    ada, _, _, _, _, _ = coding
    base, run = await _asked(db_client, coding)
    run_id = uuid.UUID(run["id"])
    store = live_replies(None)  # the test app codes in its own process: the stream reads this store
    await store.set(run_id, "Not working yet")  # a turn waiting on approval shows nothing live

    async def work() -> None:
        await asyncio.sleep(0.8)
        await _set_run(db_client, run["id"], status=CodingRunStatus.RUNNING)
        await store.set(run_id, "Looking")
        await asyncio.sleep(0.4)
        await store.set(run_id, "Looking at the tests")
        await asyncio.sleep(0.4)
        await store.clear(run_id)
        await asyncio.sleep(0.4)
        await _set_run(db_client, run["id"], status=CodingRunStatus.NO_CHANGES, summary="Looking at the tests")

    working = asyncio.create_task(work())
    response = await db_client.get(f"{base}/coding/sessions/{run['session_id']}/stream", headers=ada.headers)
    await working
    events = [(block.split("\n")[0].removeprefix("event: "), json.loads(block.split("\n")[1].removeprefix("data: ")))
              for block in response.text.split("\n\n") if block.startswith("event: ")]
    live = [data for name, data in events if name == "live"]
    assert {d["run_id"] for d in live} == {run["id"]}
    assert [d["text"] for d in live] == ["Looking", "Looking at the tests", ""]
    assert events[-1][0] == "end"


async def test_codes_plan_saves_private_result_without_publication(db_client, coding, github, claude, db_session):
    from dotrix_backend.modules.execution.coding.models import CodingRun

    ada, cat, ws, kun, _, _ = coding
    base = f"{ws}/projects/{kun['id']}"
    issue = (await db_client.post(f"{base}/issues", headers=ada.headers,
                                 json={"type": "task", "title": "Plan refunds"})).json()
    plan = {"title": "Refunds", "summary": "Add refunds", "acceptance_criteria": ["Refunds work"],
            "tasks": [{"title": "Add refund", "detail": "src/payments.py", "depends_on": []}],
            "open_questions": [], "execution": None}
    claude.result = json.dumps(plan)
    requested = await db_client.post(f"{base}/coding/issues/{issue['key']}/runs", headers=ada.headers,
                                    json={"work_mode": "plan"})
    assert requested.status_code == 201, requested.text
    run = await _approve(db_client, base, requested.json(), ada.headers)
    assert run["status"] == "no_changes", run
    assert run["work_mode"] == "plan" and run["plan_result"] == plan
    assert not github.pulls and not run["files_changed"]
    assert (await db_client.get(f"{base}/coding/runs/{run['id']}", headers=cat.headers)).status_code == 404
    stored = await db_session.get(CodingRun, uuid.UUID(run["id"]))
    assert stored.skill_snapshot and all("sha256" in item for item in stored.skill_snapshot.values())
    skill = stored.skill_snapshot["write-an-executable-plan"]
    assert skill["content"] not in run["brief"]
    assert f"/{skill['sha256']}.md" in claude.briefs[-1]
    assert "Read skills on demand" in claude.briefs[-1]

    bad = await db_client.post(f"{base}/coding/sessions/{run['session_id']}/turns", headers=ada.headers,
                              json={"message": "Build", "source_plan_id": str(uuid.uuid4())})
    assert bad.status_code == 422


async def test_parallel_tasks_integrate_into_one_approved_patch(db_client, coding, github, origin, db_session, monkeypatch):
    from dotrix_backend.modules.execution.coding.models import CodingRun

    ada, _, ws, kun, _, _ = coding
    base = f"{ws}/projects/{kun['id']}"
    issue = (await db_client.post(f"{base}/issues", headers=ada.headers,
                                 json={"type": "task", "title": "Two independent additions"})).json()
    requested = (await db_client.post(f"{base}/coding/issues/{issue['key']}/runs", headers=ada.headers, json={})).json()
    app = db_client._transport.app
    worker = app.state.jobs.ctx.coding
    worker.settings.coding_parallel = True
    # The transactional HTTP fixture shares one DB connection; exercise one-slot admission here.
    from dotrix_backend.modules.execution.coding.slots import RunSlots
    worker.slots = RunSlots(1)
    tasks = [{"key": key, "task_number": i, "owned_paths": [f"src/{key}.py"], "instructions": "Add the module",
              "checks": [{"command": "true", "expected": "passes"}], "stop_conditions": ["Unexpected API"]}
             for i, key in enumerate(["one", "two"], 1)]
    run = await db_session.get(CodingRun, uuid.UUID(requested["id"]))
    run.execution_plan = {"execution": {"repository": "kunemi/api", "base_sha": _git(origin, "rev-parse", "HEAD"),
                                       "tasks": tasks}, "tasks": [{"depends_on": []}, {"depends_on": []}]}
    await db_session.commit()

    async def code(run_id, box, tool, model, session_id, brief, extra, cost, **kw):
        key = kw["task_key"]
        result = await box.exec(["sh", "-c", f"echo '# {key}' > src/{key}.py"], timeout=10)
        assert result.code == 0
        return f"Added {key}", None

    monkeypatch.setattr(worker, "_code", code)
    async def not_stopped(*args):
        return False
    monkeypatch.setattr(worker, "stop_requested", not_stopped)
    monkeypatch.setattr(worker, "reconciliation_required", not_stopped)
    # No reviewer model is needed for this orchestration test.
    worker.reviewer = None
    response = await db_client.post(f"{base}/coding/runs/{requested['id']}/decision", headers=ada.headers,
                                   json={"decision": "approve"})
    assert response.status_code == 200, response.text
    ready = (await db_client.get(f"{base}/coding/runs/{requested['id']}", headers=ada.headers)).json()
    assert ready["status"] == "changes_ready", ready
    assert {item["path"] for item in ready["files_changed"]} == {"src/one.py", "src/two.py"}
    assert {item["status"] for item in ready["tasks"]} == {"completed"}
    assert not github.pulls
    finished = await _approve(db_client, base, ready, ada.headers)
    assert finished["status"] == "pr_opened", finished
    assert len(github.pulls) == 1


@pytest.fixture
async def race_world(engine, monkeypatch):
    """Committed rows (one issue) so two services on two real connections can really race."""
    from types import SimpleNamespace

    from sqlalchemy import delete
    from sqlalchemy.ext.asyncio import async_sessionmaker
    from uuid_utils.compat import uuid7

    from apps.backend.tests.conftest import make_settings
    from dotrix_backend.modules.execution.coding.models import CodingAgent
    from dotrix_backend.modules.execution.coding.service import CodingService
    from dotrix_backend.modules.identity.auth.models import User
    from dotrix_backend.modules.planning.issues.models import (
        Issue,
        IssueStatus,
        IssueType,
        Priority,
    )
    from dotrix_backend.modules.workspace.projects.models import Project, ProjectSource
    from dotrix_backend.modules.workspace.workspaces.models import (
        Membership,
        Role,
        Workspace,
        WorkspaceKind,
    )

    sessions = async_sessionmaker(engine, expire_on_commit=False)
    user_id, workspace_id, project_id = uuid7(), uuid7(), uuid7()

    async def available(self, project, user_id):  # not under test: keys, tools and sandboxes
        return SimpleNamespace(available=True, reason=None, agent=CodingAgent.CLAUDE_CODE)

    async def repo(self, project, *, for_update=False):  # both workers see the same admitted repository
        return SimpleNamespace(full_name="kunemi/api")

    monkeypatch.setattr(CodingService, "availability", available)
    monkeypatch.setattr(CodingService, "_repo", repo)
    async with sessions() as session:
        session.add(User(id=user_id, email=f"{user_id}@example.com", display_name="Ada"))
        await session.flush()
        session.add(Workspace(id=workspace_id, name="Race", slug=f"race-{workspace_id}",
                              kind=WorkspaceKind.TEAM, created_by_id=user_id))
        await session.flush()
        session.add_all([
            Membership(workspace_id=workspace_id, user_id=user_id, role=Role.OWNER),
            Project(id=project_id, workspace_id=workspace_id, key="RACE", name="Race",
                    source=ProjectSource.DOCS_ONLY, created_by_id=user_id),
        ])
        await session.flush()
        issue = Issue(workspace_id=workspace_id, project_id=project_id, number=1, key="RACE-1",
                      type=IssueType.TASK, title="Race", status=IssueStatus.TODO, priority=Priority.MEDIUM,
                      rank=1.0, created_at=datetime.now(UTC), updated_at=datetime.now(UTC))
        session.add(issue)
        await session.commit()
    settings = make_settings()

    def service(session):
        return CodingService(session, settings, SimpleNamespace())

    try:
        yield sessions, service, workspace_id, project_id, user_id, issue
    finally:
        async with sessions() as session:
            await session.execute(delete(Workspace).where(Workspace.id == workspace_id))
            await session.execute(delete(User).where(User.id == user_id))
            await session.commit()


def _race_run(workspace_id, project_id, issue, user_id, status, *, session_id=None, turn=1):
    from dotrix_backend.modules.execution.coding.models import CodingAgent, CodingLocation

    run_id = uuid.uuid4()
    return CodingRun(
        id=run_id, session_id=session_id or run_id, turn=turn, workspace_id=workspace_id, project_id=project_id,
        issue_id=issue.id, issue_key=issue.key, agent=CodingAgent.CLAUDE_CODE, status=status, brief="Do it",
        repo_full_name="kunemi/api", base_branch="main", location=CodingLocation.CLOUD,
        requested_by_id=user_id, created_at=datetime.now(UTC),
    )


async def test_two_starts_on_one_issue_are_serialised(race_world) -> None:
    from dotrix_backend.modules.execution.coding.models import CodingLocation
    from dotrix_backend.modules.execution.coding.service import CodingBusy
    from dotrix_backend.modules.workspace.projects.models import Project
    from dotrix_backend.modules.workspace.workspaces.repository import MembershipRepository

    sessions, service, workspace_id, project_id, user_id, issue = race_world
    async with sessions() as a, sessions() as b:
        project_a, project_b = await a.get(Project, project_id), await b.get(Project, project_id)
        member_a = await MembershipRepository(a).get(workspace_id, user_id)
        member_b = await MembershipRepository(b).get(workspace_id, user_id)
        await service(a)._codable(project_a, member_a, "RACE-1", location=CodingLocation.CLOUD)
        a.add(_race_run(workspace_id, project_id, issue, user_id, CodingRunStatus.AWAITING_APPROVAL))
        await a.flush()  # A's turn exists, but isn't committed yet
        other = asyncio.create_task(service(b)._codable(project_b, member_b, "RACE-1", location=CodingLocation.CLOUD))
        await asyncio.sleep(0.3)
        assert not other.done(), "B went ahead while A was still starting its turn"
        await a.commit()
        with pytest.raises(CodingBusy):
            await asyncio.wait_for(other, 10)


async def test_two_follow_ups_on_one_session_are_serialised(race_world) -> None:
    from dotrix_backend.modules.execution.coding.models import CodingLocation
    from dotrix_backend.modules.execution.coding.service import CodingBusy
    from dotrix_backend.modules.workspace.projects.deps import ProjectAccess
    from dotrix_backend.modules.workspace.projects.models import Project
    from dotrix_backend.modules.workspace.workspaces.repository import MembershipRepository

    sessions, service, workspace_id, project_id, user_id, issue = race_world
    first = _race_run(workspace_id, project_id, issue, user_id, CodingRunStatus.PR_OPENED)
    first.branch, first.pr_number, first.pr_state = "kai/race-1", 1, PrState.OPEN  # a PR: nothing to fetch from GitHub
    async with sessions() as session:
        session.add(first)
        await session.commit()

    async def access(session):
        member = await MembershipRepository(session).get(workspace_id, user_id)
        return ProjectAccess(await session.get(Project, project_id), member)

    async with sessions() as a, sessions() as b:
        access_a, access_b = await access(a), await access(b)
        await service(a)._next_turn(access_a, first.session_id, location=CodingLocation.CLOUD)
        a.add(_race_run(workspace_id, project_id, issue, user_id, CodingRunStatus.AWAITING_APPROVAL,
                        session_id=first.session_id, turn=2))
        await a.flush()
        other = asyncio.create_task(service(b)._next_turn(access_b, first.session_id, location=CodingLocation.CLOUD))
        await asyncio.sleep(0.3)
        assert not other.done(), "B went ahead while A was still adding turn 2"
        await a.commit()
        with pytest.raises(CodingBusy):
            await asyncio.wait_for(other, 10)


# -- Plan 031: a turn's patch is kept and pushed byte for byte, whatever its files' encoding -------------

LATIN1 = b"caf\xe9\n"  # "café" in Latin-1: not UTF-8 text


async def _stored_patch(db_client: AsyncClient, run_id: str) -> tuple[bytes | None, str | None]:
    factory = db_client._transport.app.state.jobs.ctx.session_factory  # type: ignore[attr-defined]
    async with factory() as session:
        row = (await session.execute(select(CodingRun.pending_patch_bytes, CodingRun.pending_patch).where(
            CodingRun.id == uuid.UUID(run_id)))).one()
        return (bytes(row[0]) if row[0] is not None else None), row[1]


async def test_a_cloud_turn_changing_a_latin1_file_is_pushed_exactly(
    db_client: AsyncClient, coding, github, origin: Path, claude: ScriptedClaude, agent_script
) -> None:
    ada, _, ws, kun, _, _ = coding
    base = f"{ws}/projects/{kun['id']}"
    await db_client.patch(ws, json={"approval_mode_cap": "auto"}, headers=ada.headers)
    task = (await db_client.post(f"{base}/issues", json={"type": "task", "title": "Legacy"}, headers=ada.headers)).json()
    agent_script.say("Fine.")
    claude.edits = {"src/legacy.properties": LATIN1}
    run = (await db_client.post(f"{base}/coding/issues/{task['key']}/runs", json={"approval_mode": "auto"},
                                headers=ada.headers)).json()
    done = (await db_client.get(f"{base}/coding/runs/{run['id']}", headers=ada.headers)).json()
    assert done["status"] == "pr_opened", done
    assert _git_bytes(origin, "show", f"{done['branch']}:src/legacy.properties") == LATIN1
    shown = (await db_client.get(f"{base}/coding/runs/{run['id']}/diff", headers=ada.headers)).json()
    assert "caf\ufffd" in shown["diff"]  # what people see is decoded for display only


async def test_manual_latin1_changes_wait_as_bytes_and_are_pushed_exactly(
    db_client: AsyncClient, coding, github, origin: Path, claude: ScriptedClaude, agent_script
) -> None:
    ada, *_ = coding
    base, run = await _asked(db_client, coding)
    claude.edits = {"src/legacy.properties": LATIN1}
    await db_client.post(f"{base}/coding/runs/{run['id']}/decision", json={"decision": "approve"}, headers=ada.headers)
    assert (await db_client.get(f"{base}/coding/runs/{run['id']}", headers=ada.headers)).json()["status"] == "changes_ready"
    kept, text = await _stored_patch(db_client, run["id"])
    assert kept is not None and b"caf\xe9" in kept and text is None
    agent_script.say("Fine.")
    done = await _approve(db_client, base, run, ada.headers)
    assert done["status"] == "pr_opened", done
    assert _git_bytes(origin, "show", f"{done['branch']}:src/legacy.properties") == LATIN1


async def test_a_patch_that_waited_as_text_before_the_migration_is_still_pushed(
    db_client: AsyncClient, coding, github, origin: Path, claude: ScriptedClaude, agent_script
) -> None:
    ada, *_ = coding
    base, run = await _asked(db_client, coding)
    claude.edits = {"src/refunds.py": "def refund(amount):\n    return amount\n"}
    await db_client.post(f"{base}/coding/runs/{run['id']}/decision", json={"decision": "approve"}, headers=ada.headers)
    kept, _ = await _stored_patch(db_client, run["id"])
    assert kept is not None
    await _set_run(db_client, run["id"], pending_patch=kept.decode(), pending_patch_bytes=None)  # as an older row
    agent_script.say("Fine.")
    done = await _approve(db_client, base, run, ada.headers)
    assert done["status"] == "pr_opened", done
    assert _git(origin, "show", f"{done['branch']}:src/refunds.py") == "def refund(amount):\n    return amount"


async def test_a_local_result_with_patch_b64_is_stored_byte_for_byte(
    db_client: AsyncClient, coding, github, origin: Path, checkout: Path, tmp_path: Path, agent_script
) -> None:
    ada, _, ws, kun, _, _ = coding
    base = f"{ws}/projects/{kun['id']}"
    task = (await db_client.post(f"{base}/issues", json={"type": "task", "title": "Legacy"}, headers=ada.headers)).json()
    runner = _local_runner(db_client, coding, checkout, tmp_path, _tool({"src/legacy.properties": LATIN1}))
    await runner.register()
    run = (await db_client.post(f"{base}/coding/issues/{task['key']}/runs", json={"location": "local"},
                                headers=ada.headers)).json()
    await db_client.post(f"{base}/coding/runs/{run['id']}/decision", json={"decision": "approve"}, headers=ada.headers)
    assert await runner.once() is True
    ready = (await db_client.get(f"{base}/coding/runs/{run['id']}", headers=ada.headers)).json()
    assert ready["status"] == "changes_ready", ready
    assert [(f["path"], f["added"]) for f in ready["files_changed"]] == [("src/legacy.properties", 1)]
    kept, _ = await _stored_patch(db_client, run["id"])
    assert kept is not None and b"+caf\xe9\n" in kept
    agent_script.say("Fine.")
    done = await _approve(db_client, base, ready, ada.headers)
    assert done["status"] == "pr_opened", done
    assert _git_bytes(origin, "show", f"{done['branch']}:src/legacy.properties") == LATIN1


async def test_a_local_result_with_invalid_patch_b64_is_refused(
    db_client: AsyncClient, coding, checkout: Path, tmp_path: Path
) -> None:
    ada, _, ws, kun, _, _ = coding
    base = f"{ws}/projects/{kun['id']}"
    task = (await db_client.post(f"{base}/issues", json={"type": "task", "title": "Legacy"}, headers=ada.headers)).json()
    runner = _local_runner(db_client, coding, checkout, tmp_path, _tool({"src/a.txt": "a\n"}))
    registered = await runner.register()
    run = (await db_client.post(f"{base}/coding/issues/{task['key']}/runs", json={"location": "local"},
                                headers=ada.headers)).json()
    await db_client.post(f"{base}/coding/runs/{run['id']}/decision", json={"decision": "approve"}, headers=ada.headers)
    claimed = (await db_client.post(f"{ws}/coding/runners/{registered['id']}/claim", headers=ada.headers)).json()
    assert claimed["run"], claimed
    token = claimed["run"]["lease_token"]
    bad = await db_client.post(
        f"{ws}/coding/runners/{registered['id']}/runs/{run['id']}/result", headers=ada.headers,
        json={"lease_token": token, "outcome": "changes", "base_sha": _git(checkout, "rev-parse", "HEAD"),
              "patch_b64": "not base64 !!"})
    assert bad.status_code == 422, bad.text


async def test_reverting_a_latin1_turn_restores_the_original_bytes(
    db_client: AsyncClient, coding, github, origin: Path, claude: ScriptedClaude, agent_script
) -> None:
    ada, _, ws, kun, _, _ = coding
    base = f"{ws}/projects/{kun['id']}"
    task = (await db_client.post(f"{base}/issues", json={"type": "task", "title": "Legacy"}, headers=ada.headers)).json()
    agent_script.say("Fine.", "Fine.", "Fine.")
    claude.edits = {"src/legacy.properties": LATIN1}
    first = (await db_client.post(f"{base}/coding/issues/{task['key']}/runs", json={}, headers=ada.headers)).json()
    first = await _approve(db_client, base, first, ada.headers)
    claude.edits = {"src/legacy.properties": b"na\xefve\n"}
    second = (await db_client.post(f"{base}/coding/sessions/{first['session_id']}/turns", json={"message": "Rename"},
                                   headers=ada.headers)).json()
    second = await _approve(db_client, base, second, ada.headers)
    assert second["status"] == "pr_opened", second
    branch = first["branch"]
    assert _git_bytes(origin, "show", f"{branch}:src/legacy.properties") == b"na\xefve\n"
    revert = (await db_client.post(f"{base}/coding/runs/{second['id']}/revert", json={}, headers=ada.headers)).json()
    revert = await _approve(db_client, base, revert, ada.headers)
    assert revert["status"] == "pr_opened", revert
    assert _git_bytes(origin, "show", f"{branch}:src/legacy.properties") == LATIN1


async def test_a_session_keeps_the_profile_digest_its_engine_reported_while_the_worker_holds_the_run(
    db_client: AsyncClient, coding, github, claude: ScriptedClaude, agent_script
) -> None:
    """D2: the digest of the system profile an engine's session started with (fx reports it) is kept on the
    session, for the next resumed turn to check, and never by a worker another attempt fenced off."""
    from dotrix_backend.modules.execution.coding.models import CodingSession

    ada, _, ws, kun, _, _ = coding
    base = f"{ws}/projects/{kun['id']}"
    app = db_client._transport.app  # type: ignore[attr-defined]
    task = (await db_client.post(f"{base}/issues", json={"type": "task", "title": "Profile"}, headers=ada.headers)).json()
    agent_script.say("Fine.")
    claude.edits = {"src/profile.py": "VALUE = 1\n"}
    run = (await db_client.post(f"{base}/coding/issues/{task['key']}/runs", json={}, headers=ada.headers)).json()
    run = await _approve(db_client, base, run, ada.headers)
    assert run["status"] == "pr_opened"
    worker, factory = app.state.jobs.ctx.coding, app.state.jobs.ctx.session_factory
    run_id, session_id = uuid.UUID(run["id"]), uuid.UUID(run["session_id"])

    async def digest() -> str | None:
        async with factory() as session:
            return (await session.get(CodingSession, session_id)).profile_digest

    assert await digest() is None  # Claude Code takes no profile
    fenced = _LEASE.set(-1)  # a worker whose lease a newer attempt replaced
    try:
        await worker._record_profile(run_id, "b" * 64)
    finally:
        _LEASE.reset(fenced)
    assert await digest() is None
    await worker._record_profile(run_id, "a" * 64)
    assert await digest() == "a" * 64


@pytest.mark.parametrize("location", ["cloud", "local"])
async def test_repository_prompt_opens_a_reviewed_pr_without_an_issue(
    db_client: AsyncClient, coding, github, origin: Path, claude: ScriptedClaude, agent_script, db_session,
    checkout: Path, tmp_path: Path, location: str,
) -> None:
    ada, _, ws, project, _, _ = coding
    base = f"{ws}/projects/{project['id']}/coding"
    _git(origin, "branch", "release")
    edits = {"src/greeting.py": "GREETING = 'Hello'\n"}
    runner = None
    if location == "local":
        runner = _local_runner(db_client, coding, checkout, tmp_path, _tool(edits))
        await runner.register()
    response = await db_client.post(f"{base}/sessions", headers=ada.headers, json={
        "note": "Add a greeting", "base_branch": "release", "approval_mode": "manual", "location": location,
    })
    assert response.status_code == 201, response.text
    waiting = response.json()
    assert waiting["status"] == "awaiting_approval"
    assert waiting["base_branch"] == "release"
    run = await db_session.get(CodingRun, uuid.UUID(waiting["id"]))
    assert run is not None and run.issue_id is None and run.source_sha == _git(origin, "rev-parse", "release")
    claude.edits = edits
    agent_script.say("Checked the change.")
    approved = await db_client.post(f"{base}/runs/{waiting['id']}/decision", headers=ada.headers,
                                    json={"decision": "approve"})
    assert approved.status_code == 200, approved.text
    if runner is not None:
        assert approved.json()["status"] == "queued"
        assert await runner.once()
        approved = await db_client.get(f"{base}/runs/{waiting['id']}", headers=ada.headers)
        assert _git(checkout, "status", "--porcelain") == "?? notes.txt"
    assert approved.json()["status"] == "changes_ready", approved.text
    assert not github.pulls
    accepted = await db_client.post(f"{base}/runs/{waiting['id']}/decision", headers=ada.headers,
                                    json={"decision": "approve"})
    assert accepted.status_code == 200, accepted.text
    assert accepted.json()["status"] == "pr_opened"
    assert github.pulls[0]["base"] == "release"
    assert github.pulls[0]["title"] == "Add a greeting"
    listed = await db_client.get(f"{ws}/coding/sessions", headers=ada.headers)
    assert listed.status_code == 200, listed.text
    assert any(row["session_id"] == waiting["session_id"] and row["title"] == "Add a greeting" for row in listed.json())
    follow = await db_client.post(f"{base}/sessions/{waiting['session_id']}/turns", headers=ada.headers,
                                  json={"message": "Update the greeting", "approval_mode": "manual"})
    assert follow.status_code == 201, follow.text
    assert follow.json()["base_branch"] == "release"


async def test_repository_prompt_rejects_a_starting_branch_that_moved_before_approval(
    db_client: AsyncClient, coding, github, origin: Path,
) -> None:
    ada, _, ws, project, _, sandbox = coding
    base = f"{ws}/projects/{project['id']}/coding"
    response = await db_client.post(f"{base}/sessions", headers=ada.headers, json={
        "note": "Add a greeting", "approval_mode": "manual",
    })
    assert response.status_code == 201, response.text
    _git(origin, "-c", "user.name=Test", "-c", "user.email=test@example.invalid",
         "commit", "--allow-empty", "-qm", "Move the base")
    done = await _approve(db_client, base.removesuffix("/coding"), response.json(), ada.headers)
    assert done["status"] == "failed", done
    assert "starting branch changed" in done["error"]
    assert not github.pulls and sandbox.opened == 0


@pytest.mark.parametrize("branch_moved", [False, True])
async def test_cloud_recovery_restores_only_a_checkpoint_from_the_same_base(
    db_client: AsyncClient, coding, github, origin, monkeypatch, branch_moved, db_session,
) -> None:
    from dotrix_backend.modules.execution.coding.sandbox import SandboxError

    ada, _, _, _, _, sandbox = coding
    monkeypatch.setattr(sandbox, "kind", "openshell")
    (origin / ".gitignore").write_text("ignored.txt\n")
    _git(origin, "add", ".gitignore")
    _git(origin, "-c", "user.name=Test", "-c", "user.email=test@example.invalid", "commit", "-qm", "Ignore scratch files")
    original_code = CodingWorker._code
    attempts = []

    async def code(self, run_id, box, *args, checkpoint=None, **kwargs):
        attempts.append(box)
        if len(attempts) == 1:
            (box.root / "repo" / "saved.bin").write_bytes(b"\0saved\xff")
            (box.root / "repo" / "ignored.txt").write_text("scratch")
            assert checkpoint is not None
            await checkpoint()
            raise SandboxError("The sandbox stopped or was removed")  # as a lost sandbox reports it

        assert (box.root / "repo" / "saved.bin").read_bytes() == b"\0saved\xff"
        assert not (box.root / "repo" / "ignored.txt").exists()
        return await original_code(self, run_id, box, *args, checkpoint=checkpoint, **kwargs)

    monkeypatch.setattr(CodingWorker, "_code", code)
    base, waiting = await _asked(db_client, coding)
    interrupted = await _approve(db_client, base, waiting, ada.headers)
    assert interrupted["status"] == "recovery_required", interrupted
    run_id = uuid.UUID(waiting["id"])
    stored = await db_session.scalar(select(CodingRun.cloud_checkpoint).where(CodingRun.id == run_id))
    assert stored and "saved.bin" not in stored
    jobs = db_client._transport.app.state.jobs
    jobs.ctx = dataclasses.replace(jobs.ctx, coding=dataclasses.replace(jobs.ctx.coding, pool=WarmPool(3600, 0)))
    if branch_moved:
        _git(origin, "-c", "user.name=Test", "-c", "user.email=test@example.invalid",
             "commit", "--allow-empty", "-qm", "Move the branch")
    recovered = await db_client.post(f"{base}/coding/runs/{waiting['id']}/recover", headers=ada.headers, json={"action": "check"})
    assert recovered.status_code == 200, recovered.text
    run = (await db_client.get(f"{base}/coding/runs/{waiting['id']}", headers=ada.headers)).json()
    assert not github.pulls
    if branch_moved:
        assert run["status"] == "failed" and "checkpoint could not be verified" in run["error"], run
        assert len(attempts) == 1
    else:
        assert run["status"] == "changes_ready", run
        assert len(attempts) == 2 and attempts[0].root != attempts[1].root
        assert {file["path"] for file in run["files_changed"]} == {"saved.bin"}
        assert any("Restored unpublished changes" in event["text"] for event in run["events"])
        assert await db_session.scalar(select(CodingRun.cloud_checkpoint).where(CodingRun.id == run_id)) is None


@pytest.mark.parametrize("tool", ["start_coding", "spawn_coding"])
@pytest.mark.parametrize(("picked", "online", "expected"), [
    ("cloud", True, "cloud"),
    ("local", True, "local"),
    ("local", False, None),
    ("auto", True, "local"),
    ("auto", False, "cloud"),
])
async def test_chat_environment_controls_kai_admission(
    db_client: AsyncClient, coding, agent_script, db_session, tool, picked, online, expected,
) -> None:
    ada, _, ws, project, _, sandbox = coding
    base = f"{ws}/projects/{project['id']}"
    registered = await db_client.post(f"{ws}/coding/runners", headers=ada.headers, json={
        "name": "Studio Mac", "tools": ["fx"], "isolation": "srt", "project_ids": [project["id"]],
    })
    assert registered.status_code == 200, registered.text
    if not online:
        await db_session.execute(update(CodingRunner).where(CodingRunner.id == uuid.UUID(registered.json()["id"]))
                                 .values(last_seen_at=datetime.now(UTC) - timedelta(hours=1)))
        await db_session.commit()
    args = {}
    if tool == "start_coding":
        issue = (await db_client.post(f"{base}/issues", headers=ada.headers,
                                     json={"type": "task", "title": "Add a greeting"})).json()
        args["issue_key"] = issue["key"]
    else:
        args["objective"] = "Add a greeting"
    # Nova's tool choices must not override a UI choice, even when cloud is otherwise available.
    hint = "local" if picked == "cloud" else "cloud"
    model = agent_script.say(tool_call(tool, location=hint, **args), "I checked the coding environment.")
    created = await db_client.post(f"{base}/agent/runs", headers=ada.headers, json={
        "message": "Build the greeting", "work_mode": "build", "coding_location": picked,
    })
    assert created.status_code == 202, created.text
    assert created.json()["coding_location"] == picked
    runs = (await db_client.get(f"{base}/coding/runs", headers=ada.headers)).json()
    if expected is None:
        assert runs == []
        assert any("Studio Mac is offline" in m.content for call in model.received for m in call if m.type == "tool")
    else:
        [run] = runs
        assert run["location"] == expected
        assert run["status"] == "awaiting_approval"
    assert sandbox.opened == 0


async def test_pausing_nova_handoffs_preserves_admitted_runs_and_direct_coding(
    db_client: AsyncClient, coding, agent_script, monkeypatch, github, claude: ScriptedClaude,
) -> None:
    ada, _, ws, project, _, _ = coding
    base = f"{ws}/projects/{project['id']}"
    headers = ada.headers
    await db_client.patch(ws, json={"approval_mode_cap": "accept_edits"}, headers=headers)
    issue = (await db_client.post(f"{base}/issues", json={"type": "task", "title": "Ship refunds"}, headers=headers)).json()
    agent_script.say(tool_call("start_coding", issue_key=issue["key"]), "Kai is waiting for approval.")
    created = await db_client.post(f"{base}/agent/runs", headers=headers, json={
        "message": "Build refunds", "work_mode": "build", "approval_mode": "accept_edits",
    })
    assert created.status_code == 202, created.text
    [admitted] = (await db_client.get(f"{base}/coding/runs", headers=headers)).json()
    assert admitted["status"] == "awaiting_approval"

    # The real deployment rebuilds the API and worker settings on restart.
    monkeypatch.setattr(db_client._transport.app.state.settings, "nova_kai_handoffs_enabled", False)
    scripted = agent_script.say(tool_call("create_issue", type="task", title="Paused handoff", assignee="coding-agent"),
                               "Handoffs are paused.")
    paused = await db_client.post(f"{base}/agent/runs", headers=headers, json={
        "message": "Assign a new task to Kai", "work_mode": "build", "approval_mode": "accept_edits",
    })
    assert paused.status_code == 202, paused.text
    assert paused.json()["status"] == "completed"
    assert not {"start_coding", "spawn_coding"} & set(scripted.tools_received[0])
    assert [i["key"] for i in (await db_client.get(f"{base}/issues", headers=headers)).json()] == [issue["key"]]
    assert [r["id"] for r in (await db_client.get(f"{base}/coding/runs", headers=headers)).json()] == [admitted["id"]]

    # The admitted handoff still executes and completes. A direct request can
    # still be linked to a conversation while the switch is off.
    claude.edits = {"README.md": "# Refunds\n"}
    agent_script.say("Reviewed.")
    await _approve(db_client, base, admitted, headers)
    completed = (await db_client.get(f"{base}/coding/runs/{admitted['id']}", headers=headers)).json()
    assert completed["status"] == "pr_opened"
    direct = await db_client.post(f"{base}/coding/sessions", headers=headers, json={
        "note": "Check logging", "thread_id": created.json()["thread_id"],
    })
    assert direct.status_code == 201, direct.text
    stopped = await db_client.post(f"{base}/coding/runs/{direct.json()['id']}/stop", headers=headers)
    assert stopped.status_code == 200 and stopped.json()["status"] == "stopped"


@pytest.mark.parametrize("connected", [False, True])
async def test_fresh_cloud_draft_builds_without_publishing_and_exports_only_to_requester(
    db_client: AsyncClient, coding, github, origin: Path, claude: ScriptedClaude, agent_script,
    connected: bool, monkeypatch, tmp_path: Path,
) -> None:
    ada, cat, ws, project, _, sandbox = coding
    base = f"{ws}/projects/{project['id']}"
    app = db_client._transport.app  # type: ignore[attr-defined]
    app.state.settings.coding_sandbox = "openshell"
    monkeypatch.setattr(sandbox, "kind", "openshell")
    if connected:
        github.branch_heads = lambda repo, branch: None
        github.branch_lists["kunemi/api"] = []
    else:
        deleted = await db_client.delete(f"{base}/repository", headers=ada.headers)
        assert deleted.status_code == 204, deleted.text
        app.state.settings.github_app_id = None
        worker = app.state.jobs.ctx.coding
        app.state.jobs.ctx = dataclasses.replace(app.state.jobs.ctx, coding=dataclasses.replace(worker, app=None))

    async def no_remote(ref):
        pytest.fail("A private draft must not fetch or push a GitHub remote")

    worker = app.state.jobs.ctx.coding
    app.state.jobs.ctx = dataclasses.replace(app.state.jobs.ctx, coding=dataclasses.replace(worker, repo_url=no_remote))
    original = _git(origin, "rev-parse", "main")
    agent_script.say("Review")
    claude.edits = {"README.md": "# Fresh project\n", "binary.bin": b"\x00\xff\x00\xc2"}
    claude.checks = [["sh", "-c", 'test -z "$(git remote)" && test -z "$(git ls-tree --name-only HEAD)"']]
    asked = await db_client.post(f"{base}/coding/sessions", headers=ada.headers, json={
        "note": "Create starter files", "location": "cloud", "approval_mode": "manual",
    })
    assert asked.status_code == 201, asked.text
    run = asked.json()
    assert run["draft_workspace"] and run["status"] == "awaiting_approval" and sandbox.opened == 0
    run = await _approve(db_client, base, run, ada.headers)
    assert run["status"] == "draft_ready", run
    assert not run["can_decide"] and not run["pr_url"] and not run["branch"] and not run["commit_sha"]
    assert not github.pulls and not github.forks and _git(origin, "rev-parse", "main") == original
    url = f"{base}/coding/runs/{run['id']}"
    download = await db_client.get(f"{url}/draft.patch", headers=ada.headers)
    assert download.status_code == 200, download.text
    assert download.headers["Cache-Control"] == "private, no-store"
    assert b"GIT binary patch" in download.content
    assert (await db_client.get(f"{url}/draft.patch", headers=cat.headers)).status_code == 404
    restored = tmp_path / "restored"
    restored.mkdir()
    _git(restored, "init", "-q")
    patch = tmp_path / "export.patch"
    patch.write_bytes(download.content)
    _git(restored, "apply", "--index", str(patch))
    assert (restored / "README.md").read_text() == "# Fresh project\n"
    assert (restored / "binary.bin").read_bytes() == b"\x00\xff\x00\xc2"
    diff = await db_client.get(f"{url}/diff", headers=ada.headers)
    assert diff.status_code == 200 and "Fresh project" in diff.json()["diff"]
    assert (await db_client.post(f"{url}/decision", headers=ada.headers, json={"decision": "approve"})).status_code == 409


@pytest.mark.parametrize("branch_list,branch", [(["other"], None), (403, None), ([], "missing")])
async def test_missing_or_unverified_branch_does_not_fall_back_to_private_draft(
    db_client: AsyncClient, coding, github, branch_list, branch,
) -> None:
    ada, _, ws, project, _, sandbox = coding
    app = db_client._transport.app  # type: ignore[attr-defined]
    app.state.settings.coding_sandbox = "openshell"
    github.branch_heads = lambda name, branch: None
    github.branch_lists["kunemi/api"] = branch_list
    asked = await db_client.post(f"{ws}/projects/{project['id']}/coding/sessions", headers=ada.headers, json={
        "note": "Build", "location": "cloud", **({"base_branch": branch} if branch else {}),
    })
    assert asked.status_code == 409, asked.text
    assert sandbox.opened == 0 and not github.pulls


async def test_legacy_follow_up_after_rejection_before_session_creation(
    db_client, coding, db_session, claude, agent_script,
) -> None:
    ada, cat, *_ = coding
    base, first = await _asked(db_client, coding)
    rejected = await db_client.post(
        f"{base}/coding/runs/{first['id']}/decision", headers=ada.headers, json={"decision": "reject"},
    )
    assert rejected.json()["status"] == "rejected"
    assert await db_session.get(CodingSession, uuid.UUID(first["session_id"])) is None
    turns = f"{base}/coding/sessions/{first['session_id']}/turns"
    assert (await db_client.post(turns, headers=cat.headers, json={"message": "Retry"})).status_code == 404
    retry = await db_client.post(turns, headers=ada.headers, json={"message": "Retry"})
    assert retry.status_code == 201, retry.text
    claude.edits = {"src/change.py": "value = 1\n"}
    agent_script.say("Reviewed.")
    approved = await _approve(db_client, base, retry.json(), ada.headers)
    assert approved["status"] == "pr_opened", approved


async def test_bound_session_rechecks_owner_source_and_revocation_before_approval(
    db_client, coding, db_session, claude, agent_script,
) -> None:
    from dotrix_backend.modules.execution.coding.authorization import (
        authorized_project,
        repository_scope,
    )
    from dotrix_backend.modules.integrations.connectors.models import GitHubInstallation

    ada, cat, ws, project, _, _ = coding
    base = f"{ws}/projects/{project['id']}/coding"
    response = await db_client.post(
        f"{base}/sessions", headers=ada.headers,
        json={"note": "Review change", "base_branch": "main", "approval_mode": "manual", "location": "cloud"},
    )
    assert response.status_code == 201, response.text
    pending = response.json()
    decision = f"{base}/runs/{pending['id']}/decision"
    claude.edits = {"src/change.py": "value = 1\n"}
    agent_script.say("Reviewed.")
    approved = await db_client.post(decision, headers=ada.headers, json={"decision": "approve"})
    assert approved.json()["status"] == "changes_ready"
    run = await db_session.get(CodingRun, uuid.UUID(pending["id"]))
    session = await db_session.get(CodingSession, run.session_id)
    binding = CodingRepositoryBinding(workspace_id=run.workspace_id, github_repo_id=9001, installation_id=111)
    db_session.add(binding)
    await db_session.flush()
    session.binding_id, session.owner_user_id = binding.id, run.requested_by_id
    await db_session.commit()

    scope = dict(workspace_id=run.workspace_id, requester_id=run.requested_by_id, session_id=run.session_id,
                 project_id=run.project_id, source_repo_id=9001)
    assert await authorized_project(db_session, run) is not None
    for change in (dict(requester_id=uuid.UUID(str(cat.id))), dict(workspace_id=uuid.uuid4()),
                   dict(project_id=None), dict(source_repo_id=9002)):
        assert await repository_scope(db_session, **(scope | change)) is None
    installation = await db_session.scalar(select(GitHubInstallation).where(GitHubInstallation.workspace_id == run.workspace_id))
    installation.suspended_at = datetime.now(UTC)
    await db_session.flush()
    assert await authorized_project(db_session, run) is None
    installation.suspended_at = None
    binding.revoked_at = datetime.now(UTC)
    await db_session.commit()
    assert await authorized_project(db_session, run) is None
    denied = await db_client.post(decision, headers=ada.headers, json={"decision": "approve"})
    assert denied.status_code == 403, denied.text
    rejected = await db_client.post(decision, headers=ada.headers, json={"decision": "reject"})
    assert rejected.json()["status"] == "rejected"
    follow_up = await db_client.post(f"{base}/sessions/{run.session_id}/turns", headers=ada.headers,
                                     json={"message": "Continue"})
    assert follow_up.status_code == 403, follow_up.text


async def test_session_audit_distinguishes_project_issue_and_repository_evidence(
    db_client, coding, db_session, claude, agent_script,
) -> None:
    ada, _, ws, project, _, _ = coding
    base = f"{ws}/projects/{project['id']}"
    audit = (Path(__file__).resolve().parents[2] / "scripts/audit_code_sessions.sql").read_text()
    task = await db_client.post(
        f"{base}/issues", json={"type": "task", "title": "Private issue"}, headers=ada.headers,
    )
    issue_run = await db_client.post(
        f"{base}/coding/issues/{task.json()['key']}/runs", json={}, headers=ada.headers,
    )
    assert issue_run.status_code == 201, issue_run.text
    response = await db_client.post(
        f"{base}/coding/sessions", headers=ada.headers,
        json={"note": "Private prompt", "base_branch": "main", "approval_mode": "manual", "location": "cloud"},
    )
    assert response.status_code == 201, response.text
    connection = await db_session.connection()
    report = await connection.exec_driver_sql(audit)
    assert report.all() == [("missing_session_row", 2)]
    assert await reconcile(connection) == {"missing_session_row": 2}

    agent_script.say("Reviewed.", "Reviewed.")
    for index, pending in enumerate((issue_run, response)):
        claude.edits = {f"src/change{index}.py": "value = 1\n"}
        approved = await _approve(db_client, base, pending.json(), ada.headers)
        assert approved["status"] in {"pr_opened", "changes_ready"}, approved["status"]
    report = await connection.exec_driver_sql(audit)
    assert report.all() == [("consistent_history", 1), ("missing_source", 1)]

    await db_session.execute(
        update(ConnectedRepo).where(ConnectedRepo.project_id == uuid.UUID(project["id"]))
        .values(github_repo_id=ConnectedRepo.github_repo_id + 10000)
    )
    report = await connection.exec_driver_sql(audit)
    assert report.all() == [("missing_source", 1), ("repository_changed_or_removed", 1)]
    assert await reconcile(connection, apply=True) == {
        "missing_source": 1, "repository_changed_or_removed": 1, "updated": 0,
    }
    assert await db_session.scalar(select(CodingRepositoryBinding)) is None


async def test_code_binding_is_workspace_scoped_and_legacy_sessions_stay_unbound(
    db_client, coding, db_session, claude, agent_script, signup,
) -> None:
    ada, _, ws, _, _, _ = coding
    base, pending = await _asked(db_client, coding)
    claude.edits = {"src/change.py": "value = 1\n"}
    agent_script.say("Reviewed.")
    await _approve(db_client, base, pending, ada.headers)
    session = await db_session.get(CodingSession, uuid.UUID(pending["session_id"]))
    assert session is not None and session.owner_user_id is None and session.binding_id is None
    other = await signup(email="binding-other@example.com")
    [personal] = (await db_client.get("/v1/workspaces", headers=other.headers)).json()
    workspace = uuid.UUID(ws.split("/")[-1])
    local = CodingRepositoryBinding(workspace_id=workspace, github_repo_id=9001, installation_id=111)
    foreign = CodingRepositoryBinding(workspace_id=uuid.UUID(personal["id"]), github_repo_id=9001, installation_id=111)
    db_session.add_all([local, foreign])
    await db_session.flush()
    with pytest.raises(IntegrityError, match="fk_coding_sessions_workspace_binding"):
        async with db_session.begin_nested():
            session.binding_id = foreign.id
            await db_session.flush()
    with pytest.raises(IntegrityError, match="UniqueViolation"):
        async with db_session.begin_nested():
            db_session.add(CodingRepositoryBinding(workspace_id=workspace, github_repo_id=9001, installation_id=111))
            await db_session.flush()
    session.binding_id = local.id
    session.owner_user_id = uuid.UUID(str(ada.id))
    await db_session.flush()
    await db_session.refresh(session)
    assert session.binding_id == local.id and str(session.owner_user_id) == str(ada.id)

async def test_reconcile_code_history_is_opt_in_retryable_and_preserves_conflicts(
    db_client, coding, db_session, claude, agent_script,
) -> None:
    ada, cat, ws, project, _, _ = coding
    base = f"{ws}/projects/{project['id']}"
    agent_script.say("Reviewed.", "Reviewed.")
    ids = []
    for index in range(2):
        response = await db_client.post(
            f"{base}/coding/sessions", headers=ada.headers,
            json={"note": f"Private prompt {index}", "base_branch": "main", "approval_mode": "manual", "location": "cloud"},
        )
        assert response.status_code == 201, response.text
        claude.edits = {f"src/change{index}.py": "value = 1\n"}
        await _approve(db_client, base, response.json(), ada.headers)
        ids.append(uuid.UUID(response.json()["session_id"]))

    connection = await db_session.connection()
    assert await reconcile(connection) == {"eligible": 2}
    async with connection.begin_nested() as reconnected:
        await connection.execute(
            update(ConnectedRepo).where(ConnectedRepo.project_id == uuid.UUID(project["id"]))
            .values(connected_at=datetime.now(UTC) + timedelta(days=1))
        )
        assert await reconcile(connection, apply=True) == {"unverified_installation": 2, "updated": 0}
        await reconnected.rollback()
    assert await db_session.scalar(select(CodingRepositoryBinding)) is None
    async with connection.begin_nested() as savepoint:
        assert await reconcile(connection, apply=True) == {"updated": 2}
        await savepoint.rollback()
    assert await reconcile(connection) == {"eligible": 2}
    assert await reconcile(connection, apply=True) == {"updated": 2}
    assert await reconcile(connection, apply=True) == {"already_bound": 2, "updated": 0}
    binding = (await db_session.scalars(select(CodingRepositoryBinding))).one()
    sessions = (await db_session.scalars(select(CodingSession).where(CodingSession.id.in_(ids)))).all()
    assert len(sessions) == 2
    assert all(s.binding_id == binding.id and str(s.owner_user_id) == str(ada.id) for s in sessions)

    sessions[0].owner_user_id = uuid.UUID(str(cat.id))
    await db_session.flush()
    assert await reconcile(connection, apply=True) == {
        "already_bound": 1, "existing_provenance_conflict": 1, "updated": 0,
    }
    await db_session.refresh(sessions[0])
    assert str(sessions[0].owner_user_id) == str(cat.id)
    binding.revoked_at = datetime.now(UTC)
    await db_session.flush()
    assert await reconcile(connection, apply=True) == {"revoked_binding": 2, "updated": 0}

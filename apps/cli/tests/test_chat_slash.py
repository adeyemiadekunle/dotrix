"""Unit tests for `/file`, `/folder`, and `/skills` interactive slash commands in `dotrix chat`."""
from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

from dotrix_cli.cli import _ChatSession


def _make_session(tmp_path: Path) -> _ChatSession:
    session = _ChatSession.__new__(_ChatSession)
    session.project_root = tmp_path.resolve()
    session.state = SimpleNamespace(workspace_id="ws-1")
    session.client = SimpleNamespace(
        client=SimpleNamespace(
            get=lambda _path: {
                "items": [
                    {"id": "security-review", "enabled": True, "description": "OWASP review"},
                    {"id": "disabled-skill", "enabled": False, "description": "Off"},
                ]
            }
        )
    )
    session.thread = None
    session.agent = "auto"
    session.model = None
    session.runtime = None
    session.work_mode = None
    session.approval_mode = None
    session.limited = None
    session.sessions = set()
    session.attached_context = []
    return session


def test_chat_slash_file_folder_and_skills(tmp_path: Path, capsys) -> None:
    (tmp_path / "src").mkdir()
    (tmp_path / "src" / "app.py").write_text("print('hi')\n", encoding="utf-8")
    session = _make_session(tmp_path)

    assert session.command("/file src/app.py") is True
    assert session.command("/folder src") is True
    assert session.command("/skills") is True
    out = capsys.readouterr().out
    assert "security-review" in out
    assert "disabled-skill" not in out

    assert session.command("/skills security-review") is True
    assert session.attached_context == ["File: src/app.py", "Folder: src/", "Use skill `security-review`"]

    # Outside-repo paths are refused.
    assert session.command("/file ../outside.txt") is True
    assert "Path must stay inside this repository." in capsys.readouterr().out
    assert len(session.attached_context) == 3

    assert session.command("/skills clear") is True
    assert session.attached_context == ["File: src/app.py", "Folder: src/"]


def test_chat_session_resolves_registered_project_name(tmp_path: Path, monkeypatch) -> None:
    import dotrix_cli.cli as cli_mod

    repo = tmp_path / "linked-repo"
    (repo / "src").mkdir(parents=True)
    (repo / "src" / "main.py").write_text("x = 1\n", encoding="utf-8")

    monkeypatch.setattr(cli_mod.registry, "resolve", lambda name: str(repo) if name == "my-app" else name)
    monkeypatch.setattr(cli_mod, "_platform_agent", lambda _p: (SimpleNamespace(workspace_id="ws-1"), SimpleNamespace()))

    session = _ChatSession("my-app", None, agent="auto", model=None, work_mode=None, approval_mode=None, runtime=None)
    assert session.project_root == repo.resolve()
    assert session.command("/file src/main.py") is True
    assert session.attached_context == ["File: src/main.py"]


def test_chat_slash_compact_and_model_switch(tmp_path: Path, capsys) -> None:
    session = _make_session(tmp_path)
    calls: list[tuple] = []
    followed: list[dict] = []
    session.client.compact = lambda tid, *, model=None, instructions=None: (
        calls.append((tid, model, instructions))
        or {"id": "run-2", "thread_id": "thread-2", "conversation_model": model or "anthropic:claude-sonnet-4-6"}
    )
    session.follow = lambda run: followed.append(run)  # type: ignore[method-assign]
    assert session.command("/model openai:gpt-5.4") is True
    assert session.model == "openai:gpt-5.4"
    assert calls == []

    session.thread = "thread-1"
    assert session.command("/compact focus on tests") is True
    assert session.thread == "thread-2"
    assert calls[-1] == ("thread-1", None, "focus on tests")
    assert len(followed) == 1

    assert session.command("/model google_genai:gemini-2.5-pro") is True
    assert session.model == "google_genai:gemini-2.5-pro"
    assert calls[-1] == ("thread-2", "google_genai:gemini-2.5-pro", None)
    assert len(followed) == 2

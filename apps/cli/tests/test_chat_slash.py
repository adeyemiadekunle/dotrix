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

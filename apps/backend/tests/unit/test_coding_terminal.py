"""Unit tests for the read-only cloud workspace terminal (`TurnFiles.terminal`)."""
from __future__ import annotations

import subprocess
from pathlib import Path
from types import SimpleNamespace

import pytest

from dotrix_backend.core.errors import Unprocessable
from dotrix_backend.modules.execution.coding.files import TurnFiles


def _init_repo(tmp_path: Path) -> tuple[Path, str]:
    subprocess.run(["git", "init", "-q"], cwd=tmp_path, check=True)
    subprocess.run(["git", "config", "user.email", "test@example.com"], cwd=tmp_path, check=True)
    subprocess.run(["git", "config", "user.name", "Test"], cwd=tmp_path, check=True)
    (tmp_path / "README.md").write_text("hello world\n", encoding="utf-8")
    (tmp_path / "src").mkdir()
    (tmp_path / "src" / "app.py").write_text("print('v1')\n", encoding="utf-8")
    subprocess.run(["git", "add", "."], cwd=tmp_path, check=True)
    subprocess.run(["git", "commit", "-q", "-m", "initial"], cwd=tmp_path, check=True)
    sha = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=tmp_path, text=True).strip()
    return tmp_path, sha


async def test_cloud_terminal_git_status_diff_ls_cat_and_help(tmp_path: Path) -> None:
    repo, base_sha = _init_repo(tmp_path)
    diff = (
        "diff --git a/src/app.py b/src/app.py\n"
        "--- a/src/app.py\n"
        "+++ b/src/app.py\n"
        "@@ -1 +1 @@\n"
        "-print('v1')\n"
        "+print('v2')\n"
    )
    run = SimpleNamespace(branch="kai/test", base_sha=base_sha)
    files = TurnFiles(session=None, checkouts=None)  # type: ignore[arg-type]

    async def fake_prepared(_run):
        from dotrix_backend.modules.execution.coding.files import _apply
        after = await _apply(repo, base_sha, diff.encode())
        return repo, base_sha, after

    files._prepared = fake_prepared  # type: ignore[method-assign]

    st = await files.terminal(None, run, "git status")  # type: ignore[arg-type]
    assert st.exit_code == 0
    assert "On branch kai/test" in st.output
    assert "src/app.py" in st.output

    ls = await files.terminal(None, run, "ls src")  # type: ignore[arg-type]
    assert ls.exit_code == 0 and ls.output.strip() == "app.py"

    cat = await files.terminal(None, run, "cat src/app.py")  # type: ignore[arg-type]
    assert cat.exit_code == 0 and "print('v2')" in cat.output

    df = await files.terminal(None, run, "git diff --stat")  # type: ignore[arg-type]
    assert df.exit_code == 0 and "src/app.py" in df.output

    lg = await files.terminal(None, run, "git log -n 1")  # type: ignore[arg-type]
    assert lg.exit_code == 0 and "initial" in lg.output

    blocked = await files.terminal(None, run, "rm -rf /")  # type: ignore[arg-type]
    assert blocked.exit_code == 127

    with pytest.raises(Unprocessable):
        await files.terminal(None, run, "cat ../secret")  # type: ignore[arg-type]

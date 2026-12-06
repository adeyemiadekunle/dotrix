"""Tests for pure lazy scratch workspace operations and path/size guards."""
import pytest

from dotrix_execution import (
    MAX_FILE_BYTES,
    MAX_SCRATCH_FILES,
    MAX_WORKSPACE_BYTES,
    ScratchPatchOp,
    ScratchPathError,
    ScratchWorkspace,
    validate_scratch_path,
)


@pytest.mark.parametrize(
    "bad_path",
    [
        "",
        " ",
        " notes.md",
        "notes.md ",
        "/etc/passwd",
        "../secret.txt",
        "a/../b.md",
        "./notes.md",
        "a\\b.md",
        "notes\x00.md",
        ".git/config",
        "sub/.git/HEAD",
        ".fx/settings.json",
        "a//b.md",
        "a/",
        "x" * 241,
    ],
)
def test_validate_scratch_path_rejects_traversal_and_special_paths(bad_path: str) -> None:
    with pytest.raises(ScratchPathError):
        validate_scratch_path(bad_path)


def test_scratch_workspace_create_edit_delete_and_export_patch() -> None:
    ws0 = ScratchWorkspace.from_json(None)
    assert ws0.list_files() == []
    assert ws0.diff().diff == ""
    assert ws0.export_patch() == b""

    ws1, diff1 = ws0.preview_patch(ScratchPatchOp(path="docs/notes.md", content="# Hello\n\nWorld\n"))
    # preview_patch must not mutate ws0
    assert ws0.list_files() == []
    assert ws1.list_files() == ["docs/notes.md"]
    assert ws1.list_files("docs") == ["docs/notes.md"]
    assert ws1.list_files("other") == []
    assert len(diff1.files) == 1
    assert diff1.files[0].status == "added"
    assert diff1.files[0].additions == 3
    assert "diff --git a/docs/notes.md b/docs/notes.md" in diff1.diff
    assert "new file mode 100644" in diff1.diff
    assert "+# Hello" in diff1.diff

    read_full = ws1.read_file("docs/notes.md")
    assert read_full.content == "# Hello\n\nWorld\n"
    read_slice = ws1.read_file("docs/notes.md", start_line=3, end_line=3)
    assert read_slice.content == "World\n"

    ws2, diff2 = ws1.preview_patch(
        ScratchPatchOp(path="docs/notes.md", old_text="World", new_text="Dotrix")
    )
    assert diff2.files[0].status == "modified"
    assert "-World" in diff2.diff and "+Dotrix" in diff2.diff

    full_patch = ws2.export_patch()
    assert b"diff --git a/docs/notes.md b/docs/notes.md" in full_patch
    assert b"+Dotrix" in full_patch

    roundtrip = ScratchWorkspace.from_json(ws2.to_json())
    assert roundtrip.read_file("docs/notes.md").content == "# Hello\n\nDotrix\n"

    ws3, diff3 = ws2.preview_patch(ScratchPatchOp(path="docs/notes.md", delete=True))
    assert ws3.list_files() == []
    assert diff3.files[0].status == "deleted"
    assert "deleted file mode 100644" in diff3.diff


def test_scratch_workspace_rejects_ambiguous_edit_and_enforces_limits() -> None:
    ws0 = ScratchWorkspace.from_json(None)
    ws1, _ = ws0.preview_patch(ScratchPatchOp(path="dup.txt", content="foo\nfoo\n"))
    with pytest.raises(ValueError, match="matched 2 times"):
        ws1.preview_patch(ScratchPatchOp(path="dup.txt", old_text="foo", new_text="bar"))
    with pytest.raises(ValueError, match="not found"):
        ws1.preview_patch(ScratchPatchOp(path="dup.txt", old_text="baz", new_text="bar"))

    with pytest.raises(ValueError, match="exceeds"):
        ws0.preview_patch(ScratchPatchOp(path="big.txt", content="a" * (MAX_FILE_BYTES + 1)))

    # Exceeding workspace byte cap across multiple files
    ws = ws0
    chunk = "x" * (MAX_FILE_BYTES - 16)
    count = (MAX_WORKSPACE_BYTES // len(chunk))
    for idx in range(count):
        ws, _ = ws.preview_patch(ScratchPatchOp(path=f"f{idx}.txt", content=chunk))
    with pytest.raises(ValueError, match="exceeds"):
        ws.preview_patch(ScratchPatchOp(path="overflow.txt", content=chunk))

    # Exceeding file count cap
    ws_many = ws0
    for idx in range(MAX_SCRATCH_FILES):
        ws_many, _ = ws_many.preview_patch(ScratchPatchOp(path=f"m/{idx}.txt", content="a"))
    with pytest.raises(ValueError, match="exceeds"):
        ws_many.preview_patch(ScratchPatchOp(path="m/extra.txt", content="a"))

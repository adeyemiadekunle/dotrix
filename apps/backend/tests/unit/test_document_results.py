from dotrix_backend.modules.intelligence.agents.document_results import (
    document_glob,
    document_grep,
    perform_string_replacement,
    slice_read_response,
)


def file(content):
    return {"content": content, "encoding": "utf-8", "created_at": "", "modified_at": ""}


def test_document_reads_preserve_pagination_and_literal_grep():
    page = slice_read_response(file("a\r\nb\r\nlast"), 1, 1)
    assert page.file_data["content"] == "b\n"
    assert (page.start_line, page.end_line, page.next_offset, page.total_lines) == (2, 2, 2, 3)
    assert slice_read_response(file("line"), 0, 0).no_lines_requested
    files = {"/docs/a.md": file("a*\nabc\na*"), "/docs/sub/b.md": file("a*"), "/docs2/x.md": file("a*")}
    assert [m["path"] for m in document_glob(files, "**/*.md", "/docs").matches] == ["/docs/sub/b.md", "/docs/a.md"]
    matches = document_grep(files, "a*", "/docs", "*.md", max_count=2)
    assert [m["line"] for m in matches.matches] == [1, 3]
    assert matches.truncated
    assert document_glob(files, "../*", "/docs").error


def test_document_edits_refuse_ambiguous_and_empty_matches():
    assert isinstance(perform_string_replacement("hello hello", "hello", "hi", False), str)
    assert isinstance(perform_string_replacement("hello", "", "hi", True), str)
    assert perform_string_replacement("hello hello", "hello", "hi", True) == ("hi hi", 2)



def test_document_grep_distinguishes_exact_file_and_directory():
    files = {
        "/docs/a.md": file("match"),
        "/docs/a.md/child.md": file("match"),
        "/docs/other.md": file("match"),
    }
    assert document_grep(files, "match", "/docs/a.md", "*.md").matches == [
        {"path": "/docs/a.md", "line": 1, "text": "match"},
    ]
    assert document_grep(files, "match", "docs/./a.md", "*.txt").matches == []
    assert [m["path"] for m in document_grep(files, "match", "/docs/a.md/", None).matches] == [
        "/docs/a.md/child.md",
    ]
    assert document_grep(files, "match", "/docs/missing.md", None).matches == []
    assert document_grep(files, "match", "/docs/../a.md", None).error

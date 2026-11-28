"""Generic document ingestion: any supported file in, normalized markdown out.

Subagents only ever read markdown through the standard deepagents read_file tool. Rather than writing a separate
reader per extension for them, everything is normalized to markdown ONCE at ingest time:

    docx / pptx / xlsx / pdf / html / csv   --(converters)-->  .md
    md / txt / rst / json / xml             --(as text)----->  .md

Originals are kept too, so nothing is lossy: normalization is just what the agents read; the source of truth for a
human is still the original file.

The converters are markitdown's (Microsoft, MIT), kept in `_vendor/markitdown` without the parts that weigh the most:
its file-type guesser (magika: onnxruntime, sympy and numpy, about 130 MB on disk) and its pandas-based Excel reader
(about 50 MB). We always know the extension, so the converter is picked from it, and .xlsx is read with openpyxl here.
Nothing is imported until a document is converted: the API, which only enqueues conversions, never loads them.
"""
from __future__ import annotations

import datetime as dt
import io
import re
import shutil
import threading
import zipfile
from pathlib import Path
from typing import TYPE_CHECKING, Any

from .config import ProjectConfig

if TYPE_CHECKING:
    from ._vendor.markitdown import DocumentConverter

_PLAIN_TEXT_EXTS = {".md", ".markdown", ".txt", ".rst", ".json", ".xml"}
_CONVERTED_EXTS = {".pdf", ".docx", ".pptx", ".xlsx", ".html", ".htm", ".csv"}
# What to_markdown() accepts. Old Excel (.xls, 97-2003) isn't: save it as .xlsx.
SUPPORTED_EXTENSIONS = frozenset(_PLAIN_TEXT_EXTS | _CONVERTED_EXTS)

_converters: dict[str, DocumentConverter] = {}
_lock = threading.Lock()


class UnsupportedDocument(ValueError):
    pass


def _converter(suffix: str) -> DocumentConverter:
    """The converter for a suffix, made (and its libraries imported) the first time one is needed."""
    with _lock:
        if suffix not in _converters:
            from ._vendor.markitdown import converters

            made = {
                ".pdf": converters.PdfConverter, ".docx": converters.DocxConverter,
                ".pptx": converters.PptxConverter, ".html": converters.HtmlConverter,
                ".htm": converters.HtmlConverter, ".csv": converters.CsvConverter,
            }[suffix]()
            _converters[suffix] = made
        return _converters[suffix]


def to_markdown(filename: str, data: bytes) -> str:
    """Convert a document's bytes to markdown. Pure: no files, no project.

    Blocking and CPU-bound (PDF parsing especially); call it off the event loop.
    Raises UnsupportedDocument for unknown formats or files that can't be read.
    """
    suffix = Path(filename).suffix.lower()
    if suffix not in SUPPORTED_EXTENSIONS:
        hint = ": save it as .xlsx" if suffix == ".xls" else ""
        raise UnsupportedDocument(f"Unsupported format {suffix or '(none)'}{hint}")
    if suffix in _PLAIN_TEXT_EXTS:
        return data.decode("utf-8", errors="replace")
    try:
        if suffix == ".xlsx":
            return xlsx_to_markdown(data)
        from ._vendor.markitdown import StreamInfo

        result = _converter(suffix).convert(io.BytesIO(data), StreamInfo(extension=suffix, filename=filename))
    except UnsupportedDocument:
        raise
    except Exception as exc:  # the libraries raise many types for corrupt or encrypted files
        raise UnsupportedDocument(f"Couldn't read {filename}: {exc.__class__.__name__}") from exc
    return _tidy(result.markdown)


def _tidy(text: str) -> str:
    """What markitdown's MarkItDown does to every converter's output: no trailing spaces on lines, at most one blank
    line in a row."""
    text = "\n".join(line.rstrip() for line in re.split(r"\r?\n", text))
    return re.sub(r"\n{3,}", "\n\n", text)


# -- .xlsx, with openpyxl ----------------------------------------------------------------------------------------

_SHEET_VIEW_START_TAG = re.compile(rb"<sheetView(?=[\s/>])[^>]*>")
_SHOW_ZEROES_ATTRIBUTE = re.compile(rb"(?<=[\s])showZeroes(\s*=)")


def _repair_show_zeroes(data: bytes) -> bytes:
    """Some spreadsheet apps write `showZeroes` where the format says `showZeros`, and openpyxl refuses the
    file; rename it in each worksheet (as markitdown does)."""
    repaired = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(data)) as source, zipfile.ZipFile(repaired, "w", zipfile.ZIP_DEFLATED) as target:
        for item in source.infolist():
            content = source.read(item.filename)
            if item.filename.startswith("xl/worksheets/") and item.filename.endswith(".xml") and b"showZeroes" in content:
                content = _SHEET_VIEW_START_TAG.sub(
                    lambda match: _SHOW_ZEROES_ATTRIBUTE.sub(rb"showZeros\1", match.group(0)), content)
            target.writestr(item, content)
    return repaired.getvalue()


def _cell(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, dt.datetime):
        text = value.date().isoformat() if value.time() == dt.time() else value.isoformat(sep=" ")
    elif isinstance(value, dt.date | dt.time):
        text = value.isoformat()
    elif isinstance(value, float) and value.is_integer():
        text = str(int(value))
    else:
        text = str(value)
    return text.replace("|", "\\|").replace("\r\n", " ").replace("\n", " ").strip()


def xlsx_to_markdown(data: bytes) -> str:
    """Each worksheet as `## <name>` and a Markdown table, its first row the header; formulas as their saved values.
    Empty trailing rows and columns are left out."""
    try:
        return _xlsx_sheets(data)
    except TypeError as exc:  # openpyxl reads sheets lazily, so a bad attribute shows up while reading rows
        if "showZeroes" not in str(exc):
            raise
        return _xlsx_sheets(_repair_show_zeroes(data))


def _xlsx_sheets(data: bytes) -> str:
    from openpyxl import load_workbook

    workbook = load_workbook(io.BytesIO(data), read_only=True, data_only=True)
    sheets = []
    try:
        for sheet in workbook.worksheets:
            rows = [[_cell(value) for value in row] for row in sheet.iter_rows(values_only=True)]
            rows = [row for row in rows if any(row)]
            width = max((max((i + 1 for i, v in enumerate(row) if v), default=0) for row in rows), default=0)
            part = f"## {sheet.title}\n"
            if width:
                rows = [(row + [""] * width)[:width] for row in rows]
                lines = [rows[0], ["---"] * width, *rows[1:]]
                part += "\n".join("| " + " | ".join(row) + " |" for row in lines) + "\n"
            sheets.append(part)
    finally:
        workbook.close()
    return "\n".join(sheets).strip()


def ingest_doc(config: ProjectConfig, src_path: str) -> str:
    """Copy src_path into docs/originals/ and write a normalized .md counterpart
    into docs/normalized/. Returns the normalized path, relative to .dotrix/.
    """
    src = Path(src_path)
    if not src.exists():
        raise FileNotFoundError(src_path)

    docs_dir = Path(config.dotrix_dir) / "docs"
    originals_dir = docs_dir / "originals"
    normalized_dir = docs_dir / "normalized"
    originals_dir.mkdir(parents=True, exist_ok=True)
    normalized_dir.mkdir(parents=True, exist_ok=True)

    shutil.copy2(src, originals_dir / src.name)

    normalized_path = normalized_dir / f"{src.stem}.md"
    normalized_path.write_text(to_markdown(src.name, src.read_bytes()))

    rel = normalized_path.relative_to(config.dotrix_dir)
    with open(docs_dir / "manifest.md", "a") as f:
        f.write(f"- `{src.name}` -> `{rel}`\n")

    return str(rel)

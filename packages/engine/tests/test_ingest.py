import io
import subprocess
import sys
import zipfile
from pathlib import Path

import pytest

from dotrix_engine.ingest import SUPPORTED_EXTENSIONS, UnsupportedDocument, to_markdown


def _docx(text: str) -> bytes:
    """A minimal valid .docx, built by hand (python-docx isn't a dependency)."""
    ns = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
    document = (
        f'<w:document xmlns:w="{ns}"><w:body>'
        '<w:p><w:pPr><w:pStyle w:val="Heading1"/></w:pPr><w:r><w:t>Scheduled delivery</w:t></w:r></w:p>'
        f"<w:p><w:r><w:t>{text}</w:t></w:r></w:p>"
        "</w:body></w:document>"
    )
    content_types = (
        '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
        '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
        '<Default Extension="xml" ContentType="application/xml"/>'
        '<Override PartName="/word/document.xml" '
        'ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>'
        "</Types>"
    )
    rels = (
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        '<Relationship Id="rId1" Target="word/document.xml" '
        'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument"/>'
        "</Relationships>"
    )
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("[Content_Types].xml", content_types)
        z.writestr("_rels/.rels", rels)
        z.writestr("word/document.xml", document)
    return buf.getvalue()


def _xlsx() -> bytes:
    from openpyxl import Workbook

    wb = Workbook()
    ws = wb.active
    ws.append(["Hub", "State"])
    ws.append(["Ikeja", "Lagos"])
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def test_plain_text_passes_through() -> None:
    assert to_markdown("notes.md", b"# Notes\nhello") == "# Notes\nhello"


def test_docx_is_converted() -> None:
    md = to_markdown("spec.docx", _docx("Merchants can book a delivery slot."))
    assert "Scheduled delivery" in md and "delivery slot" in md


def test_xlsx_is_converted() -> None:
    md = to_markdown("hubs.xlsx", _xlsx())
    assert "Ikeja" in md and "Lagos" in md


def test_unsupported_format() -> None:
    with pytest.raises(UnsupportedDocument):
        to_markdown("run.exe", b"MZ")



# -- every format against its expected Markdown -------------------------------------------------------------------
# tests/fixtures/documents holds one small file per format and what it should become. All but .xlsx and .xml are what
# markitdown 0.1.8 itself produced, so the vendored converters must match them exactly; .xlsx is read with openpyxl
# (12 not 12.0, an empty cell not NaN), and .xml now passes through as text (markitdown kept only its text nodes).

FIXTURES = Path(__file__).parent / "fixtures" / "documents"


@pytest.mark.parametrize("name", sorted(p.name for p in FIXTURES.iterdir() if not p.name.endswith(".expected.md")))
def test_each_format_becomes_its_expected_markdown(name: str) -> None:
    expected = (FIXTURES / f"{name}.expected.md").read_text()
    assert to_markdown(name, (FIXTURES / name).read_bytes()) == expected


def test_old_excel_is_refused_with_a_way_forward() -> None:
    with pytest.raises(UnsupportedDocument, match=r"save it as \.xlsx"):
        to_markdown("hubs.xls", b"\xd0\xcf\x11\xe0")
    assert ".xls" not in SUPPORTED_EXTENSIONS


def test_a_corrupt_document_is_reported_not_raised_raw() -> None:
    with pytest.raises(UnsupportedDocument, match="Couldn't read broken.docx"):
        to_markdown("broken.docx", b"not a zip")


def test_a_workbook_with_the_misspelled_show_zeroes_still_converts() -> None:
    data = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(_xlsx())) as source, zipfile.ZipFile(data, "w") as target:
        for item in source.infolist():
            content = source.read(item.filename)
            if item.filename.startswith("xl/worksheets/"):
                content = content.replace(b"<sheetView ", b'<sheetView showZeroes="0" ')
            target.writestr(item, content)
    assert "Ikeja" in to_markdown("hubs.xlsx", data.getvalue())


def test_importing_ingest_loads_no_converter() -> None:
    """The API imports this module but never converts: no PDF, Office or HTML library may load with it."""
    code = ("import sys, dotrix_engine.ingest; "
            "print(sorted(m for m in ('pdfminer', 'pdfplumber', 'mammoth', 'pptx', 'openpyxl', 'bs4', 'markdownify', "
            "'lxml', 'magika', 'pandas', 'onnxruntime') if m in sys.modules))")
    out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=True).stdout.strip()
    assert out == "[]"

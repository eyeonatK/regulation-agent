from __future__ import annotations

from pathlib import Path

import pytest

from app.core.exceptions import ValidationFailed
from app.rag.local_parsers import (HANDLERS, parse_docx, parse_html, parse_hwpx, parse_local, parse_pdf,
                                   parse_pptx, parse_text, parse_xlsx)

ROOT = Path(__file__).resolve().parents[2]
DOCX = ROOT / "uploads" / "DOC-HR-014_v2.0.docx"
PDF = ROOT / "uploads" / "DOC-HR-002_v3.1.pdf"
BROKEN = ROOT / "test_files" / "upload_broken_DOC-HR-030.docx"
HWPX = ROOT / "test_files" / "sample_DOC-HR-014_v2.0.hwpx"
PPTX = ROOT / "test_files" / "sample_notice.pptx"
XLSX = ROOT / "test_files" / "sample_table.xlsx"


def test_parse_docx_keeps_tables_in_body_order() -> None:
    doc = parse_docx(DOCX)

    assert len(doc.blocks) == 233
    assert doc.table_count == 7
    kinds = [block.kind for block in doc.blocks]
    assert kinds.count("표") == 7
    assert kinds[-1] == "조항"
    assert all(block.text.startswith("| ") for block in doc.blocks if block.kind == "표")


def test_parse_pdf_reads_one_block_per_page() -> None:
    doc = parse_pdf(PDF)

    assert len(doc.blocks) == 8
    assert doc.page_count == 8
    assert doc.table_count == 0
    assert [block.locator for block in doc.blocks[:2]] == ["p.1", "p.2"]


def test_parse_local_blocks_document_without_text(tmp_path: Path) -> None:
    from pypdf import PdfWriter

    blank = tmp_path / "blank.pdf"
    writer = PdfWriter()
    writer.add_blank_page(width=595, height=842)
    with blank.open("wb") as f:
        writer.write(f)

    assert parse_pdf(blank).blocks == []
    with pytest.raises(ValidationFailed):
        parse_local(blank)


def test_parse_local_rejects_unsupported_format(tmp_path: Path) -> None:
    hwp = tmp_path / "출장규정.hwp"
    hwp.write_bytes(b"")

    with pytest.raises(ValidationFailed) as caught:
        parse_local(hwp)
    assert "HWPX 또는 PDF" in caught.value.message


def test_parse_local_returns_none_for_broken_file() -> None:
    assert parse_local(BROKEN) is None


def test_parse_hwpx_matches_docx() -> None:
    a, b = parse_hwpx(HWPX), parse_docx(DOCX)
    assert (len(a.blocks), a.table_count) == (len(b.blocks), b.table_count) == (233, 7)


def test_parse_pptx_reads_notes() -> None:
    doc = parse_pptx(PPTX)
    assert [b.locator for b in doc.blocks] == ["슬라이드 1"]
    assert "[발표자 노트]" in doc.blocks[0].text


def test_parse_xlsx_one_table_per_sheet() -> None:
    doc = parse_xlsx(XLSX)
    assert doc.table_count == 1
    assert doc.blocks[0].kind == "표" and doc.blocks[0].text.startswith("| 부서 |")


def test_parse_text_and_html(tmp_path: Path) -> None:
    md = tmp_path / "a.md"
    md.write_text("첫 단락\n\n둘째 단락\n", encoding="utf-8")
    assert [b.text for b in parse_text(md).blocks] == ["첫 단락", "둘째 단락"]
    html = tmp_path / "a.html"
    html.write_text("<script>x()</script><p>본문</p><table><tr><td>칸</td></tr></table>", encoding="utf-8")
    doc = parse_html(html)
    assert [b.kind for b in doc.blocks] == ["조항", "표"] and doc.blocks[0].text == "본문"


def test_handlers_know_all_formats() -> None:
    assert set(HANDLERS) == {".docx", ".pdf", ".hwpx", ".xlsx", ".pptx", ".txt", ".md", ".html", ".htm"}

from __future__ import annotations

from pathlib import Path

import pytest

from app.core.config import get_settings
from app.core.exceptions import ExternalServiceError, ValidationFailed
from app.integrations import upstage
from app.integrations.ports import ParsedBlock, ParsedDoc, ParserPort
from app.rag import parser

ROOT = Path(__file__).resolve().parents[2]
PDF = ROOT / "uploads" / "DOC-HR-002_v3.1.pdf"

PAYLOAD = {"elements": [
    {"category": "heading1", "page": 1, "content": {"markdown": "# 국내출장 규정"}},
    {"category": "header", "page": 1, "content": {"markdown": "머리글 — 버린다"}},
    {"category": "paragraph", "page": 2, "content": {"markdown": "제12조(숙박비) 1박 70,000원"}},
    {"category": "table", "page": 3, "content": {"markdown": "| 직급 | 일비 |\n|---|---|\n| 과장 | 30,000 |"}},
]}


@pytest.fixture
def with_key(monkeypatch):
    monkeypatch.setenv("UPSTAGE_API_KEY", "up_test_key")
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


def test_key_switches_upstage_on(monkeypatch, with_key) -> None:
    assert parser.upstage_enabled() is True
    monkeypatch.setenv("UPSTAGE_API_KEY", "")
    get_settings.cache_clear()
    assert parser.upstage_enabled() is False


def test_payload_becomes_parsed_doc() -> None:
    doc = upstage._to_doc(PDF, PAYLOAD)
    assert [(b.kind, b.locator) for b in doc.blocks] == [("조항", "p.1"), ("조항", "p.2"), ("표", "표1 · p.3")]
    assert doc.page_count == 3 and doc.table_count == 1
    assert isinstance(upstage.UpstageParser(), ParserPort)


def test_parse_uses_upstage_when_key_set(monkeypatch, with_key) -> None:
    monkeypatch.setattr(upstage, "_post", lambda p: PAYLOAD)
    doc = parser.parse(PDF)
    assert doc.table_count == 1 and doc.blocks[-1].kind == "표"


def test_parse_falls_back_to_local_on_failure(monkeypatch, with_key) -> None:
    def boom(p):
        raise ExternalServiceError("Upstage 문서 파싱 실패: 401", detail=upstage._explain(401))
    monkeypatch.setattr(upstage, "_post", boom)
    doc = parser.parse(PDF)
    assert doc.page_count == 8


def test_local_only_formats_skip_upstage(monkeypatch, with_key, tmp_path) -> None:
    monkeypatch.setattr(upstage, "_post", lambda p: pytest.fail("Upstage 를 부르면 안 됩니다"))
    md = tmp_path / "a.md"
    md.write_text("단락", encoding="utf-8")
    assert parser.parse(md).blocks[0].text == "단락"


def test_scanned_pdf_passes_check_only_with_ocr(monkeypatch, tmp_path) -> None:
    from pypdf import PdfWriter

    blank = tmp_path / "scan.pdf"
    writer = PdfWriter()
    writer.add_blank_page(width=595, height=842)
    with blank.open("wb") as f:
        writer.write(f)

    with pytest.raises(ValidationFailed):
        parser.check_parse(blank)
    monkeypatch.setenv("UPSTAGE_API_KEY", "up_test_key")
    get_settings.cache_clear()
    parser.check_parse(blank)
    monkeypatch.setattr(upstage, "_post", lambda p: {"elements": [
        {"category": "paragraph", "page": 1, "content": {"markdown": "OCR 로 읽은 글자"}}]})
    assert parser.parse(blank).blocks == [ParsedBlock("조항", "p.1", "OCR 로 읽은 글자")]
    get_settings.cache_clear()


def test_missing_key_is_clear_error(monkeypatch) -> None:
    get_settings.cache_clear()
    with pytest.raises(ExternalServiceError):
        upstage._headers()
    get_settings.cache_clear()
    assert isinstance(ParsedDoc(blocks=[], page_count=0, table_count=0), ParsedDoc)


def test_real_payload_keeps_one_chunk_per_article() -> None:
    import json
    import re

    from app.rag.chunker import chunk

    payload = json.loads((ROOT / "test_files" / "upstage_DOC-FI-009_v1.4.json").read_text(encoding="utf-8"))
    drafts = chunk(upstage._to_doc(ROOT / "test_files" / "upload_ok_DOC-FI-009.docx", payload))
    locators = [d.locator for d in drafts]
    assert "제2장 제9조(사용 한도)" in locators and "부칙 제1조(시행일)" in locators
    assert sum(1 for x in locators if "조(" in x) == 15
    assert not any(re.search(r"제\s+\d", x) for x in locators)
    assert not any(d.text.lstrip().startswith(("#", "- ")) for d in drafts)
    assert "1회 결제 한도는 1,000,000원" in next(d.text for d in drafts if "제9조" in d.locator)

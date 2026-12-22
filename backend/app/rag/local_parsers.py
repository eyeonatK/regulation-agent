from __future__ import annotations

from pathlib import Path

from app.core.exceptions import ValidationFailed
from app.core.logging import get_logger
from app.integrations.ports import ParsedBlock, ParsedDoc

log = get_logger(__name__)


class EmptyDocument(ValidationFailed):
    pass

def parse_pdf(path: Path) -> ParsedDoc:
    from pypdf import PdfReader

    reader = PdfReader(str(path))
    blocks: list[ParsedBlock] = []

    for page_no, page in enumerate(reader.pages, 1):
        text = (page.extract_text() or "").strip()
        if not text:
            log.info("텍스트 없음 (스캔본으로 보임): %s p.%d", path.name, page_no)
            continue
        blocks.append(ParsedBlock("조항", f"p.{page_no}", text))

    return ParsedDoc(blocks=blocks, page_count=len(reader.pages), table_count=0)


def parse_docx(path: Path) -> ParsedDoc:
    from docx import Document
    from docx.table import Table
    from docx.text.paragraph import Paragraph

    doc = Document(str(path))
    blocks: list[ParsedBlock] = []
    tables = 0

    body = doc.element.body
    for child in body.iterchildren():
        tag = child.tag.split("}")[-1]
        if tag == "p":
            text = Paragraph(child, doc).text.strip()
            if text:
                blocks.append(ParsedBlock("조항", f"{path.stem}", text))
        elif tag == "tbl":
            table = Table(child, doc)
            rows = [[cell.text.strip() for cell in row.cells] for row in table.rows]
            if not rows:
                continue
            tables += 1
            blocks.append(
                ParsedBlock("표", f"표{tables}", _table_to_markdown(rows[0], rows[1:]))
            )

    return ParsedDoc(blocks=blocks, page_count=1, table_count=tables)


def _table_to_markdown(headers: list[str], rows: list[list[str]]) -> str:
    head = "| " + " | ".join(headers) + " |"
    sep = "|" + "---|" * len(headers)
    body = ["| " + " | ".join(str(c) for c in r) + " |" for r in rows]
    return "\n".join([head, sep, *body])


def parse_hwpx(path: Path) -> ParsedDoc:
    import re
    import zipfile
    from xml.etree import ElementTree as ET

    ns_p = "{http://www.hancom.co.kr/hwpml/2011/paragraph}"
    blocks: list[ParsedBlock] = []
    tables = 0

    with zipfile.ZipFile(path) as zf:
        sections = sorted(n for n in zf.namelist()
                          if re.match(r"Contents/section\d+\.xml$", n))
        for name in sections:
            root = ET.fromstring(zf.read(name))

            for para in root.findall(f"{ns_p}p"):
                table_el = para.find(f".//{ns_p}tbl")
                if table_el is not None:
                    tables += 1
                    rows: list[list[str]] = []
                    for tr in table_el.findall(f"{ns_p}tr"):
                        cells = []
                        for tc in tr.findall(f"{ns_p}tc"):
                            cells.append("".join(
                                t.text or "" for t in tc.iter(f"{ns_p}t")
                            ).strip())
                        rows.append(cells)
                    if rows:
                        blocks.append(ParsedBlock(
                            "표", f"표{tables}", _table_to_markdown(rows[0], rows[1:])
                        ))
                    continue
                text = "".join(t.text or "" for t in para.iter(f"{ns_p}t")).strip()
                if text:
                    blocks.append(ParsedBlock("조항", path.stem, text))

    return ParsedDoc(blocks=blocks, page_count=1, table_count=tables)


def parse_xlsx(path: Path) -> ParsedDoc:
    from openpyxl import load_workbook

    wb = load_workbook(str(path), data_only=True)
    blocks: list[ParsedBlock] = []

    for ws in wb.worksheets:
        rows = [["" if c is None else str(c) for c in row]
                for row in ws.iter_rows(values_only=True)
                if any(c is not None for c in row)]
        if not rows:
            continue
        blocks.append(
            ParsedBlock("표", ws.title, _table_to_markdown(rows[0], rows[1:]))
        )

    return ParsedDoc(
        blocks=blocks, page_count=len(wb.worksheets), table_count=len(blocks)
    )


def parse_pptx(path: Path) -> ParsedDoc:
    from pptx import Presentation

    prs = Presentation(str(path))
    blocks: list[ParsedBlock] = []

    for page_no, slide in enumerate(prs.slides, 1):
        lines = [shape.text.strip() for shape in slide.shapes
                 if shape.has_text_frame and shape.text.strip()]
        if slide.has_notes_slide:
            note = slide.notes_slide.notes_text_frame.text.strip()
            if note:
                lines.append(f"[발표자 노트] {note}")
        if lines:
            blocks.append(ParsedBlock("조항", f"슬라이드 {page_no}", "\n".join(lines)))

    return ParsedDoc(blocks=blocks, page_count=len(prs.slides), table_count=0)


def parse_text(path: Path) -> ParsedDoc:
    text = path.read_text(encoding="utf-8", errors="replace")
    blocks = [ParsedBlock("조항", f"{i + 1}단락", part.strip())
              for i, part in enumerate(text.split("\n\n")) if part.strip()]
    return ParsedDoc(blocks=blocks, page_count=1, table_count=0)


def parse_html(path: Path) -> ParsedDoc:
    import re

    raw = path.read_text(encoding="utf-8", errors="replace")
    raw = re.sub(r"<(script|style)[^>]*>.*?</\1>", " ", raw, flags=re.S | re.I)
    tables = re.findall(r"<table.*?</table>", raw, flags=re.S | re.I)
    body = re.sub(r"<table.*?</table>", " ", raw, flags=re.S | re.I)
    body = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", body)).strip()

    blocks = [ParsedBlock("조항", "본문", body)] if body else []
    for i, table in enumerate(tables, 1):
        cleaned = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", table)).strip()
        blocks.append(ParsedBlock("표", f"표{i}", cleaned))
    return ParsedDoc(blocks=blocks, page_count=1, table_count=len(tables))


_CONVERT_HINT = {
    ".hwp": "한글에서 열고 [다른 이름으로 저장] → HWPX 또는 PDF 로 내보내세요",
    ".doc": "Word 에서 열고 .docx 로 저장하세요",
    ".ppt": "PowerPoint 에서 열고 .pptx 로 저장하세요",
    ".xls": "Excel 에서 열고 .xlsx 로 저장하세요",
    ".hwt": "한글 서식 파일입니다. 내용이 든 .hwpx 문서를 넣으세요",
    ".zip": "압축을 풀고 안의 문서를 한 건씩 넣으세요",
}

HANDLERS = {
    ".docx": parse_docx,
    ".pdf": parse_pdf,
    ".hwpx": parse_hwpx,
    ".xlsx": parse_xlsx,
    ".pptx": parse_pptx,
    ".txt": parse_text,
    ".md": parse_text,
    ".html": parse_html,
    ".htm": parse_html,
}

FORMAT_NAMES = "DOCX · PDF · HWPX · XLSX · PPTX · TXT · MD · HTML"


def parse_local(path: str | Path) -> ParsedDoc | None:
    p = Path(path)
    ext = p.suffix.lower()

    handler = HANDLERS.get(ext)
    if handler is None:
        if ext in _CONVERT_HINT:
            raise ValidationFailed(f"읽을 수 없는 형식입니다: {ext}. {_CONVERT_HINT[ext]}")
        raise ValidationFailed(f"지원하지 않는 형식입니다: {ext or '(확장자 없음)'}. "
                               f"받는 형식: {FORMAT_NAMES}")

    try:
        doc = handler(p)
    except Exception as exc:
        log.warning("로컬 파싱 실패 (%s): %s", p.name, exc)
        return None

    if not doc.blocks:
        raise EmptyDocument(
            "문서에서 글자를 찾지 못했습니다. 스캔본(이미지) PDF 는 글자가 들어 있는 PDF 나 DOCX 로 바꿔 올리거나, "
            ".env 에 UPSTAGE_API_KEY 를 넣어 OCR 로 읽게 하세요."
        )

    return doc

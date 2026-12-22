from __future__ import annotations

import re
from pathlib import Path

from app.core.config import get_settings
from app.core.exceptions import ExternalServiceError
from app.core.logging import get_logger
from app.integrations.ports import ParsedBlock, ParsedDoc

log = get_logger(__name__)

TIMEOUT = 180.0

_HINTS = {
    401: "API 키가 잘못되었거나(오타·Bearer 누락) 차단된 키입니다. "
         "console.upstage.ai/api-keys 에서 확인하세요.",
    403: "크레딧이 부족합니다. console.upstage.ai → Billing 에서 확인하세요.",
    413: "파일이 너무 큽니다. 동기 요청에는 쪽 수·용량 상한이 있습니다.",
    415: "지원하지 않는 파일 형식입니다.",
    422: "파일이 손상되었거나 열 수 없습니다.",
    429: "요청이 너무 잦습니다. Tier 0 은 초당 1건입니다. 잠시 후 다시 시도하세요.",
}

_TEXT = {"paragraph", "heading1", "heading2", "heading3",
         "list", "index", "caption", "equation", "code", "footnote"}
_SKIP = {"header", "footer", "figure"}


_MD_HEAD = re.compile(r"^[ \t]*#{1,6}[ \t]+", re.M)
_MD_LIST = re.compile(r"^[ \t]*[-*+][ \t]+", re.M)
_REF = re.compile(r"(제|별표|별지)[ \t]+(\d+)")
_REF_UNIT = re.compile(r"(제\d+)[ \t]+(조|장|절|항|호)")
_NUM_UNIT = re.compile(r"(\d)[ \t]+(?=[가-힣])")


def _tidy(text: str, *, table: bool = False) -> str:
    if not table:
        text = _MD_HEAD.sub("", text)
        text = _MD_LIST.sub("", text)
        text = text.replace("**", "")
    text = _REF.sub(r"\1\2", text)
    text = _REF_UNIT.sub(r"\1\2", text)
    return _NUM_UNIT.sub(r"\1", text)


def _headers() -> dict:
    key = get_settings().upstage_api_key
    if key is None:
        raise ExternalServiceError("UPSTAGE_API_KEY 가 비어 있습니다")
    return {"Authorization": f"Bearer {key.get_secret_value()}"}


def _explain(status: int | None) -> str:
    return _HINTS.get(status, "")


class UpstageParser:
    name = "upstage"

    def parse(self, path: str) -> ParsedDoc:
        p = Path(path)
        if not p.exists():
            raise ExternalServiceError(f"파일을 찾을 수 없습니다: {path}")
        return _to_doc(p, _post(p))


def _post(p: Path) -> dict:
    import httpx

    settings = get_settings()
    url = f"{settings.upstage_base_url.rstrip('/')}/document-digitization"
    try:
        with httpx.Client(timeout=TIMEOUT) as client, p.open("rb") as fh:
            resp = client.post(
                url,
                headers=_headers(),
                files={"document": (p.name, fh)},
                data={
                    "model": settings.upstage_parse_model,
                    "ocr": settings.upstage_parse_ocr,
                    "output_formats": "['markdown']",
                    "coordinates": "false",
                },
            )
            resp.raise_for_status()
    except httpx.HTTPError as exc:
        status = getattr(getattr(exc, "response", None), "status_code", None)
        raise ExternalServiceError(f"Upstage 문서 파싱 실패: {exc}",
                                   detail=_explain(status)) from exc
    return resp.json()


def _to_doc(p: Path, payload: dict) -> ParsedDoc:
    blocks: list[ParsedBlock] = []
    tables = 0
    pages = 0

    for el in payload.get("elements", []):
        category = el.get("category", "")
        page = int(el.get("page", 0) or 0)
        pages = max(pages, page)
        text = (el.get("content") or {}).get("markdown", "").strip()
        if not text or category in _SKIP:
            continue
        if category in ("table", "chart"):
            tables += 1
            blocks.append(ParsedBlock("표", f"표{tables} · p.{page}", _tidy(text, table=True)))
        elif category in _TEXT:
            blocks.append(ParsedBlock("조항", f"p.{page}", _tidy(text)))

    log.info("상용 파싱 완료: %s · 블록 %d · 표 %d", p.name, len(blocks), tables)
    return ParsedDoc(blocks=blocks, page_count=pages, table_count=tables)

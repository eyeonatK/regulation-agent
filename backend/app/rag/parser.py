from __future__ import annotations

from pathlib import Path

from app.core.config import get_settings
from app.core.exceptions import AgentError
from app.core.logging import get_logger
from app.integrations.ports import ParsedDoc
from app.rag.local_parsers import FORMAT_NAMES, HANDLERS, EmptyDocument, parse_local

log = get_logger(__name__)

SUPPORTED_EXTS = frozenset(HANDLERS)
__all__ = ["FORMAT_NAMES", "SUPPORTED_EXTS", "check_parse", "parse", "upstage_enabled"]

UPSTAGE_EXTS = frozenset({".pdf", ".docx", ".pptx", ".xlsx"})


def upstage_enabled() -> bool:
    key = get_settings().upstage_api_key
    return key is not None and bool(key.get_secret_value().strip())


def parse(path: str | Path, *, use_upstage: bool | None = None) -> ParsedDoc | None:
    p = Path(path)
    if use_upstage is None:
        use_upstage = upstage_enabled()
    if use_upstage and p.suffix.lower() in UPSTAGE_EXTS:
        from app.integrations.upstage import UpstageParser

        try:
            doc = UpstageParser().parse(str(p))
            if doc.blocks:
                return doc
            log.warning("상용 파서가 글자를 찾지 못해 로컬 파서로 읽습니다: %s", p.name)
        except AgentError as exc:
            log.warning("상용 파서 실패 → 로컬 파서로 읽습니다 (%s): %s %s", p.name, exc.message, exc.detail or "")
    return parse_local(p)


def check_parse(path: str | Path) -> None:
    from app.core.exceptions import ValidationFailed

    p = Path(path)
    try:
        parsed = parse_local(p)
    except EmptyDocument:
        if upstage_enabled() and p.suffix.lower() in UPSTAGE_EXTS:
            return
        raise
    if parsed is None:
        raise ValidationFailed("파일을 읽지 못했습니다. 손상되었거나 암호가 걸린 파일인지 확인하세요.")

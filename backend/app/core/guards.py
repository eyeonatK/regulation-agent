from __future__ import annotations

from app.core.config import get_settings
from app.core.exceptions import GuardTripped, RateLimited

MIN_QUESTION_LEN = 2

RESERVED_MARKERS = ("## 사용자", "## 근거 문서", "## 질문", "[근거 ")

ALLOWED_MODELS = {"claude-haiku-4-5"}


def check_question(text: str) -> str:
    settings = get_settings()
    q = (text or "").strip()
    if len(q) < MIN_QUESTION_LEN:
        raise GuardTripped("질문이 비어 있거나 너무 짧습니다")
    if len(q) > settings.max_input_chars:
        raise GuardTripped(
            f"질문이 너무 깁니다 ({len(q)}자). "
            f"{settings.max_input_chars}자 이내로 줄여주세요"
        )
    if any(marker in q for marker in RESERVED_MARKERS):
        raise GuardTripped("질문에 쓸 수 없는 머리글이 들어 있습니다")
    return q


def check_model(model: str) -> str:
    if model not in ALLOWED_MODELS:
        raise GuardTripped(f"허용되지 않은 모델입니다: {model}")
    return model


def check_daily_limit(used_today: int) -> None:
    settings = get_settings()
    if used_today >= settings.daily_call_limit:
        raise RateLimited(
            f"오늘 호출 한도({settings.daily_call_limit}회)를 모두 사용했습니다"
        )

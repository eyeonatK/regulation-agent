from __future__ import annotations

import re

from app.agent.patterns import route_after_search

FIX_WORDS: dict[str, str] = {
    "호텔비": "숙박비",
    "호텔": "숙박",
    "모텔": "숙박",
    "밥값": "식비",
    "식대": "식비",
    "기차표": "교통비",
    "비행기표": "항공 교통비",
    "택시비": "교통비",
    "출장 경비": "출장 여비",
    "출장비": "출장 여비",
}

MAX_FIXES = 2


REQUEST_TAIL = re.compile(
    r"\s*(?:초안\s*)?(?:을|를)?\s*(?:(?:Slack|slack|슬랙|메일|메시지)\s*(?:으로|로)\s*)?"
    r"(?:(?:우리\s*)?(?:팀장|팀|채널)(?:에게|에|한테)?\s*)?"
    r"(?:작성해|작성|만들어|만들|써|보내|전송해|공유해)\s*(?:줘요?|주세요|줄래요?|주십시오|달라)?[\s.!?]*$")
DRAFT_WORD = re.compile(r"\s*초안(?:을|를)?(?=\s|$)")


def fixed_query(text: str) -> str:
    for old, new in FIX_WORDS.items():
        text = text.replace(old, new)
    text = REQUEST_TAIL.sub("", text)
    return DRAFT_WORD.sub("", text).strip()


def fix_question(state: dict) -> dict:
    before = state.get("query") or state["question"]
    after = fixed_query(before)
    note = {"name": f"근거 부족 → 질문 고쳐 다시 검색 · 「{before}」 → 「{after}」", "state": "ok"}
    return {"query": after, "fixes": state.get("fixes", 0) + 1, "notes": [note]}


def route_with_fixes(state: dict) -> str:
    if route_after_search(state) == "found":
        return "found"
    current = state.get("query") or state["question"]
    if state.get("fixes", 0) < MAX_FIXES and fixed_query(current) != current:
        return "fix"
    return "insufficient"

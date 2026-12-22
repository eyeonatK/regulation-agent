from __future__ import annotations

MAX_TURNS = 4

DRAFT_WORDS = ("신청서", "초안")


def wants_draft(question: str) -> bool:
    return any(w in question for w in DRAFT_WORDS)


def pick_worker(state: dict) -> str:
    if state.get("turns", 0) >= MAX_TURNS:
        return "finish"
    if "sources" not in state:
        return "search"
    if not state.get("passed"):
        return "finish"
    if not state.get("answered"):
        return "agent" if state.get("tools") else "answer"
    if state.get("tools") and wants_draft(state["question"]) and not state.get("draft"):
        return "draft"
    return "finish"

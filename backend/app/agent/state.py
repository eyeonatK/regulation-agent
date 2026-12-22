from __future__ import annotations

import operator
from typing import Annotated, TypedDict


class SearchState(TypedDict, total=False):
    question: str
    user: dict
    query: str
    fixes: int
    sources: list[dict]
    passed: bool
    steps: list[dict]
    notes: Annotated[list[dict], operator.add]
    versions: dict


class ChatState(SearchState, total=False):
    tools: bool
    next: str
    turns: int
    answered: bool
    out: dict
    draft: dict
    approval: dict


class ApprovalState(TypedDict, total=False):
    text: str
    decision: dict
    result: dict
    rewrites: int

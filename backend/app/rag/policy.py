from __future__ import annotations

from dataclasses import dataclass

from app.models.org import CLEARANCE

CURRENT = "현행"


@dataclass
class SearchPolicy:
    current_only: bool = True
    allow_past_on_request: bool = True
    respect_clearance: bool = True
    threshold: float = 0.60


DEFAULT = SearchPolicy()


def wants_past_version(question: str) -> bool:
    q = (question or "").replace(" ", "")
    hints = ("예전", "이전버전", "과거버전", "개정전", "구버전", "예전규정")
    return any(hint in q for hint in hints) or "v1." in q


def version_allowed(version_status: str, *, policy: SearchPolicy, question: str) -> bool:
    if not policy.current_only:
        return True
    if version_status == CURRENT:
        return True
    return policy.allow_past_on_request and wants_past_version(question)


def clearance_allowed(user_clearance: str, doc_level: str, *, policy: SearchPolicy) -> bool:
    if not policy.respect_clearance:
        return True
    return CLEARANCE.get(user_clearance, 1) >= CLEARANCE.get(doc_level, 1)


def filter_candidates(rows: list[dict], *, user: dict, question: str,
                      policy: SearchPolicy = DEFAULT) -> tuple[list[dict], list[str]]:
    kept: list[dict] = []
    reasons: list[str] = []
    for row in rows:
        if not version_allowed(row.get("version_status", CURRENT),
                               policy=policy, question=question):
            reasons.append(f"{row['title']} {row['version']} — 만료 버전")
            continue
        if not clearance_allowed(user.get("clearance", "일반"),
                                 row.get("security_level", "일반"), policy=policy):
            reasons.append(f"{row['title']} — 보안등급({row.get('security_level')}) 차단")
            continue
        kept.append(row)
    return kept, reasons

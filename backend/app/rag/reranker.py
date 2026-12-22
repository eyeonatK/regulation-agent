from __future__ import annotations

import re

from app.core.config import get_settings

_TOKEN = re.compile(r"[가-힣A-Za-z0-9]+")


def _tokens(text: str) -> set[str]:
    return {t for t in _TOKEN.findall(text or "") if len(t) > 1}


def score(query: str, text: str) -> float:
    q, d = _tokens(query), _tokens(text)
    if not q or not d:
        return 0.0
    return len(q & d) / len(q)


def _simple(query: str, pool: list[dict], vector_weight: float) -> None:
    for c in pool:
        lexical = score(query, c.get("text", ""))
        bonus = 0.03 if c.get("kind") == "표" else 0.0
        c["rerank_score"] = round(
            vector_weight * c.get("score", 0.0) + (1 - vector_weight) * lexical + bonus, 4
        )
        c["rerank_by"] = "simple"


def _with_heading(c: dict) -> str:
    head = " · ".join(x for x in (c.get("title", ""), c.get("locator", "")) if x)
    return f"{head}\n{c.get('text', '')}" if head else c.get("text", "")


def _cross_encoder(query: str, pool: list[dict]) -> None:
    from app.integrations.factory import get_cross_encoder

    scores = get_cross_encoder().score_pairs(query, [_with_heading(c) for c in pool])
    for c, s in zip(pool, scores, strict=True):
        c["rerank_score"] = s
        c["rerank_by"] = "cross_encoder"


def rerank(query: str, candidates: list[dict], top_n: int = 3,
           *, vector_weight: float = 0.7, by: str | None = None) -> list[dict]:
    method = by or get_settings().reranker
    if method == "cross_encoder":
        pool = candidates[: get_settings().rerank_candidates]
        _cross_encoder(query, pool)
    else:
        pool = candidates
        _simple(query, pool, vector_weight)
    ranked = sorted(pool, key=lambda c: c["rerank_score"], reverse=True)
    return ranked[:top_n]


def judge_gate(rows: list[dict]) -> tuple[float, float, bool]:
    settings = get_settings()
    if any(r.get("rerank_by") == "cross_encoder" for r in rows):
        best = max((float(r.get("rerank_score", 0.0)) for r in rows), default=0.0)
        threshold = settings.rerank_threshold
    else:
        best = max((float(r.get("score", 0.0)) for r in rows), default=0.0)
        threshold = settings.retrieval_threshold
    return best, threshold, best >= threshold

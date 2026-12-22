from __future__ import annotations

import time

from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.logging import get_logger
from app.integrations.factory import get_embedder
from app.integrations.ports import RetrievalResult
from app.rag import policy as pol
from app.rag import store
from app.rag.reranker import judge_gate, rerank

log = get_logger(__name__)

SYNONYMS = {
    "출장비": "여비 일비 숙박비 식비",
    "여비": "출장비 일비 숙박비",
    "숙박": "숙박비 호텔 1박",
    "교통": "교통비 KTX 항공",
    "기준": "규정 상한 지급 기준표",
    "신청서": "신청 양식 서식",
}


def expand_queries(question: str, n: int = 3) -> list[str]:
    q = (question or "").strip()
    out = [q]
    extra = " ".join(v for k, v in SYNONYMS.items() if k in q)
    if extra:
        out.append(f"{q} {extra}")
    core = " ".join(t for t in q.split() if len(t) > 1)[:120]
    if core and core != q:
        out.append(core)
    return out[:n]


def _shorten(text: str, limit: int = 220) -> str:
    text = " ".join((text or "").split())
    return text if len(text) <= limit else text[: limit - 1] + "…"


def source_dict(row: dict) -> dict:
    return {**row, "score": round(float(row.get("score", 0.0)), 2),
            "quote": _shorten(row.get("text", ""))}


class LiveRetriever:
    name = "live"

    def search(self, *, question: str, user: dict, session: Session,
               hybrid: bool = True, rerank_on: bool = True,
               reranker: str | None = None) -> RetrievalResult:
        settings = get_settings()
        steps: list[dict] = []
        t0 = time.perf_counter()

        queries = expand_queries(question, settings.multi_query_n)
        steps.append({"name": f"질의 재작성 · Multi-Query {len(queries)}건 생성",
                      "state": "ok", "time": f"{time.perf_counter() - t0:.1f}s"})

        embedder = get_embedder()
        t1 = time.perf_counter()
        seen: dict[int, dict] = {}
        question_vec: list[float] = []
        for one in queries:
            vec = embedder.embed_query(one)
            question_vec = question_vec or vec
            for row in store.vector_search(session, vec, limit=settings.retrieval_top_k):
                seen.setdefault(row["chunk_id"], row)
        vector_rows = sorted(seen.values(), key=lambda r: r["score"], reverse=True)

        keyword_rows = store.keyword_search(
            session, question, limit=settings.retrieval_top_k) if hybrid else []
        candidates = store.fuse(vector_rows, keyword_rows) if hybrid else vector_rows
        sims = store.vector_scores(session, question_vec, [c["chunk_id"] for c in candidates])
        for c in candidates:
            c["score"] = sims.get(c["chunk_id"], 0.0)
        steps.append({
            "name": f"벡터 + 키워드 하이브리드 검색 · 벡터 {len(vector_rows)}건 · "
                    f"키워드 {len(keyword_rows)}건 → 후보 {len(candidates)}건",
            "state": "ok" if keyword_rows else "no",
            "time": f"{time.perf_counter() - t1:.1f}s"})

        t2 = time.perf_counter()
        kept, blocked = pol.filter_candidates(candidates, user=user, question=question)
        if blocked:
            log.info("정책으로 제외: %s", " / ".join(blocked[:5]))

        top = (rerank(question, kept, top_n=settings.rerank_top_n, by=reranker)
               if rerank_on else kept[: settings.rerank_top_n])
        how = {"simple": "(간이)", "cross_encoder": "(크로스 인코더)"}.get(
            top[0].get("rerank_by", "") if top else "", "")
        steps.append({"name": f"후보 {len(kept)}건 → 리랭킹{how} 상위 {len(top)}건",
                      "state": "ok" if top else "no",
                      "time": f"{time.perf_counter() - t2:.1f}s"})

        sources = [source_dict(r) for r in top]
        best, threshold, passed = judge_gate(sources)
        steps.append({"name": f"유사도 임계값 검증 · 기준 {threshold:.2f} / 최고 {best:.2f}",
                      "state": "ok" if passed else "no"})

        expired = [b.split(" — ")[0] for b in blocked if "만료" in b]
        note = (f"{expired[0]} 은(는) 만료된 판이라 검색에서 제외했습니다. "
                "과거 판을 보시려면 질문에 「개정 전」처럼 적어 주세요.") if expired else None

        return RetrievalResult(sources=sources, steps=steps, best_score=best,
                               passed=passed, version_note=note, threshold=threshold)

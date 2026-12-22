from __future__ import annotations

import sys
from pathlib import Path

import pytest
from pydantic import ValidationError
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.base import EMBED_DIM
from app.models.document import Chunk, DocumentVersion
from app.rag import policy, store
from app.rag.reranker import rerank
from app.rag.retriever import expand_queries
from app.schemas.chat import AnswerSource
from app.services import chat_service

FAKE = [0.1] * EMBED_DIM


class _Draft:
    def __init__(self, kind: str, locator: str, text: str) -> None:
        self.kind, self.locator, self.text = kind, locator, text


def _first_version(session: Session) -> DocumentVersion:
    return session.execute(select(DocumentVersion).limit(1)).scalars().first()


def test_embed_dim_matches_chunk_column() -> None:
    assert EMBED_DIM == 1024
    assert Chunk.__table__.c.embedding.type.dim == EMBED_DIM
    assert Chunk.__table__.c.embedding.nullable is True


def test_save_chunks_replaces_old_rows(db_session: Session) -> None:
    version = _first_version(db_session)
    first = [_Draft("조항", "제1조", "가"), _Draft("조항", "제2조", "나")]
    store.save_chunks(db_session, version, first, [FAKE, FAKE])
    db_session.flush()
    db_session.expire(version)

    second = [_Draft("표", "별표1", "다")]
    store.save_chunks(db_session, version, second, [FAKE])
    db_session.flush()

    rows = db_session.execute(
        select(func.count()).select_from(Chunk).where(Chunk.version_id == version.id)
    ).scalar_one()
    assert rows == 1
    assert version.chunk_count == 1


def test_vector_search_orders_by_distance(pg_session: Session) -> None:
    version = _first_version(pg_session)
    near = [1.0] + [0.0] * (EMBED_DIM - 1)
    far = [0.0] * (EMBED_DIM - 1) + [1.0]
    drafts = [_Draft("조항", "제1조", "가까운 것"), _Draft("조항", "제2조", "먼 것")]
    store.save_chunks(pg_session, version, drafts, [near, far])
    pg_session.flush()

    rows = store.vector_search(pg_session, near, limit=2)
    assert rows[0]["locator"] == "제1조"
    assert rows[0]["score"] > rows[1]["score"]
    assert len(rows[0]) == 11
    assert store.vector_search(pg_session, far, limit=1)[0]["locator"] == "제2조"

def _row(title: str, version: str, status: str, level: str) -> dict:
    return {"title": title, "version": version,
            "version_status": status, "security_level": level}


def test_policy_drops_expired_version() -> None:
    rows = [_row("여비 규정", "v2.0", "현행", "일반"),
            _row("여비 규정", "v1.1", "만료", "일반")]
    kept, reasons = policy.filter_candidates(rows, user={"clearance": "일반"},
                                             question="숙박비는 얼마인가요?")
    assert [r["version"] for r in kept] == ["v2.0"]
    assert reasons == ["여비 규정 v1.1 — 만료 버전"]


def test_policy_keeps_past_version_when_asked() -> None:
    rows = [_row("여비 규정", "v1.1", "만료", "일반")]
    kept, reasons = policy.filter_candidates(rows, user={"clearance": "일반"},
                                             question="개정 전 교통비 정산 방식은?")
    assert len(kept) == 1
    assert reasons == []


def test_policy_blocks_by_clearance() -> None:
    rows = [_row("정보보안 지침", "v2.2", "현행", "대외비"),
            _row("복무 규정", "v3.1", "현행", "일반")]
    kept, reasons = policy.filter_candidates(rows, user={"clearance": "일반"},
                                             question="비밀번호 규칙이 어떻게 되나요?")
    assert [r["title"] for r in kept] == ["복무 규정"]
    assert reasons == ["정보보안 지침 — 보안등급(대외비) 차단"]


def _load_run_eval():
    sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "evals"))
    try:
        import run_eval
    except Exception as exc:
        pytest.skip(f"evals/run_eval.py 를 부를 수 없습니다: {exc}")
    return run_eval


def test_judge_scores_unanswerable_by_absence() -> None:
    run_eval = _load_run_eval()
    item = {"id": "G25", "unanswerable": True}
    assert run_eval.judge(item, [])[0] is True
    assert run_eval.judge(item, [{"score": 0.9}])[0] is False


def _cand(chunk_id: int, score: float, kind: str, text: str) -> dict:
    return {"chunk_id": chunk_id, "score": score, "kind": kind, "text": text}


def test_expand_queries_respects_upper_bound() -> None:
    q = "출장비 기준이 어떻게 되나요?"
    assert expand_queries(q, 3)[0] == q
    assert len(expand_queries(q, 3)) <= 3
    assert len(expand_queries(q, 1)) == 1
    assert expand_queries("복무 규정", 3) == ["복무 규정"]


def test_fuse_drops_duplicate_chunk_ids() -> None:
    vector_rows = [_cand(1, 0.71, "조항", "가"), _cand(2, 0.66, "조항", "나")]
    keyword_rows = [_cand(2, 0.90, "조항", "나"), _cand(3, 0.40, "표", "다")]
    merged = store.fuse(vector_rows, keyword_rows)
    ids = [r["chunk_id"] for r in merged]
    assert sorted(ids) == [1, 2, 3]
    assert len(ids) == len(set(ids))
    assert ids[0] == 2
    assert all("_rrf" not in r for r in merged)


def test_fuse_keeps_vector_score() -> None:
    vector_rows = [_cand(1, 0.71, "조항", "가"), _cand(2, 0.66, "조항", "나")]
    keyword_rows = [_cand(2, 1.00, "조항", "나"), _cand(3, 0.80, "표", "다")]
    merged = {r["chunk_id"]: r for r in store.fuse(vector_rows, keyword_rows)}
    assert merged[2]["score"] == 0.66
    assert merged[2]["keyword_score"] == 1.00
    assert merged[3]["score"] == 0.0
    assert merged[1]["keyword_score"] == 0.0


def test_rerank_orders_by_rerank_score() -> None:
    question = "1~2급 숙박비 상한"
    candidates = [_cand(1, 0.71, "조항", "적용 범위"),
                  _cand(2, 0.66, "조항", "숙박비 상한"),
                  _cand(3, 0.64, "표", "1~2급 숙박비 상한 100,000")]
    top = rerank(question, candidates, top_n=2, by="simple")
    assert len(top) == 2
    scores = [c["rerank_score"] for c in top]
    assert scores == sorted(scores, reverse=True)
    assert {c["chunk_id"]: c["score"] for c in top} == {3: 0.64, 2: 0.66}
    assert all(c["rerank_by"] == "simple" for c in top)


def test_below_threshold_sets_enough_evidence_false() -> None:
    out = chat_service._fallback("RUN-0001", attempts=1)
    assert out.enough_evidence is False
    assert out.sources == []
    assert out.fallback_used is True


def test_answer_source_checks_doc_id_format() -> None:
    for doc_id in ["DOC-HR-014", "DOC-FI-009", "DOC-HR-030"]:
        got = AnswerSource(doc_id=doc_id, title="제목", version="v1.0", locator="제1조", score=0.7)
        assert got.doc_id == doc_id
    for bad in ["HR-014", "DOC-hr-014", "문서1"]:
        with pytest.raises(ValidationError):
            AnswerSource(doc_id=bad, title="제목", version="v1.0", locator="제1조", score=0.7)

from __future__ import annotations

import pytest

from app.core.config import get_settings
from app.core.exceptions import ExternalServiceError
from app.integrations import factory
from app.rag.reranker import judge_gate, rerank


def _cand(chunk_id: int, score: float, text: str) -> dict:
    return {"chunk_id": chunk_id, "score": score, "kind": "조항", "text": text}


class _FakeCrossEncoder:
    name = "cross_encoder"

    def __init__(self) -> None:
        self.seen = 0

    def score_pairs(self, query: str, texts: list[str]) -> list[float]:
        self.seen = len(texts)
        return [0.9 if "정답" in t else 0.1 for t in texts]


def _use_settings(monkeypatch, **env: str) -> None:
    for key, value in env.items():
        monkeypatch.setenv(key, value)
    get_settings.cache_clear()


def test_cross_encoder_switch_and_candidate_cap(monkeypatch) -> None:
    fake = _FakeCrossEncoder()
    monkeypatch.setattr(factory, "get_cross_encoder", lambda: fake)
    _use_settings(monkeypatch, RERANKER="cross_encoder", RERANK_CANDIDATES="4")
    rows = [_cand(i, round(0.70 - i / 100, 2), f"조각 {i}") for i in range(10)]
    rows[2]["text"] = "정답 조각"
    rows[7]["text"] = "정답 조각"
    top = rerank("질문", rows, top_n=3)
    assert fake.seen == 4
    assert top[0]["chunk_id"] == 2 and top[0]["rerank_by"] == "cross_encoder"
    assert 7 not in [c["chunk_id"] for c in top]
    assert top[0]["score"] == 0.68


def test_judge_gate_picks_score_by_reranker(monkeypatch) -> None:
    fake = _FakeCrossEncoder()
    monkeypatch.setattr(factory, "get_cross_encoder", lambda: fake)
    _use_settings(monkeypatch, RETRIEVAL_THRESHOLD="0.6", RERANK_THRESHOLD="0.2")
    simple = rerank("질문", [_cand(1, 0.58, "정답 조항")], top_n=1, by="simple")
    assert judge_gate(simple) == (0.58, 0.6, False)
    cross = rerank("질문", [_cand(1, 0.58, "정답 조항")], top_n=1, by="cross_encoder")
    assert judge_gate(cross) == (0.9, 0.2, True)


def test_missing_reranker_model_is_loud(monkeypatch, tmp_path) -> None:
    _use_settings(monkeypatch, RERANKER="cross_encoder",
                  RERANK_MODEL_DIR=str(tmp_path / "없는폴더"))
    factory.get_cross_encoder.cache_clear()
    with pytest.raises(ExternalServiceError):
        rerank("질문", [_cand(1, 0.5, "조항")], top_n=1)
    factory.get_cross_encoder.cache_clear()


def test_cross_encoder_sees_title_and_locator(monkeypatch) -> None:
    seen: list[str] = []

    class _Spy(_FakeCrossEncoder):
        def score_pairs(self, query: str, texts: list[str]) -> list[float]:
            seen.extend(texts)
            return [0.5 for _ in texts]

    monkeypatch.setattr(factory, "get_cross_encoder", lambda: _Spy())
    _use_settings(monkeypatch, RERANKER="cross_encoder")
    row = {**_cand(1, 0.6, "① 다음 업소에서는 사용할 수 없다."),
           "title": "법인카드 사용 지침", "locator": "제2장 제7조(사용 제한)"}
    rerank("법인카드로 주류를 결제해도 되나요?", [row], top_n=1)
    assert seen == ["법인카드 사용 지침 · 제2장 제7조(사용 제한)\n① 다음 업소에서는 사용할 수 없다."]
    assert row["text"] == "① 다음 업소에서는 사용할 수 없다."

import pytest

from app.core.exceptions import PermissionDenied
from app.services import approval_service


def _saver():
    from langgraph.checkpoint.memory import InMemorySaver
    return InMemorySaver()


def _request(saver) -> dict:
    return approval_service.request_approval(text="부산 출장 승인 요청", requester_id=1, checkpointer=saver)


def test_approval_graph_needs_saver() -> None:
    from app.agent.graph import build_approval_graph
    with pytest.raises(ValueError):
        build_approval_graph(lambda s: s, lambda s: s, checkpointer=None)


def test_approve_records_then_resumes() -> None:
    saver = _saver()
    req = _request(saver)
    assert req["status"] == "대기중"
    assert approval_service.approve(req_id=req["req_id"], approver_id=2, checkpointer=saver)["status"] == "실패 · 전송 꺼짐"
    assert approval_service.events(req["req_id"]) == ["Slack 전송 요청 → 승인 대기", "승인", "전송 안 됨 · 전송 꺼짐"]
    with pytest.raises(PermissionDenied):
        approval_service.approve(req_id=req["req_id"], approver_id=2, checkpointer=saver)


def test_non_approver_is_stopped_before_graph() -> None:
    req = _request(_saver())
    with pytest.raises(PermissionDenied):
        approval_service.approve(req_id=req["req_id"], approver_id=1, checkpointer=None)
    assert approval_service.events(req["req_id"]) == ["Slack 전송 요청 → 승인 대기"]


def test_reject_rewrites_then_stops() -> None:
    from app.agent.graph import MAX_REWRITES
    saver = _saver()
    req = _request(saver)
    for _ in range(MAX_REWRITES):
        out = approval_service.reject(req_id=req["req_id"], approver_id=2, note="금액 확인", checkpointer=saver)
        assert out["status"] == "대기중" and out["text"].endswith("(사유 반영: 금액 확인)")
    out = approval_service.reject(req_id=req["req_id"], approver_id=2, note="금액 확인", checkpointer=saver)
    assert out["status"] == "반려됨"
    assert approval_service.events(req["req_id"]).count("재작성") == MAX_REWRITES

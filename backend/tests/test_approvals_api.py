import pytest

from app.api.v1.deps import get_checkpointer
from app.core.config import get_settings
from app.integrations import factory
from app.integrations.ports import SlackResult
from app.main import app
from app.services import approval_service

TEAM_LEADER = "2014-0088"
MEMBER = "2019-0412"


class _FakeSlack:
    def __init__(self) -> None:
        self.sent: list[dict] = []

    def post(self, *, channel: str, text: str) -> SlackResult:
        self.sent.append({"channel": channel, "text": text})
        return SlackResult(ok=True, channel="C0FAKECHANNEL", ts="1700000000.000100")


@pytest.fixture
def _fake_slack(monkeypatch) -> _FakeSlack:
    fake = _FakeSlack()
    monkeypatch.setattr(factory, "_live_slack", lambda: fake)
    monkeypatch.setenv("ALLOW_EXTERNAL_SEND", "true")
    get_settings.cache_clear()
    return fake


@pytest.fixture
def _saver():
    from langgraph.checkpoint.memory import InMemorySaver
    return InMemorySaver()


@pytest.fixture
def api(client, _saver):
    app.dependency_overrides[get_checkpointer] = lambda: _saver
    yield client
    app.dependency_overrides.clear()


def _waiting(saver, requester_id: int = 1) -> str:
    out = approval_service.request_approval(text="부산 출장 신청서 승인 요청",
                                            requester_id=requester_id, checkpointer=saver)
    return out["req_id"]


def test_list_shows_waiting(api, bearer, _saver) -> None:
    req_id = _waiting(_saver)
    res = api.get("/api/v1/approvals", headers=bearer(TEAM_LEADER))
    assert res.status_code == 200
    body = res.json()
    assert body["summary"]["waiting"] >= 1
    assert req_id in [item["req_id"] for item in body["items"]]


def test_approve_sends_once(api, bearer, _saver, _fake_slack) -> None:
    req_id = _waiting(_saver)
    res = api.post(f"/api/v1/approvals/{req_id}/approve", headers=bearer(TEAM_LEADER))
    assert res.status_code == 200
    assert res.json()["status"] == "승인·실행"
    assert len(_fake_slack.sent) == 1


def test_reject_sends_nothing(api, bearer, _saver, _fake_slack) -> None:
    req_id = _waiting(_saver)
    res = api.post(f"/api/v1/approvals/{req_id}/reject", json={"note": "금액 확인"},
                   headers=bearer(TEAM_LEADER))
    assert res.status_code == 200
    assert len(_fake_slack.sent) == 0


def test_no_permission_is_403(api, bearer, _saver, _fake_slack) -> None:
    req_id = _waiting(_saver)
    res = api.post(f"/api/v1/approvals/{req_id}/approve", headers=bearer(MEMBER))
    assert res.status_code == 403
    assert len(_fake_slack.sent) == 0


def test_double_click_is_403(api, bearer, _saver, _fake_slack) -> None:
    req_id = _waiting(_saver)
    first = api.post(f"/api/v1/approvals/{req_id}/approve", headers=bearer(TEAM_LEADER))
    assert first.status_code == 200
    again = api.post(f"/api/v1/approvals/{req_id}/approve", headers=bearer(TEAM_LEADER))
    assert again.status_code == 403
    assert again.json()["message"].startswith("이미 처리된 요청")
    assert len(_fake_slack.sent) == 1


def test_self_approve_is_403(api, bearer, _saver, _fake_slack) -> None:
    req_id = _waiting(_saver, requester_id=2)
    res = api.post(f"/api/v1/approvals/{req_id}/approve", headers=bearer(TEAM_LEADER))
    assert res.status_code == 403
    assert res.json()["message"] == "자기 요청은 자기가 승인할 수 없습니다"
    assert len(_fake_slack.sent) == 0


def test_reject_clears_decision(api, bearer, _saver, _fake_slack) -> None:
    from app.db.session import session_scope
    from app.models import ApprovalRequest

    req_id = _waiting(_saver)
    res = api.post(f"/api/v1/approvals/{req_id}/reject", json={"note": "금액 확인"},
                   headers=bearer(TEAM_LEADER))
    assert res.status_code == 200
    assert res.json()["status"] == "대기중"
    with session_scope() as s:
        row = s.get(ApprovalRequest, req_id)
        assert row.approver_id is None
        assert row.decided_at is None


def test_approve_logs_one_row(api, bearer, _saver, _fake_slack) -> None:
    from app.db.session import session_scope
    from app.models import SlackMessageLog

    req_id = _waiting(_saver)
    res = api.post(f"/api/v1/approvals/{req_id}/approve", headers=bearer(TEAM_LEADER))
    assert res.status_code == 200
    assert len(_fake_slack.sent) == 1
    with session_scope() as s:
        rows = list(s.query(SlackMessageLog).filter_by(approval_id=req_id))
        assert len(rows) == 1
        assert isinstance(rows[0].ts, str)
        assert rows[0].ts == "1700000000.000100"
        assert rows[0].channel == "C0FAKECHANNEL"
        assert rows[0].deleted_at is None


def test_reject_logs_nothing(api, bearer, _saver, _fake_slack) -> None:
    from app.db.session import session_scope
    from app.models import SlackMessageLog

    req_id = _waiting(_saver)
    res = api.post(f"/api/v1/approvals/{req_id}/reject", json={"note": "금액 확인"},
                   headers=bearer(TEAM_LEADER))
    assert res.status_code == 200
    assert len(_fake_slack.sent) == 0
    with session_scope() as s:
        assert s.query(SlackMessageLog).filter_by(approval_id=req_id).count() == 0


def test_double_click_logs_once(api, bearer, _saver, _fake_slack) -> None:
    from app.db.session import session_scope
    from app.models import SlackMessageLog

    req_id = _waiting(_saver)
    first = api.post(f"/api/v1/approvals/{req_id}/approve", headers=bearer(TEAM_LEADER))
    assert first.status_code == 200
    again = api.post(f"/api/v1/approvals/{req_id}/approve", headers=bearer(TEAM_LEADER))
    assert again.status_code == 403
    assert again.json()["message"].startswith("이미 처리된 요청")
    assert len(_fake_slack.sent) == 1
    with session_scope() as s:
        assert s.query(SlackMessageLog).filter_by(approval_id=req_id).count() == 1


def test_create_request_from_screen(api, bearer, _saver) -> None:
    res = api.post("/api/v1/approvals", json={"text": "[국내출장 신청서]\n출장지: 부산"}, headers=bearer(MEMBER))
    assert res.status_code == 201
    req_id = res.json()["req_id"]
    assert res.json()["status"] == "대기중"
    items = api.get("/api/v1/approvals", headers=bearer(TEAM_LEADER)).json()["items"]
    mine = next(i for i in items if i["req_id"] == req_id)
    assert mine["requester"] == "김민준"
    assert api.post("/api/v1/approvals", json={"text": "토큰 없음"}).status_code == 401

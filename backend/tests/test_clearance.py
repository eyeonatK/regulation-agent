from app.core.config import get_settings
from app.core.security import create_access_token
from app.schemas.chat import AskOut
from app.services import chat_service
from app.tools import registry

GENERAL = "2019-0412"
CLEARED = "2011-0003"


def _bearer(emp_no: str) -> dict:
    secret = get_settings().jwt_secret.get_secret_value()
    return {"Authorization": f"Bearer {create_access_token(emp_no, secret=secret, minutes=5)}"}


def test_list_hides_confidential_from_general_user(client) -> None:
    r = client.get("/api/v1/documents", params={"limit": 100}, headers=_bearer(GENERAL))
    assert r.status_code == 200
    rows = r.json()
    assert len(rows) == 5
    assert [row for row in rows if row["security_level"] == "대외비"] == []


def test_versions_tool_hides_like_missing() -> None:
    registry.load_all()
    tool = registry.get("get_document_versions")
    hidden = tool.run(doc_id="DOC-PU-007", user={"clearance": "일반"})
    missing = tool.run(doc_id="DOC-XX-000", user={"clearance": "일반"})
    assert set(hidden) == {"error"}
    assert hidden["error"].replace("DOC-PU-007", "") == missing["error"].replace("DOC-XX-000", "")


def test_versions_tool_shows_to_cleared_user() -> None:
    registry.load_all()
    out = registry.get("get_document_versions").run(doc_id="DOC-PU-007",
                                                    user={"clearance": "대외비"})
    assert "error" not in out
    assert out["title"] == "구매·계약 규정"
    assert [v["version"] for v in out["versions"]] == ["v4.0"]


def test_chat_api_passes_token_user_to_service(client, monkeypatch) -> None:
    seen: dict = {}

    def fake_ask(*, question: str, user: dict | None = None, **_) -> AskOut:
        seen["user"] = user
        return AskOut(answer="(가짜)", sources=[], enough_evidence=False,
                      run_id="RUN-0000", attempts=1, fallback_used=True)

    monkeypatch.setattr(chat_service, "ask", fake_ask)
    r = client.post("/api/v1/chat/messages",
                    json={"question": "수의계약 한도가 얼마인가요?"}, headers=_bearer(CLEARED))
    assert r.status_code == 200
    assert seen["user"]["clearance"] == "대외비"
    assert seen["user"]["name"] == "한서영"


def test_chat_api_tools_path_gets_token_user(client, monkeypatch) -> None:
    seen: dict = {}

    def fake_tools(*, question: str, user: dict, tools: bool = False, **_) -> AskOut:
        seen["user"] = user
        seen["tools"] = tools
        return AskOut(answer="(가짜)", sources=[], enough_evidence=False,
                      run_id="RUN-0000", attempts=1, fallback_used=False)

    monkeypatch.setattr(chat_service, "ask", fake_tools)
    r = client.post("/api/v1/chat/messages?tools=true",
                    json={"question": "출장 신청서 초안 써 줘"}, headers=_bearer(GENERAL))
    assert r.status_code == 200
    assert seen["user"]["name"] == "김민준"
    assert seen["user"]["clearance"] == "일반"
    assert seen["tools"] is True


def test_chat_api_requires_login(client) -> None:
    r = client.post("/api/v1/chat/messages", json={"question": "출장비 알려 줘"})
    assert r.status_code == 401


def test_document_detail_hidden_like_missing(client) -> None:
    for path in ("/api/v1/documents/DOC-PU-007", "/api/v1/documents/DOC-PU-007/versions"):
        r = client.get(path, headers=_bearer(GENERAL))
        assert r.status_code == 404
    assert client.get("/api/v1/documents/DOC-PU-007", headers=_bearer(CLEARED)).status_code == 200


def test_ops_is_admin_only(client) -> None:
    for path in ("/api/v1/ops/metrics", "/api/v1/ops/cost-daily", "/api/v1/ops/eval-runs"):
        assert client.get(path).status_code == 401
        assert client.get(path, headers=_bearer(GENERAL)).status_code == 403
        assert client.get(path, headers=_bearer(CLEARED)).status_code == 200

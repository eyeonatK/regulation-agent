from __future__ import annotations

import re

from app.tools import search_documents as sd


def test_schema_has_required_fields() -> None:
    for key in ("name", "input_schema", "description"):
        assert key in sd.SCHEMA, f"도구 정의에 {key} 가 없습니다"
    schema = sd.SCHEMA["input_schema"]
    assert schema["type"] == "object"
    assert schema["properties"].keys() == {"query"} and schema["required"] == ["query"]


def test_tool_name_matches_our_rule() -> None:
    assert re.fullmatch(r"[a-z0-9_]+", sd.NAME), f"도구 이름 규약 위반: {sd.NAME}"
    assert sd.SCHEMA["name"] == sd.NAME


def test_side_effect_is_declared() -> None:
    assert sd.SIDE_EFFECT in ("none", "internal", "external")
    assert sd.SIDE_EFFECT == "none"


from app.integrations.ports import RetrievalResult

_USER = {"name": "김민준", "dept": "인프라사업부 2팀", "clearance": "일반"}
_ROW = {"chunk_id": 1, "doc_id": "DOC-HR-014", "title": "국내출장 여비 규정", "kind": "조항",
        "dept_id": "HRGA", "security_level": "일반", "version": "v2.0", "locator": "제12조",
        "version_status": "현행", "text": "광역시 1박 7만원", "score": 0.81, "quote": "광역시 1박 7만원"}
_calls: list[dict] = []


class _StubRetriever:
    def search(self, *, question: str, user: dict, session, **kw) -> RetrievalResult:
        _calls.append({"question": question, "user": user})
        return RetrievalResult(sources=[_ROW], steps=[{"name": "대역"}],
                               best_score=0.81, passed=True)


def test_run_returns_six_keys(monkeypatch) -> None:
    monkeypatch.setattr("app.rag.retriever.LiveRetriever", _StubRetriever)
    out = sd.run(query="숙박비", user=_USER)
    assert sorted(out) == ["best_score", "passed", "sources", "steps", "threshold", "version_note"]
    assert sorted(out["sources"][0]) == sorted(sd.SOURCE_KEYS)
    assert "security_level" not in out["sources"][0]


def test_run_passes_the_query_through(monkeypatch) -> None:
    _calls.clear()
    monkeypatch.setattr("app.rag.retriever.LiveRetriever", _StubRetriever)
    sd.run(query="부산 출장 숙박비", user=_USER)
    assert len(_calls) == 1 and _calls[0]["question"] == "부산 출장 숙박비"


from app.tools import create_draft as cd

_DRAFT_USER = {"name": "김민준", "dept": "인프라사업부 2팀", "clearance": "일반"}


def test_draft_schema_has_required_fields() -> None:
    for key in ("name", "input_schema", "description"):
        assert key in cd.SCHEMA, f"도구 정의에 {key} 가 없습니다"
    schema = cd.SCHEMA["input_schema"]
    assert schema["required"] == ["doc_type", "fields"]
    assert schema["properties"]["doc_type"]["enum"] == list(cd.DOC_TYPES)


def test_draft_side_effect_is_internal() -> None:
    assert cd.SIDE_EFFECT in ("none", "internal", "external")
    assert cd.SIDE_EFFECT == "internal" and sd.SIDE_EFFECT == "none"


def test_tool_names_do_not_collide() -> None:
    names = [sd.NAME, cd.NAME]
    assert len(names) == len(set(names)), f"도구 이름이 겹칩니다: {names}"
    assert all(re.fullmatch(r"[a-z0-9_]+", n) for n in names)


def test_draft_writes_one_row_and_stringifies(db_session) -> None:
    from app.models import Draft, Run

    db_session.add(Run(id="RUN-T9001", user_id=1, question="q", mode="mock"))
    db_session.commit()
    out = cd.run(run_id="RUN-T9001", doc_type="국내출장 신청서",
                 fields={"출장지": "부산", "예상 여비": 424600}, user=_DRAFT_USER)
    assert sorted(out) == ["body", "doc_type", "fields"]
    assert out["fields"]["예상 여비"] == "424600"
    assert out["fields"]["성명 / 소속"] == "김민준 / 인프라사업부 2팀"
    rows = db_session.query(Draft).filter_by(run_id="RUN-T9001").all()
    assert len(rows) == 1 and rows[0].body.startswith("[국내출장 신청서]")


import pytest

from app.core.config import get_settings
from app.core.exceptions import ApprovalRequired, ExternalServiceError
from app.tools import registry


def test_registry_holds_three_tools_with_schema() -> None:
    registry.load_all()
    names = [t.name for t in registry.all_tools()]
    assert {"search_documents", "create_draft", "send_slack"} <= set(names)
    assert len(names) == len(set(names)), f"도구 이름이 겹칩니다: {names}"
    assert all(t.schema["name"] == t.name for t in registry.all_tools())


def test_external_tool_is_blocked() -> None:
    registry.load_all()
    with pytest.raises(ApprovalRequired):
        registry.get("send_slack").run(text="시험")
    assert registry.get("send_slack").reversible is False


def test_register_turns_string_into_enum() -> None:
    t = registry.Tool(name="t_external", description="시험", side_effect="external",
                      fn=lambda **kw: {}, schema={"name": "t_external"})
    try:
        registry.register(t)
        assert t.side_effect is registry.SideEffect.EXTERNAL
        with pytest.raises(ApprovalRequired):
            t.run()
    finally:
        registry._REGISTRY.pop("t_external", None)
    with pytest.raises(ValueError):
        registry.register(registry.Tool(name="t_typo", description="", side_effect="externel",
                                        fn=lambda **kw: {}, schema={}))


def test_slack_client_needs_token(monkeypatch) -> None:
    monkeypatch.setenv("SLACK_BOT_TOKEN", "")
    get_settings.cache_clear()
    from app.integrations.slack import SlackClient

    with pytest.raises(ExternalServiceError):
        SlackClient()
    get_settings.cache_clear()


def test_versions_tool_is_registered_as_none() -> None:
    registry.load_all()
    t = registry.get("get_document_versions")
    assert t.side_effect is registry.SideEffect.NONE
    assert t.schema["name"] == t.name
    assert t.schema["input_schema"]["required"] == ["doc_id"]


def test_versions_tool_reads_newest_first() -> None:
    registry.load_all()
    out = registry.get("get_document_versions").run(doc_id="DOC-HR-014")
    assert [v["version"] for v in out["versions"]] == ["v2.0", "v1.1"]
    assert out["versions"][1]["period"] == "2024-09-01 ~ 2025-06-30"
    assert "error" in registry.get("get_document_versions").run(doc_id="DOC-XX-999")

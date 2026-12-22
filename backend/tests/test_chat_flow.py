from __future__ import annotations

import json

import pytest

import app.integrations.factory as factory
from app.agent import question_fix, supervisor
from app.integrations.ports import LLMResult, RetrievalResult, ToolCall
from app.services import chat_service

USER = {"id": 1, "emp_no": "2019-0412", "name": "김민준", "dept": "인프라사업부 2팀", "clearance": "일반"}
SOURCE = {"doc_id": "DOC-HR-014", "title": "국내출장 여비 규정", "version": "v2.0",
          "locator": "제12조(숙박비) · p.6", "score": 0.9, "quote": "광역시 1박 70,000원",
          "text": "광역시 지역의 숙박비는 1박당 70,000원을 상한으로 한다."}
GOOD = json.dumps({"answer": "광역시는 1박 70,000원이 상한입니다.",
                   "sources": [{k: SOURCE[k] for k in ("doc_id", "title", "version", "locator", "score")}],
                   "enough_evidence": True}, ensure_ascii=False)


@pytest.fixture
def searched(monkeypatch):
    import app.rag.retriever as retriever_module

    queries: list[str] = []

    class _Stub:
        def search(self, *, question, user, session, **_):
            queries.append(question)
            ok = "숙박비" in question
            return RetrievalResult(sources=[SOURCE] if ok else [],
                                   steps=[{"name": f"대역 검색 · {question}", "state": "ok"}],
                                   best_score=0.9 if ok else 0.1, passed=ok, threshold=0.6)

    monkeypatch.setattr(retriever_module, "LiveRetriever", _Stub)
    return queries


class StubLLM:
    def __init__(self, answers=(GOOD,), turns=()):
        self.answers, self.turns = list(answers), list(turns)
        self.calls = self.tool_calls = 0

    def answer(self, *, question, contexts, user):
        self.calls += 1
        return LLMResult(text=self.answers[min(self.calls - 1, len(self.answers) - 1)], model="claude-haiku-4-5")

    def answer_with_tools(self, *, messages, tools, user):
        self.tool_calls += 1
        self.last_messages = messages
        calls = self.turns.pop(0) if self.turns else []
        blocks = [{"type": "tool_use", "id": c.id, "name": c.name, "input": c.args} for c in calls]
        return LLMResult(text="" if calls else "초안을 만들었습니다.", model="claude-haiku-4-5",
                         extras={"tool_calls": calls, "blocks": blocks})


def test_fix_question_rules() -> None:
    assert question_fix.fixed_query("호텔비 얼마야") == "숙박비 얼마야"
    st = {"question": "호텔비 얼마야", "passed": False}
    assert question_fix.route_with_fixes(st) == "fix"
    assert question_fix.route_with_fixes({"question": "화성 출장", "passed": False}) == "insufficient"
    assert question_fix.route_with_fixes({**st, "fixes": question_fix.MAX_FIXES}) == "insufficient"
    assert question_fix.route_with_fixes({**st, "passed": True}) == "found"


def test_fix_question_drops_request_words() -> None:
    assert question_fix.fixed_query("부산 2박 3일 출장 신청서 초안 작성해 줘") == "부산 2박 3일 출장 신청서"
    assert question_fix.fixed_query("출장 신청서 초안을 만들어 주세요.") == "출장 신청서"
    assert question_fix.fixed_query("부산 출장 숙박비 기준을 Slack 으로 팀에 보내 줘") == "부산 출장 숙박비 기준"
    assert question_fix.fixed_query("재택근무는 주 며칠까지 가능한가요?") == "재택근무는 주 며칠까지 가능한가요?"
    st = {"question": "부산 2박 3일 출장 신청서 초안 작성해 줘", "passed": False}
    assert question_fix.route_with_fixes(st) == "fix"

def test_insufficient_question_is_fixed_and_searched_again(monkeypatch, searched) -> None:
    stub = StubLLM()
    monkeypatch.setattr(factory, "get_llm", lambda: stub)
    out = chat_service.ask(question="부산 출장 호텔비 한도가 얼마인가요?", user=USER)

    assert searched == ["부산 출장 호텔비 한도가 얼마인가요?", "부산 출장 숙박비 한도가 얼마인가요?"]
    assert out.fallback_used is False and out.enough_evidence is True
    assert out.steps[0]["name"].startswith("근거 부족 → 질문 고쳐 다시 검색")
    assert any(s["name"].startswith("근거 문서 판 확인 · DOC-HR-014 v2.0(현행)") for s in out.steps)
    assert stub.calls == 1


def test_no_evidence_does_not_call_model(monkeypatch, searched) -> None:
    stub = StubLLM()
    monkeypatch.setattr(factory, "get_llm", lambda: stub)
    out = chat_service.ask(question="화성 출장 체류비는 얼마인가요?", user=USER)
    assert out.fallback_used is True and stub.calls == 0
    assert len(searched) == 1
    assert chat_service.get_run(run_id=out.run_id, user=USER)["status"] == "완료"


def test_supervisor_order() -> None:
    pick = supervisor.pick_worker
    q = "출장 신청서 초안 써 줘"
    assert pick({"question": q}) == "search"
    assert pick({"question": q, "sources": [], "passed": False}) == "finish"
    assert pick({"question": q, "sources": [SOURCE], "passed": True}) == "answer"
    assert pick({"question": q, "sources": [SOURCE], "passed": True, "tools": True}) == "agent"
    assert pick({"question": q, "sources": [SOURCE], "passed": True, "tools": True, "answered": True}) == "draft"
    assert pick({"question": q, "sources": [SOURCE], "passed": True, "tools": True, "answered": True,
                 "draft": {"body": "x"}}) == "finish"
    assert pick({"question": q, "turns": supervisor.MAX_TURNS}) == "finish"


def test_tools_mode_model_makes_draft(monkeypatch, searched) -> None:
    stub = StubLLM(turns=[[ToolCall(id="t1", name="create_draft",
                                    args={"doc_type": "국내출장 신청서", "fields": {"출장지": "부산", "숙박비": 70000}})]])
    monkeypatch.setattr(factory, "get_llm", lambda: stub)
    out = chat_service.ask(question="부산 출장 숙박비 기준으로 신청서 초안 써 줘", user=USER, tools=True)

    assert "[이미 찾은 근거]" in stub.last_messages[0]["content"]
    assert out.draft is not None and out.draft.fields["숙박비"] == "70000"
    assert out.sources[0].doc_id == "DOC-HR-014"
    assert chat_service.get_run(run_id=out.run_id, user=USER)["mode"] == "tools"


def test_tools_mode_draft_worker_fills_in(monkeypatch, searched) -> None:
    stub = StubLLM(turns=[])
    monkeypatch.setattr(factory, "get_llm", lambda: stub)
    out = chat_service.ask(question="부산 숙박비 기준으로 출장 신청서 초안", user=USER, tools=True)
    assert out.draft is not None
    assert out.draft.doc_type == "국내출장 신청서"
    assert "DOC-HR-014" in out.draft.fields["근거 문서"]


def test_send_slack_opens_approval_request(monkeypatch, searched) -> None:
    from contextlib import contextmanager

    from langgraph.checkpoint.memory import InMemorySaver

    import app.db.checkpoint as checkpoint
    from app.services import approval_service

    saver = InMemorySaver()

    @contextmanager
    def fake_open():
        yield saver

    monkeypatch.setattr(checkpoint, "open_checkpointer", fake_open)
    stub = StubLLM(turns=[[ToolCall(id="s1", name="send_slack", args={"text": "부산 출장 숙박비 상한 안내"})]])
    monkeypatch.setattr(factory, "get_llm", lambda: stub)
    out = chat_service.ask(question="부산 숙박비 기준을 Slack 으로 팀에 보내 줘", user=USER, tools=True)

    assert out.approval is not None and out.approval.status == "대기중"
    waiting = approval_service.list_waiting()
    assert [w["req_id"] for w in waiting] == [out.approval.req_id]


def test_run_api_owner_only(client, bearer, monkeypatch, searched) -> None:
    monkeypatch.setattr(factory, "get_llm", lambda: StubLLM())
    r = client.post("/api/v1/chat/messages", json={"question": "부산 숙박비 한도?"}, headers=bearer("2019-0412"))
    assert r.status_code == 200
    run_id = r.json()["run_id"]
    mine = client.get(f"/api/v1/chat/runs/{run_id}", headers=bearer("2019-0412"))
    assert mine.status_code == 200 and mine.json()["status"] == "완료"
    assert client.get(f"/api/v1/chat/runs/{run_id}", headers=bearer("2011-0003")).status_code == 200
    assert client.get(f"/api/v1/chat/runs/{run_id}", headers=bearer("2016-0231")).status_code == 404
    assert client.get("/api/v1/chat/runs/RUN-9999", headers=bearer("2019-0412")).status_code == 404

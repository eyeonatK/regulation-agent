from __future__ import annotations

import json
import time
from datetime import date, datetime, time as dtime

import app.integrations.factory as factory

from pydantic import ValidationError
from sqlalchemy import func, select

from app.agent.chain import build_result_chain
from app.agent.patterns import run_parallel
from app.agent.question_fix import MAX_FIXES, fix_question, route_with_fixes
from app.agent.supervisor import DRAFT_WORDS, MAX_TURNS, pick_worker, wants_draft
from app.core.exceptions import AgentError, ExternalServiceError, NotFound
from app.core.guards import check_daily_limit, check_question
from app.core.logging import get_logger
from app.db.session import session_scope
from app.models import Run, UsageLog
from app.schemas.chat import AnswerOut, AnswerSource, AskOut
from app.services.ids import next_run_id
from app.tools import registry

log = get_logger(__name__)

MAX_ATTEMPTS = 3

FALLBACK_ANSWER = "요청을 처리했지만 근거를 확인하지 못했습니다. 담당 부서에 문의해 주세요."

MAX_TOOL_TURNS = 4
TOOL_LIMIT_ANSWER = "(도구 호출 상한에 닿아 답을 마치지 못했습니다)"

MODEL_TOOLS = ("search_documents", "get_document_versions", "create_draft", "send_slack")

DRAFT_DOC_TYPE = "국내출장 신청서"


def _hint_from(errors: list[dict]) -> str:
    parts = []
    for err in errors:
        where = ".".join(str(x) for x in err.get("loc", ())) or "(최상위)"
        parts.append(f"{where}: {err.get('msg', '')}")
    return " / ".join(parts)


def _fallback(run_id: str, attempts: int) -> AskOut:
    return AskOut(
        answer=FALLBACK_ANSWER,
        sources=[],
        enough_evidence=False,
        run_id=run_id,
        attempts=attempts,
        fallback_used=True,
    )


def _record_usage(run_id: str, result) -> None:
    try:
        with session_scope() as session:
            session.add(
                UsageLog(
                    run_id=run_id,
                    model=result.model,
                    input_tok=result.input_tok,
                    cache_read_tok=result.cache_tok,
                    cache_write_tok=result.extras.get("cache_write_tok", 0),
                    output_tok=result.output_tok,
                    cost_krw=result.cost_krw,
                )
            )
    except Exception as exc:
        log.warning("사용 기록 실패 (무시하고 계속): %s", exc)


def _questions_today(user_id: int) -> int:
    start = datetime.combine(date.today(), dtime.min)
    with session_scope() as session:
        return session.scalar(
            select(func.count(Run.id)).where(Run.user_id == user_id, Run.created_at >= start)
        ) or 0


def _open_run(question: str, user: dict, *, tools: bool) -> str:
    check_daily_limit(_questions_today(user["id"]))
    with session_scope() as session:
        run_id = next_run_id(session)
        session.add(Run(id=run_id, user_id=user["id"], question=question,
                        status="진행중", mode="tools" if tools else "chat"))
    return run_id


def _close_run(run_id: str, out: AskOut, started: float) -> None:
    with session_scope() as session:
        run = session.get(Run, run_id)
        run.answer = out.answer
        run.status = "완료"
        run.latency_ms = int((time.perf_counter() - started) * 1000)
        run.sources = [s.model_dump() for s in out.sources]


def _fail_run(run_id: str, started: float, exc: Exception) -> None:
    try:
        with session_scope() as session:
            run = session.get(Run, run_id)
            run.status = "실패"
            run.answer = f"(오류) {getattr(exc, 'message', exc)}"[:500]
            run.latency_ms = int((time.perf_counter() - started) * 1000)
    except Exception as err:
        log.warning("실행 기록을 실패로 닫지 못했습니다: %s", err)


def _who(user: dict) -> dict:
    return {"name": user.get("name"), "dept": user.get("dept"), "clearance": user["clearance"]}


def _to_sources(rows: list[dict]) -> list[AnswerSource]:
    out, seen = [], set()
    for s in rows:
        key = (s.get("doc_id"), s.get("locator"))
        if key in seen:
            continue
        seen.add(key)
        try:
            out.append(AnswerSource(**{k: s.get(k) for k in ("doc_id", "title", "version", "locator")},
                                    score=float(s.get("score") or 0.0)))
        except ValidationError:
            log.warning("근거를 스키마로 만들지 못해 건너뜁니다: %s", s.get("doc_id"))
    return out


def _search_step(state: dict) -> dict:
    from app.rag.retriever import LiveRetriever

    q = state.get("query") or state["question"]
    with session_scope() as session:
        found = LiveRetriever().search(question=q, user=state["user"], session=session)
    log.info("검색: 「%s」 근거 %d건 · 최고 %.2f · 기준 %.2f",
             q[:40], len(found.sources), found.best_score, found.threshold)
    return {"sources": found.sources, "passed": found.passed, "steps": found.steps}


def _found_step(state: dict) -> dict:
    registry.load_all()
    tool = registry.get("get_document_versions")
    ids = sorted({s["doc_id"] for s in state["sources"]})
    return {"versions": run_parallel({d: (tool.run, {"doc_id": d, "user": state["user"]}) for d in ids})}


def _insufficient_step(state: dict) -> dict:
    return {"versions": {}}


def _version_note(sources: list[dict], versions: dict) -> dict | None:
    parts = []
    for doc_id in sorted({s["doc_id"] for s in sources}):
        info = versions.get(doc_id) or {}
        used = {s["version"] for s in sources if s["doc_id"] == doc_id}
        status = {v["version"]: v["status"] for v in info.get("versions", [])}
        if not status:
            continue
        parts.append(" · ".join(f"{doc_id} {v}({status.get(v, '?')})" for v in sorted(used)))
    if not parts:
        return None
    return {"name": "근거 문서 판 확인 · " + " / ".join(parts), "state": "ok"}


def _search_worker(state: dict) -> dict:
    from langgraph.types import RetryPolicy

    from app.agent.graph import build_search_graph

    retry = RetryPolicy(max_attempts=MAX_ATTEMPTS, retry_on=ExternalServiceError)
    graph = build_search_graph(_search_step, fix_question,
                               {"found": _found_step, "insufficient": _insufficient_step},
                               route_with_fixes, search_retry=retry)
    res = graph.invoke({"question": state["question"], "user": state["user"]},
                       config={"recursion_limit": 2 * MAX_FIXES + 3})
    return {k: res[k] for k in ("sources", "passed", "steps", "query", "fixes", "notes", "versions") if k in res}


def _answer(state: dict, *, llm, run_id: str) -> dict:
    from app.integrations.langfuse_client import score
    from app.integrations.llm_claude import _extract_json

    q = state["question"]
    allowed = {s["doc_id"] for s in state["sources"]}
    chain = build_result_chain(llm, contexts=state["sources"], user=state["user"]).with_retry(stop_after_attempt=2)

    hint = ""
    for attempt in range(1, MAX_ATTEMPTS + 1):
        prompt = q if not hint else f"{q}\n\n[직전 응답의 문제] {hint}\n출력 형식을 지켜 다시 답해 주세요."
        result = chain.invoke({"question": prompt})
        _record_usage(run_id, result)
        try:
            data = _extract_json(result.text)
            AnswerOut.model_validate(data)
        except ValidationError as exc:
            hint = _hint_from(exc.errors(include_url=False))
            log.warning("스키마 위반 %d/%d회 : %s", attempt, MAX_ATTEMPTS, hint)
            continue
        invented = sorted({s["doc_id"] for s in data.get("sources", [])} - allowed)
        if invented:
            hint = f"근거 블록에 없는 문서 번호를 인용했습니다: {', '.join(invented)}. 근거 블록의 doc_id 만 쓰세요"
            log.warning("없는 근거 인용 %d/%d회 : %s", attempt, MAX_ATTEMPTS, invented)
            continue
        out = AnswerOut.model_validate(data).model_dump()
        return {"answered": True, "out": {**out, "attempts": attempt, "fallback_used": False}}

    log.warning("스키마 검증에 %d회 모두 실패하여 폴백으로 응답합니다 (run_id=%s)", MAX_ATTEMPTS, run_id)
    score(run_id, "schema_ok", 0.0)
    fb = _fallback(run_id, MAX_ATTEMPTS)
    return {"answered": True, "out": fb.model_dump(include={"answer", "sources", "enough_evidence",
                                                             "attempts", "fallback_used"})}


def _request_approval(*, text: str, user: dict, run_id: str) -> dict:
    from app.db.checkpoint import open_checkpointer
    from app.services import approval_service

    try:
        with open_checkpointer() as cp:
            return approval_service.request_approval(text=text, requester_id=user["id"],
                                                     checkpointer=cp, run_id=run_id)
    except AgentError as exc:
        return {"error": exc.message}
    except Exception as exc:
        log.warning("승인 요청을 만들지 못했습니다: %s", exc)
        return {"error": "승인 요청을 만들지 못했습니다. 잠시 뒤 다시 시도해 주세요."}


def _context_block(sources: list[dict]) -> str:
    lines = ["[이미 찾은 근거]"]
    for s in sources:
        text = (s.get("text") or s.get("quote") or "").strip().replace("\n", " ")
        lines.append(f"- {s['doc_id']} {s.get('title', '')} {s.get('version', '')} · {s.get('locator', '')}: {text[:600]}")
    return "\n".join(lines)


def _agent(state: dict, *, llm, run_id: str, user: dict) -> dict:
    who = state["user"]
    registry.load_all()
    tools = {name: registry.get(name) for name in MODEL_TOOLS}
    schemas = [t.schema for t in tools.values()]
    ours = {"search_documents": {"user": who},
            "get_document_versions": {"user": who},
            "create_draft": {"user": who, "run_id": run_id}}

    content = f"{state['question']}\n\n{_context_block(state['sources'])}"
    if wants_draft(state["question"]):
        content += f"\n\n(요청에 「{'」·「'.join(DRAFT_WORDS)}」이 있습니다. create_draft 도구로 「{DRAFT_DOC_TYPE}」 초안을 만들어 주세요.)"
    messages: list[dict] = [{"role": "user", "content": content}]
    sources = state["sources"]
    made: dict | None = None
    approval: dict | None = None
    text = TOOL_LIMIT_ANSWER

    for turn in range(1, MAX_TOOL_TURNS + 1):
        result = llm.answer_with_tools(messages=messages, tools=schemas, user=who)
        _record_usage(run_id, result)
        calls = result.extras.get("tool_calls") or []
        if not calls:
            text = result.text
            break
        messages.append({"role": "assistant", "content": result.extras["blocks"]})
        blocks = []
        for c in calls:
            if c.name == "send_slack":
                out = _request_approval(text=str(c.args.get("text", "")), user=user, run_id=run_id)
                if "req_id" in out:
                    approval = out
            elif c.name in tools:
                out = tools[c.name].run(**c.args, **ours.get(c.name, {}))
            else:
                out = {"error": f"모르는 도구: {c.name}"}
            if c.name == "create_draft" and "body" in out:
                made = out
            elif c.name == "search_documents" and out.get("passed"):
                sources = out["sources"]
            blocks.append({"type": "tool_result", "tool_use_id": c.id,
                           "content": json.dumps(out, ensure_ascii=False, default=str)})
        messages.append({"role": "user", "content": blocks})
    else:
        log.warning("도구 호출 상한 %d회에 닿았습니다 (run_id=%s)", MAX_TOOL_TURNS, run_id)

    changed: dict = {"answered": True,
                     "out": {"answer": text, "sources": [s.model_dump() for s in _to_sources(sources)],
                             "enough_evidence": True, "attempts": turn, "fallback_used": False}}
    if made:
        changed["draft"] = made
    if approval:
        changed["approval"] = approval
    return changed


def _draft(state: dict, *, run_id: str) -> dict:
    registry.load_all()
    docs = ", ".join(f"{s.doc_id} {s.version} · {s.locator}" for s in _to_sources(state["sources"]))
    made = registry.get("create_draft").run(run_id=run_id, doc_type=DRAFT_DOC_TYPE,
                                            fields={"요청 내용": state["question"], "근거 문서": docs,
                                                    "출장지 · 기간 · 목적": "(확인 필요)"},
                                            user=state["user"])
    return {"draft": made}


def _assemble(state: dict, run_id: str) -> AskOut:
    steps = list(state.get("notes", [])) + list(state.get("steps", []))
    note = _version_note(state.get("sources", []), state.get("versions", {})) if state.get("passed") else None
    if note:
        steps.append(note)

    if not state.get("answered"):
        base = _fallback(run_id, attempts=1).model_dump(
            include={"answer", "sources", "enough_evidence", "attempts", "fallback_used"})
    else:
        base = state["out"]
    draft = state.get("draft")
    return AskOut(**base, run_id=run_id, steps=steps,
                  draft=draft if draft and "body" in draft else None,
                  approval=state.get("approval"))


def ask(*, question: str, user: dict, tools: bool = False) -> AskOut:
    from app.agent.graph import build_supervisor_graph
    from app.integrations.langfuse_client import trace

    q = check_question(question)
    llm = factory.get_llm()
    started = time.perf_counter()
    run_id = _open_run(q, user, tools=tools)

    def answer(state: dict) -> dict:
        return _answer(state, llm=llm, run_id=run_id)

    def agent(state: dict) -> dict:
        return _agent(state, llm=llm, run_id=run_id, user=user)

    def draft(state: dict) -> dict:
        return _draft(state, run_id=run_id)

    graph = build_supervisor_graph({"search": _search_worker, "answer": answer, "agent": agent, "draft": draft},
                                   pick_worker)
    try:
        with trace("ask", run_id=run_id, user_id=str(user["id"]),
                   metadata={"question_len": len(q), "tools": tools}):
            state = graph.invoke({"question": q, "user": _who(user), "tools": tools},
                                 config={"recursion_limit": 2 * MAX_TURNS + 2})
    except Exception as exc:
        _fail_run(run_id, started, exc)
        raise
    out = _assemble(state, run_id)
    _close_run(run_id, out, started)
    return out


def get_run(*, run_id: str, user: dict) -> dict:
    with session_scope() as session:
        run = session.get(Run, run_id)
        if run is None or (run.user_id != user["id"] and user.get("role") != "관리자"):
            raise NotFound(f"실행 기록을 찾을 수 없습니다: {run_id}")
        return {
            "run_id": run.id,
            "user_id": run.user_id,
            "question": run.question,
            "answer": run.answer,
            "status": run.status,
            "mode": run.mode,
            "latency_ms": run.latency_ms,
            "sources": run.sources or [],
            "created_at": run.created_at.isoformat() if run.created_at else None,
        }

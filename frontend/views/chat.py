from __future__ import annotations

import streamlit as st

from core import api_client, session
from ui.card import card, page_header
from ui.source import sources as source_block
from ui.status import steps as step_list
from ui.table import kv_html

FAQ_CHIPS = [
    "부산 2박 3일 출장비가 얼마인가요?",
    "해외출장 여비는 어떻게 되나요?",
    "수의계약 한도가 얼마인가요?",
    "재택근무는 주 며칠까지 가능한가요?",
    "법인카드로 주류를 결제해도 되나요?",
]
CHIP_KEY = "faq_chip"


def _on_chip() -> None:
    chosen = st.session_state.get(CHIP_KEY)
    if chosen:
        st.session_state["pending_q"] = chosen
    st.session_state[CHIP_KEY] = None


def _render_draft(response: dict) -> None:
    draft = response.get("draft")
    if not draft:
        return
    rows = list(draft.get("fields", {}).items())
    card(kv_html(rows, raw_html=False), label=f"문서 초안 — {draft.get('doc_type', '')}")

    run_id = response["run_id"]
    requested = st.session_state.setdefault("approval_requested", {})
    if response.get("approval"):
        requested.setdefault(run_id, response["approval"]["req_id"])
    if run_id in requested:
        st.success(f"{requested[run_id]} 승인 요청을 만들었습니다. 승인함에서 팀장이 승인하면 Slack 으로 전송됩니다.")
        return
    st.caption("초안입니다. 아직 아무 곳에도 전송되지 않았습니다. 보내려면 팀장 승인을 요청하세요.")
    if st.button("팀장 승인 요청", key=f"approve_req_{run_id}", type="primary"):
        try:
            out = api_client.request_approval(draft["body"], token=session.token(), run_id=run_id)
        except api_client.ApiError as exc:
            st.error(str(exc))
            return
        requested[run_id] = out["req_id"]
        st.rerun()


def _render_answer(response: dict) -> None:
    st.markdown(response.get("answer", ""))
    step_list(response.get("steps", []))

    enough = response.get("enough_evidence", True)
    srcs = [{k: v for k, v in one.items() if k != "doc_id"} for one in response.get("sources", [])]
    if srcs:
        st.caption("근거 문서" if enough else "검색된 문서 — 근거 부족, 답변 근거로 쓰지 않음")
        source_block(srcs, weak=not enough)

    _render_draft(response)
    if response.get("approval") and not response.get("draft"):
        st.success(f"{response['approval']['req_id']} 승인 요청을 만들었습니다. "
                   "승인함에서 팀장이 승인하면 Slack 으로 전송됩니다.")

    if not enough:
        st.info("등록된 문서에서 근거를 확인하지 못했습니다. 담당 부서에 문의해 주세요.")


def render() -> None:
    page_header("AI 업무 도우미", subtitle="사내 규정을 근거로 답변하고, 필요한 업무 문서를 작성합니다.")

    history = st.session_state.setdefault("chat", [])
    for message in history:
        with st.chat_message(message["role"]):
            if message["role"] == "user":
                st.markdown(message["content"])
            else:
                _render_answer(message["response"])

    st.pills("자주 하는 질문", FAQ_CHIPS, selection_mode="single", key=CHIP_KEY, on_change=_on_chip)
    use_tools = st.checkbox("업무 문서까지 작성 (도구 사용)", key="chat_use_tools",
                            help="신청서 · 초안을 요청하면 초안을 만들고, Slack 으로 보내 달라고 하면 팀장 승인 요청을 엽니다.")

    typed = st.chat_input("무엇을 도와드릴까요?")
    question = st.session_state.pop("pending_q", None) or typed
    if not question:
        return

    with st.chat_message("user"):
        st.markdown(question)
    with st.chat_message("assistant"):
        with st.spinner("사내 규정을 찾아보는 중…"):
            try:
                response = api_client.ask(question, token=session.token(), tools=use_tools)
            except api_client.ApiError as exc:
                st.error(str(exc))
                return
        _render_answer(response)

    history.append({"role": "user", "content": question})
    history.append({"role": "assistant", "response": response})

from __future__ import annotations

import time

import streamlit as st

from core import api_client, router, session
from core.api_client import ApiError
from ui.badge import badge_html
from ui.card import page_header
from ui.status import progress, steps

DEPTS = {"HR": "경영지원팀", "HRGA": "인사총무", "INFRA2": "인프라사업부 2팀",
         "PMO": "PMO", "PU": "구매팀", "SE": "보안팀"}

LEVELS = ["일반", "3급", "대외비"]

ACCEPT = ["docx", "pdf", "hwpx", "xlsx", "pptx", "txt", "md", "html", "htm"]


def render() -> None:
    page_header(
        "문서 업로드",
        crumb="문서 관리 › 업로드",
        subtitle="DOCX · PDF · HWPX · XLSX · PPTX · TXT · MD · HTML 을 파싱해 조항 단위와 표 단위로 나눠 저장합니다.",
    )
    if st.button("← 문서 관리"):
        router.go("documents")

    job_id = st.session_state.get("upload_job")
    if job_id:
        _render_progress(job_id)
    else:
        _render_form()


def _render_form() -> None:
    up = st.file_uploader("파일을 끌어다 놓으세요", type=ACCEPT)

    doc_id = st.text_input("문서번호", value="DOC-FI-009")
    title = st.text_input("문서명", value="법인카드 사용 지침")
    version = st.text_input("판 번호", value="v1.4")
    effective_from = st.text_input("시행일", value="2025-07-01")
    dept_id = st.selectbox("소관 부서", options=list(DEPTS), format_func=DEPTS.get)
    security_level = st.selectbox("보안등급", options=LEVELS)

    if st.button("등록", type="primary") and up is not None:
        try:
            res = api_client.upload_document(
                doc_id=doc_id, title=title, dept_id=dept_id,
                security_level=security_level, version=version,
                effective_from=effective_from,
                filename=up.name, content=up.getvalue(),
                token=session.token(),
            )
        except ApiError as exc:
            st.error(str(exc))
            return
        st.session_state["upload_job"] = res["job_id"]
        st.rerun()


def _render_progress(job_id: str) -> None:
    try:
        job = api_client.get_job(job_id, token=session.token())
    except ApiError as exc:
        st.error(str(exc))
        job = None

    if job is not None:
        st.markdown(badge_html(f'{job["status"]} · {job["chunk_count"]}청크'), unsafe_allow_html=True)
        steps(job["steps"])
        progress(job["progress"])
        if job["status"] == "완료":
            st.markdown(f'**{job["message"]}**')
            st.caption("표 1개가 청크 1개로 저장됩니다.")
        if job["status"] == "실패":
            st.error(f'등록하지 못했습니다 — {job["message"]}')
        if job["status"] not in ("완료", "실패"):
            time.sleep(1)
            st.rerun()

    if st.button("문서 하나 더 올리기"):
        st.session_state.pop("upload_job", None)
        st.rerun()

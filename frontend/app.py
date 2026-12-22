from __future__ import annotations

import html
import pathlib
import sys

import streamlit as st

sys.path.insert(0, str(pathlib.Path(__file__).parent))

from core import api_client, router, session
from ui.theme import inject_css
from views import approvals as approvals_view
from views import chat as chat_view
from views import document_detail as document_detail_view
from views import document_upload as document_upload_view
from views import documents as documents_view
from views import login as login_view
from views import ops as ops_view

st.set_page_config(
    page_title="사내 업무 에이전트",
    layout="wide",
    initial_sidebar_state="expanded",
)

inject_css()

NAV: list[tuple[str, str]] = [
    ("AI 업무 도우미", "chat"),
    ("문서 관리", "documents"),
    ("승인함", "approvals"),
    ("운영 대시보드", "ops"),
]


def _nav_label(label: str, waiting: int | None) -> str:
    if label == "승인함" and waiting is not None:
        return f"{label}  {waiting}"
    return label


def render_sidebar() -> None:
    st.sidebar.markdown(
        '<div class="ag-brand"><div class="ag-brand-name">사내 업무 에이전트</div></div>',
        unsafe_allow_html=True,
    )

    user = session.current_user()
    if user is not None:
        st.sidebar.markdown(
            '<div class="ag-user">'
            f'<div class="ag-avatar">{html.escape(user["name"][:1])}</div>'
            '<div>'
            f'<div class="ag-user-name">{html.escape(user["name"])}</div>'
            f'<div class="ag-user-role">{html.escape(user["dept"])}</div>'
            '</div></div>',
            unsafe_allow_html=True,
        )
        if st.sidebar.button("로그아웃", key="nav_logout"):
            session.logout()
            st.rerun()

    waiting: int | None = None
    try:
        waiting = api_client.list_approvals(token=session.token())["summary"]["waiting"]
    except Exception:
        pass

    is_admin = (user or {}).get("role") == "관리자"
    for label, page_key in NAV:
        if page_key == "ops" and not is_admin:
            continue
        if st.sidebar.button(_nav_label(label, waiting), key=f"nav_{label}"):
            st.session_state["page"] = page_key


def main() -> None:
    session.init_state()

    if not session.is_authenticated():
        login_view.render()
        return

    render_sidebar()

    page = router.current_page()
    if page == "chat":
        chat_view.render()
    elif page == "documents":
        documents_view.render()
    elif page == "document_upload":
        document_upload_view.render()
    elif page == "document_detail":
        document_detail_view.render()
    elif page == "approvals":
        approvals_view.render()
    elif page == "ops" and (session.current_user() or {}).get("role") == "관리자":
        ops_view.render()
    else:
        documents_view.render()


main()

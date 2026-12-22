from __future__ import annotations

import streamlit as st


def current_page() -> str:
    return st.session_state.get("page", "login")


def go(page: str) -> None:
    st.session_state["page"] = page
    st.rerun()

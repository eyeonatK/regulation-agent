from __future__ import annotations

import streamlit as st

DEFAULTS: dict = {
    "page": "login",
    "user": None,
    "f_dept": "전체",
    "f_level": "전체",
    "f_status": "현행",
    "f_q": "",
}


def init_state() -> None:
    for key, value in DEFAULTS.items():
        st.session_state.setdefault(key, value)
    for key in ("f_dept", "f_level", "f_status", "f_q"):
        st.session_state[key] = st.session_state[key]


def current_user() -> dict | None:
    return st.session_state.get("user")


def is_authenticated() -> bool:
    return current_user() is not None


def login(user: dict) -> None:
    st.session_state["user"] = user
    st.session_state["page"] = "documents"


def logout() -> None:
    st.session_state["user"] = None
    st.session_state["page"] = "login"
    for key in ("f_dept", "f_level", "f_status", "f_q"):
        st.session_state[key] = DEFAULTS[key]


def emp_no() -> str | None:
    user = current_user()
    return user["emp_no"] if user else None


def token() -> str | None:
    user = current_user()
    return user.get("access_token") if user else None

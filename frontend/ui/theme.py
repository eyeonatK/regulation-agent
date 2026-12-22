from __future__ import annotations

from functools import lru_cache
from pathlib import Path

import streamlit as st

ASSETS = Path(__file__).resolve().parent.parent / "assets"
FILES = ("tokens.css", "base.css", "components.css")


@lru_cache(maxsize=1)
def load_css() -> str:
    parts = []
    for name in FILES:
        path = ASSETS / name
        if path.exists():
            parts.append(f"/* ===== {name} ===== */\n{path.read_text(encoding='utf-8')}")
        else:
            parts.append(f"/* !! {name} 없음 !! */")
    return "\n".join(parts)


def inject_css() -> None:
    st.markdown(f"<style>\n{load_css()}\n</style>", unsafe_allow_html=True)

from __future__ import annotations

import html
from contextlib import contextmanager

import streamlit as st

from ui.badge import badge_html


def inline_md(text: str) -> str:
    out = html.escape(text or "")
    while out.count("**") >= 2:
        out = out.replace("**", "<b>", 1).replace("**", "</b>", 1)
    return out.replace("\n\n", "<br><br>").replace("\n", "<br>")


def card_html(body: str, *, label: str | None = None, title: str | None = None) -> str:
    parts = ['<div class="ag-card">']
    if label:
        parts.append(f'<div class="ag-card-label">{html.escape(label)}</div>')
    if title:
        parts.append(f'<div class="ag-card-title">{html.escape(title)}</div>')
    parts.append(body)
    parts.append("</div>")
    return "".join(parts)


def card(body: str, *, label: str | None = None, title: str | None = None) -> None:
    st.markdown(card_html(body, label=label, title=title), unsafe_allow_html=True)


@contextmanager
def bordered(label: str | None = None):
    box = st.container(border=True)
    with box:
        if label:
            st.markdown(f'<div class="ag-card-label">{html.escape(label)}</div>',
                        unsafe_allow_html=True)
        yield box


def note(text: str, tone: str = "", *, markdown: bool = False) -> None:
    cls = f"ag-note ag-note--{tone}" if tone else "ag-note"
    body = inline_md(text) if markdown else text
    st.markdown(f'<div class="{cls}">{body}</div>', unsafe_allow_html=True)


def message_block(text: str) -> None:
    st.markdown(f'<div class="ag-msg">{html.escape(text)}</div>', unsafe_allow_html=True)


def log_block(lines: list[str]) -> None:
    body = html.escape("\n".join(lines))
    st.markdown(f'<div class="ag-log">{body}</div>', unsafe_allow_html=True)


def meta_footer(text: str) -> None:
    st.markdown(f'<div class="ag-meta">{html.escape(text)}</div>', unsafe_allow_html=True)


def page_header(
    title: str,
    *,
    crumb: str | None = None,
    subtitle: str | None = None,
    badges: list[tuple[str, str | None]] | None = None,
) -> None:
    out = []
    if crumb:
        out.append(f'<div class="ag-crumb">{html.escape(crumb)}</div>')
    chips = " ".join(badge_html(t, tone) for t, tone in (badges or []))
    out.append(
        f'<div class="ag-head"><h1 style="margin:0">{html.escape(title)}</h1>{chips}</div>'
    )
    if subtitle:
        out.append(f'<div class="ag-sub">{html.escape(subtitle)}</div>')
    st.markdown("".join(out), unsafe_allow_html=True)

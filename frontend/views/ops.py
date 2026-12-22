from __future__ import annotations

import math

import streamlit as st

from core import api_client, session
from ui.card import page_header
from ui.chart import bars, line
from ui.metric import metrics
from ui.table import table

SUBTITLE = "검색 품질과 운영 비용을 함께 본다. 최근 14일."
DAYS = 14

FIELDS: list[tuple[str, str, str, int]] = [
    ("accuracy", "검색 정확도", "%", 1),
    ("today_questions", "오늘 질문", "건", 0),
    ("cost_per_question", "질문당 평균 비용", "원", 1),
    ("avg_latency_s", "평균 응답", "초", 1),
    ("cache_hit_rate", "캐시 히트율", "%", 1),
    ("no_evidence_rate", "근거부족 응답", "%", 1),
]

HEADERS = ["날짜", "호출", "비용(원)"]
ALIGNS = ["", "ag-num", "ag-num"]


def _fmt(value: float | int | None, unit: str, digits: int = 0) -> str:
    if value is None:
        return "—"
    return f"{value:,.{digits}f}{unit}"


def _metric_items(m: dict) -> list[dict]:
    return [{"label": label, "value": _fmt(m.get(key), unit, digits)}
            for key, label, unit, digits in FIELDS]


def _y_ticks(values: list[float]) -> list[float]:
    top = max(values, default=0)
    if top <= 0:
        return [0.0, 1.0, 2.0, 3.0, 4.0]
    raw = top / 4
    base = 10 ** math.floor(math.log10(raw))
    step = next(m * base for m in (1, 2, 2.5, 5, 10) if m * base >= raw)
    return [float(round(step * i, 6)) for i in range(5)]


def _short_day(iso: str) -> str:
    return f"{iso[5:7]}/{iso[8:10]}"


def render() -> None:
    page_header("운영 대시보드", subtitle=SUBTITLE)

    token = session.token()
    try:
        m = api_client.ops_metrics(token=token)
        days = api_client.cost_daily(days=DAYS, token=token)
        runs = api_client.eval_runs(token=token)
    except api_client.ApiError as exc:
        st.error(str(exc))
        return

    metrics(_metric_items(m))

    st.subheader("골든셋 정확도")
    if runs:
        bars([(r["config"], r["accuracy"]) for r in runs], unit="%")
    else:
        st.caption("측정 이력이 없습니다.")

    values = [d["cost_krw"] for d in days]
    labels = [_short_day(d["day"]) for d in days]
    st.subheader(f"일별 API 비용 · 최근 {DAYS}일")
    line(values, labels, y_ticks=_y_ticks(values),
         last_label=_fmt(values[-1], "원", 1) if values else None)

    rows = [[_short_day(d["day"]), f"{d['calls']:,}", f"{d['cost_krw']:,.1f}"] for d in days]
    table(HEADERS, rows, align=ALIGNS)

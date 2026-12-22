from __future__ import annotations

from datetime import date, datetime, time, timedelta

from sqlalchemy import func, select

from app.db.session import session_scope
from app.models import Run, UsageLog
from app.models.eval import EvalRun

DONE = "완료"


def _pct(part: float | None, whole: float | None) -> float | None:
    if not whole:
        return None
    return round((part or 0) / whole * 100, 1)


def _window_start(days: int) -> datetime:
    return datetime.combine(date.today() - timedelta(days=days - 1), time.min)


def metrics(*, days: int = 14) -> dict:
    since = _window_start(days)
    today = _window_start(1)
    with session_scope() as s:
        questions = s.scalar(select(func.count(Run.id)).where(Run.created_at >= since)) or 0
        today_questions = s.scalar(select(func.count(Run.id)).where(Run.created_at >= today)) or 0

        avg_ms = s.scalar(
            select(func.avg(Run.latency_ms)).where(Run.created_at >= since, Run.status == DONE)
        )

        closed_sources = s.scalars(
            select(Run.sources).where(Run.created_at >= since, Run.status == DONE)
        ).all()

        cost_sum, input_sum, read_sum = s.execute(
            select(
                func.coalesce(func.sum(UsageLog.cost_krw), 0.0),
                func.coalesce(func.sum(UsageLog.input_tok), 0),
                func.coalesce(func.sum(UsageLog.cache_read_tok), 0),
            ).where(UsageLog.occurred_at >= since)
        ).one()

        accuracy = s.scalar(select(EvalRun.accuracy).order_by(EvalRun.ord.desc()).limit(1))

    closed = len(closed_sources)
    empty = sum(1 for src in closed_sources if src == [])
    return {
        "accuracy": round(accuracy, 1) if accuracy is not None else None,
        "today_questions": int(today_questions),
        "cost_per_question": round(cost_sum / questions, 1) if questions else None,
        "avg_latency_s": round(float(avg_ms) / 1000, 1) if avg_ms is not None else None,
        "cache_hit_rate": _pct(read_sum, input_sum),
        "no_evidence_rate": _pct(empty, closed),
    }


def cost_daily(*, days: int = 14) -> list[dict]:
    since = _window_start(days)
    day_col = func.date(UsageLog.occurred_at)
    with session_scope() as s:
        rows = s.execute(
            select(day_col, func.count(UsageLog.id), func.coalesce(func.sum(UsageLog.cost_krw), 0.0))
            .where(UsageLog.occurred_at >= since)
            .group_by(day_col)
        ).all()
    found = {str(day)[:10]: (int(calls), float(cost)) for day, calls, cost in rows}

    out = []
    first = since.date()
    for n in range(days):
        key = (first + timedelta(days=n)).isoformat()
        calls, cost = found.get(key, (0, 0.0))
        out.append({"day": key, "calls": calls, "cost_krw": round(cost, 1)})
    return out

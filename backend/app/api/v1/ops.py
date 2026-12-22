from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Query
from pydantic import BaseModel

from app.api.v1.deps import AdminUserDep
from app.services import eval_service, ops_service

router = APIRouter(prefix="/ops", tags=["ops"])


class EvalRunOut(BaseModel):
    config: str
    ord: int
    accuracy: float
    item_count: int
    measured_at: str | None = None


@router.get("/eval-runs", response_model=list[EvalRunOut])
def list_eval_runs(user: AdminUserDep,
                   limit: Annotated[int, Query(ge=1, le=100)] = 20) -> list[dict]:
    return eval_service.list_eval_runs(limit=limit)


class MetricsOut(BaseModel):
    accuracy: float | None = None
    today_questions: int = 0
    cost_per_question: float | None = None
    avg_latency_s: float | None = None
    cache_hit_rate: float | None = None
    no_evidence_rate: float | None = None


class CostDayOut(BaseModel):
    day: str
    calls: int
    cost_krw: float


@router.get("/metrics", response_model=MetricsOut)
def metrics(user: AdminUserDep,
            days: Annotated[int, Query(ge=1, le=90)] = 14) -> dict:
    return ops_service.metrics(days=days)


@router.get("/cost-daily", response_model=list[CostDayOut])
def cost_daily(user: AdminUserDep,
               days: Annotated[int, Query(ge=1, le=90)] = 14) -> list[dict]:
    return ops_service.cost_daily(days=days)

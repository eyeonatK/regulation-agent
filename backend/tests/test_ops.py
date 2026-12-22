from datetime import datetime, timedelta

from app.db.seed_data import TEMP_PASSWORD
from app.models import Run, UsageLog
from app.models.eval import EvalRun

METRICS = "/api/v1/ops/metrics"
COST_DAILY = "/api/v1/ops/cost-daily"

SIX = {
    "accuracy", "today_questions", "cost_per_question",
    "avg_latency_s", "cache_hit_rate", "no_evidence_rate",
}


def _login_token(client, emp_no: str = "2011-0003") -> str:
    r = client.post("/api/v1/auth/login", json={"emp_no": emp_no, "password": TEMP_PASSWORD})
    assert r.status_code == 200, r.text
    return r.json()["access_token"]


def _auth(client) -> dict:
    return {"Authorization": f"Bearer {_login_token(client)}"}


def _add_run(db_session, run_id: str, *, latency_ms: int, sources: list | None,
             status: str = "완료", created_at: datetime | None = None) -> None:
    db_session.add(Run(id=run_id, user_id=1, question="(테스트 질문)", answer=None,
                       status=status, latency_ms=latency_ms, mode="mock", sources=sources,
                       created_at=created_at or datetime.now()))
    db_session.commit()


def _add_call(db_session, run_id: str, *, cost_krw: float, input_tok: int = 0,
              cache_read_tok: int = 0, cache_write_tok: int = 0,
              occurred_at: datetime | None = None) -> None:
    db_session.add(UsageLog(run_id=run_id, model="claude-haiku-4-5", input_tok=input_tok,
                            cache_read_tok=cache_read_tok, cache_write_tok=cache_write_tok,
                            output_tok=0, cost_krw=cost_krw,
                            occurred_at=occurred_at or datetime.now()))
    db_session.commit()


def test_ac1_both_routes_require_login(client):
    assert client.get(METRICS).status_code == 401
    assert client.get(COST_DAILY).status_code == 401


def test_ac2_metrics_has_six_named_fields(client, db_session):
    db_session.add_all([
        EvalRun(config="기본 검색", ord=1, accuracy=60.0, item_count=30),
        EvalRun(config="기본 검색 + 재순위", ord=2, accuracy=70.0, item_count=30),
    ])
    db_session.commit()

    r = client.get(METRICS, headers=_auth(client))

    assert r.status_code == 200
    body = r.json()
    assert set(body) == SIX
    assert body["accuracy"] == 70.0


def test_ac3_empty_db_gives_null_not_zero(client):
    body = client.get(METRICS, headers=_auth(client)).json()

    for key in SIX - {"today_questions"}:
        assert body[key] is None, key
    assert body["today_questions"] == 0


def test_ac4_cost_per_question_divides_by_runs(client, db_session):
    _add_run(db_session, "RUN-A", latency_ms=1000, sources=["x"])
    _add_run(db_session, "RUN-B", latency_ms=1000, sources=["x"])
    for _ in range(4):
        _add_call(db_session, "RUN-A", cost_krw=2.0)
    _add_call(db_session, "RUN-B", cost_krw=2.0)

    body = client.get(METRICS, headers=_auth(client)).json()

    assert body["cost_per_question"] == 5.0


def test_ac5_latency_counts_each_question_once(client, db_session):
    _add_run(db_session, "RUN-A", latency_ms=1000, sources=["x"])
    _add_run(db_session, "RUN-B", latency_ms=3000, sources=["x"])
    for _ in range(4):
        _add_call(db_session, "RUN-A", cost_krw=1.0)
    _add_call(db_session, "RUN-B", cost_krw=1.0)

    body = client.get(METRICS, headers=_auth(client)).json()

    assert body["avg_latency_s"] == 2.0


def test_ac6_cache_hit_rate_is_read_over_input(client, db_session):
    _add_run(db_session, "RUN-A", latency_ms=1000, sources=["x"])
    _add_call(db_session, "RUN-A", cost_krw=1.0, input_tok=1000, cache_read_tok=250)
    _add_call(db_session, "RUN-A", cost_krw=1.0, input_tok=1000, cache_read_tok=0)

    body = client.get(METRICS, headers=_auth(client)).json()

    assert body["cache_hit_rate"] == 12.5


def test_ac7_no_evidence_rate_counts_empty_sources(client, db_session):
    _add_run(db_session, "RUN-A", latency_ms=1000, sources=[])
    _add_run(db_session, "RUN-B", latency_ms=1000, sources=["x"])
    _add_run(db_session, "RUN-C", latency_ms=1000, sources=["x"])
    _add_run(db_session, "RUN-D", latency_ms=0, sources=None, status="진행중")

    body = client.get(METRICS, headers=_auth(client)).json()

    assert body["no_evidence_rate"] == 33.3


def test_ac8_cost_daily_fills_missing_days(client, db_session):
    now = datetime.now()
    two_days_ago = now - timedelta(days=2)
    _add_run(db_session, "RUN-A", latency_ms=1000, sources=["x"], created_at=two_days_ago)
    _add_call(db_session, "RUN-A", cost_krw=3.0, occurred_at=two_days_ago)
    _add_run(db_session, "RUN-B", latency_ms=1000, sources=["x"])
    _add_call(db_session, "RUN-B", cost_krw=4.0)

    r = client.get(COST_DAILY, params={"days": 3}, headers=_auth(client))

    assert r.status_code == 200
    rows = r.json()
    assert [row["day"] for row in rows] == [
        (now - timedelta(days=n)).date().isoformat() for n in (2, 1, 0)
    ]
    assert rows[1] == {"day": rows[1]["day"], "calls": 0, "cost_krw": 0.0}
    assert (rows[0]["calls"], rows[0]["cost_krw"]) == (1, 3.0)
    assert (rows[2]["calls"], rows[2]["cost_krw"]) == (1, 4.0)

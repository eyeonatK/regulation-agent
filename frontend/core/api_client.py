from __future__ import annotations

import os
from typing import Any

import httpx2

BASE_URL = os.environ.get("API_BASE_URL", "http://127.0.0.1:8000")

TIMEOUT = 60.0


class ApiError(RuntimeError):
    pass


def _request(
    method: str,
    path: str,
    *,
    token: str | None = None,
    params: dict | None = None,
    json: dict | None = None,
    data: dict | None = None,
    files: dict | None = None,
) -> Any:
    clean_params = None
    if params is not None:
        clean_params = {k: v for k, v in params.items() if v not in (None, "", "전체")}
    headers = {"Authorization": f"Bearer {token}"} if token else None
    try:
        response = httpx2.request(
            method, f"{BASE_URL}{path}", params=clean_params, json=json, data=data,
            files=files, headers=headers, timeout=TIMEOUT,
        )
    except httpx2.ConnectError as exc:
        raise ApiError(f"백엔드에 연결하지 못했습니다. 백엔드 서버가 실행 중인지 확인하세요 ({BASE_URL}).") from exc
    except httpx2.TimeoutException as exc:
        raise ApiError("응답이 너무 늦습니다. 잠시 뒤 다시 시도하세요.") from exc
    if response.status_code >= 400:
        try:
            message = response.json().get("message") or response.text
        except ValueError:
            message = response.text
        raise ApiError(message)
    return response.json()


def login(emp_no: str, password: str) -> dict:
    return _request("POST", "/api/v1/auth/login", json={"emp_no": emp_no, "password": password})


def list_documents(*, token: str, dept_id: str | None = None, security_level: str | None = None,
                   status: str | None = None, q: str | None = None, limit: int = 100) -> list[dict]:
    params = {"dept_id": dept_id, "security_level": security_level,
              "status": status, "q": q, "limit": limit}
    return _request("GET", "/api/v1/documents", token=token, params=params)


def stats(*, token: str) -> dict:
    rows = list_documents(token=token, limit=100)
    return {
        "total": len(rows),
        "current": sum(1 for row in rows if row["status"] == "현행"),
        "expired": sum(1 for row in rows if row["status"] == "만료"),
        "reindexing": sum(1 for row in rows if row["index_status"] == "재임베딩"),
    }


def get_document(doc_id: str, *, token: str) -> dict:
    return _request("GET", f"/api/v1/documents/{doc_id}", token=token)


def list_versions(doc_id: str, *, token: str) -> list[dict]:
    return _request("GET", f"/api/v1/documents/{doc_id}/versions", token=token)


def upload_document(*, token: str, doc_id: str, title: str, dept_id: str, security_level: str,
                    version: str, effective_from: str, filename: str, content: bytes) -> dict:
    return _request(
        "POST", "/api/v1/documents", token=token,
        data={"doc_id": doc_id, "title": title, "dept_id": dept_id,
              "security_level": security_level, "version": version,
              "effective_from": effective_from},
        files={"file": (filename, content)},
    )


def reindex(doc_id: str, version: str, *, token: str) -> dict:
    return _request("POST", f"/api/v1/documents/{doc_id}/versions/{version}/reindex", token=token)


def get_job(job_id: str, *, token: str) -> dict:
    return _request("GET", f"/api/v1/documents/jobs/{job_id}", token=token)


def ask(question: str, *, token: str, tools: bool = False) -> dict:
    return _request("POST", "/api/v1/chat/messages", token=token,
                    json={"question": question}, params={"tools": True} if tools else None)


def request_approval(text: str, *, token: str, run_id: str | None = None) -> dict:
    return _request("POST", "/api/v1/approvals", token=token, json={"text": text, "run_id": run_id})


def list_approvals(*, token: str) -> dict:
    return _request("GET", "/api/v1/approvals", token=token)


def approve_request(req_id: str, *, token: str) -> dict:
    return _request("POST", f"/api/v1/approvals/{req_id}/approve", token=token)


def reject_request(req_id: str, note: str, *, token: str) -> dict:
    return _request("POST", f"/api/v1/approvals/{req_id}/reject", token=token, json={"note": note})


def ops_metrics(*, token: str) -> dict:
    return _request("GET", "/api/v1/ops/metrics", token=token)


def cost_daily(*, token: str, days: int = 14) -> list[dict]:
    return _request("GET", "/api/v1/ops/cost-daily", token=token, params={"days": days})


def eval_runs(*, token: str) -> list[dict]:
    return _request("GET", "/api/v1/ops/eval-runs", token=token)

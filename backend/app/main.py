from __future__ import annotations

import logging
import time
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from app.api.v1 import approvals, auth, chat, documents, ops
from app.core.config import get_settings, mask
from app.core.exceptions import AgentError
from app.core.logging import get_logger, setup_logging
from app.integrations import factory
from app.schemas.common import HealthOut

log = get_logger(__name__)


def _warm_up_models() -> None:
    settings = get_settings()
    if not settings.warm_up_models:
        return
    started = time.perf_counter()
    try:
        factory.get_embedder()
        if settings.reranker == "cross_encoder":
            factory.get_cross_encoder()
    except AgentError as exc:
        log.warning("모델을 미리 열지 못했습니다 — %s (첫 질문에서 다시 엽니다)", exc.message)
        return
    log.info("모델 미리 열기 끝 · %.1f초", time.perf_counter() - started)


def _prepare_checkpoint_tables() -> None:
    from app.db.checkpoint import prepare_tables

    try:
        prepare_tables()
    except Exception as exc:
        log.warning("승인 저장소(체크포인트 테이블)를 준비하지 못했습니다 — %s", exc)


def _log_settings() -> None:
    s = get_settings()

    def secret(v) -> str:
        return mask(v.get_secret_value() if v is not None else None)

    log.info("설정 · 모델 %s · Claude 키 %s · 리랭커 %s · Upstage 파서 %s · Slack 전송 %s · Langfuse %s · DEBUG %s",
             s.llm_model, secret(s.anthropic_api_key), s.reranker,
             f"켜짐(키 {secret(s.upstage_api_key)})" if s.upstage_api_key else "꺼짐",
             "켜짐" if s.allow_external_send else "꺼짐",
             "켜짐" if s.langfuse_enabled else "꺼짐", "켜짐" if s.debug else "꺼짐")


@asynccontextmanager
async def lifespan(app: FastAPI):
    setup_logging(logging.DEBUG if get_settings().debug else logging.INFO)
    _log_settings()
    _prepare_checkpoint_tables()
    _warm_up_models()
    yield


app = FastAPI(title="사내 규정 에이전트", version="1.0.0", lifespan=lifespan)

app.include_router(auth.router, prefix="/api/v1")
app.include_router(documents.router, prefix="/api/v1")
app.include_router(chat.router, prefix="/api/v1")
app.include_router(ops.router, prefix="/api/v1")
app.include_router(approvals.router, prefix="/api/v1")


@app.exception_handler(AgentError)
async def agent_error_handler(request: Request, exc: AgentError) -> JSONResponse:
    return JSONResponse(
        status_code=exc.status_code,
        content={"code": exc.code, "message": exc.message, "detail": exc.detail},
    )


@app.exception_handler(RequestValidationError)
async def validation_error_handler(
    request: Request, exc: RequestValidationError
) -> JSONResponse:
    fields = ", ".join(
        ".".join(str(part) for part in error["loc"][1:]) or "요청 본문"
        for error in exc.errors()
    )
    return JSONResponse(
        status_code=422,
        content={
            "code": "validation_failed",
            "message": f"입력값을 확인하세요 — {fields}",
            "detail": None,
        },
    )


@app.exception_handler(Exception)
async def unexpected_error_handler(request: Request, exc: Exception) -> JSONResponse:
    log.exception("처리하지 못한 오류: %s %s", request.method, request.url.path)
    detail = f"{type(exc).__name__}: {exc}" if get_settings().debug else None
    return JSONResponse(
        status_code=500,
        content={"code": "internal_error",
                 "message": "서버에서 처리하지 못한 오류가 났습니다. 잠시 뒤 다시 시도하고, 계속되면 관리자에게 알려 주세요.",
                 "detail": detail},
    )


@app.get("/health", response_model=HealthOut)
def health() -> dict:
    return {"status": "ok"}

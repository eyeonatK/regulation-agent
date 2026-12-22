from __future__ import annotations

from fastapi import APIRouter

from app.api.v1.deps import CurrentUserDep
from app.schemas.chat import AskOut, ChatRequest
from app.services import chat_service

router = APIRouter(prefix="/chat", tags=["chat"])


@router.post("/messages", response_model=AskOut)
def create_message(payload: ChatRequest, user: CurrentUserDep, tools: bool = False) -> AskOut:
    return chat_service.ask(question=payload.question, user=user, tools=tools)


@router.get("/runs/{run_id}")
def read_run(run_id: str, user: CurrentUserDep) -> dict:
    return chat_service.get_run(run_id=run_id, user=user)

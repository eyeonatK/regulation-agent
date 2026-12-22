from __future__ import annotations

from fastapi import APIRouter

from app.api.v1.deps import CheckpointerDep, CurrentUserDep
from app.schemas.approval import ApprovalCreateIn, ApprovalListOut, DecisionOut, RejectIn
from app.services import approval_service

router = APIRouter(prefix="/approvals", tags=["approvals"])


@router.post("", response_model=DecisionOut, status_code=201)
def create_approval(body: ApprovalCreateIn, cp: CheckpointerDep, user: CurrentUserDep) -> dict:
    out = approval_service.request_approval(text=body.text, requester_id=user["id"],
                                            checkpointer=cp, run_id=body.run_id)
    return {"req_id": out["req_id"], "status": out["status"],
            "message": "승인 요청을 만들었습니다. 팀장이 승인하면 Slack 으로 전송됩니다."}


@router.get("", response_model=ApprovalListOut)
def list_approvals(user: CurrentUserDep) -> dict:
    return {"summary": approval_service.summary(), "items": approval_service.list_waiting()}


@router.post("/{req_id}/approve", response_model=DecisionOut)
def approve(req_id: str, cp: CheckpointerDep, user: CurrentUserDep) -> dict:
    out = approval_service.approve(req_id=req_id, approver_id=user["id"], checkpointer=cp)
    result = out["result"]
    message = ("Slack 으로 보냈습니다." if result.get("ok")
               else f"보내지 못했습니다 — {result.get('error')}")
    return {"req_id": out["req_id"], "status": out["status"], "message": message}


@router.post("/{req_id}/reject", response_model=DecisionOut)
def reject(req_id: str, body: RejectIn, cp: CheckpointerDep, user: CurrentUserDep) -> dict:
    out = approval_service.reject(req_id=req_id, approver_id=user["id"],
                                  note=body.note, checkpointer=cp)
    message = ("반려했습니다 — 사유를 반영한 문구로 다시 대기합니다."
               if out["status"] == approval_service.WAITING else "반려했습니다.")
    return {"req_id": out["req_id"], "status": out["status"], "message": message}

from __future__ import annotations

import re
import shutil
from datetime import date
from pathlib import Path
from typing import Annotated
from uuid import uuid4

from fastapi import APIRouter, BackgroundTasks, File, Form, Query, UploadFile

from app.api.v1.deps import CurrentUserDep, LoggerDep
from app.core.exceptions import NotFound, ValidationFailed
from app.rag import policy
from app.rag.parser import FORMAT_NAMES, SUPPORTED_EXTS
from app.schemas.document import DocumentCreateOut, DocumentOut, JobOut, VersionOut
from app.services import document_service

router = APIRouter(prefix="/documents", tags=["documents"])

UPLOAD_DIR = Path("uploads")

ALLOWED_EXTS = SUPPORTED_EXTS

DOC_ID_RE = re.compile(r"^DOC-[A-Z]+-\d+$")
VERSION_RE = re.compile(r"^v\d+(\.\d+)*$")
LEVELS = ("일반", "3급", "대외비")


def _can_see(user: dict, security_level: str) -> bool:
    return policy.clearance_allowed(user["clearance"], security_level, policy=policy.DEFAULT)


def _visible_document(doc_id: str, user: dict) -> dict:
    doc = document_service.get_document(doc_id=doc_id)
    if not _can_see(user, doc["security_level"]):
        raise NotFound(f"문서를 찾을 수 없습니다: {doc_id}")
    return doc


@router.get("", response_model=list[DocumentOut])
def list_documents(
    user: CurrentUserDep,
    dept_id: str | None = None,
    security_level: str | None = None,
    status: str | None = None,
    q: str | None = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
) -> list[dict]:
    rows = document_service.list_documents(
        dept_id=dept_id, security_level=security_level, status=status, q=q, limit=limit,
    )
    return [r for r in rows if _can_see(user, r["security_level"])]


@router.post("", response_model=DocumentCreateOut, status_code=201)
async def upload_document(
    doc_id: Annotated[str, Form()],
    title: Annotated[str, Form()],
    dept_id: Annotated[str, Form()],
    security_level: Annotated[str, Form()],
    version: Annotated[str, Form()],
    effective_from: Annotated[date, Form()],
    file: Annotated[UploadFile, File()],
    background: BackgroundTasks,
    logger: LoggerDep,
    user: CurrentUserDep,
) -> dict:
    ext = Path(Path(file.filename or "").name).suffix.lower()
    if ext not in ALLOWED_EXTS:
        raise ValidationFailed(
            f"{ext or '확장자 없는'} 파일은 등록할 수 없습니다. 받는 형식: {FORMAT_NAMES}"
        )
    if not DOC_ID_RE.match(doc_id):
        raise ValidationFailed("문서번호는 DOC-영문대문자-숫자 형식이어야 합니다. 예) DOC-FI-009")
    if not VERSION_RE.match(version):
        raise ValidationFailed("판 번호는 v 와 숫자 형식이어야 합니다. 예) v1.4")
    if security_level not in LEVELS:
        raise ValidationFailed("보안 등급은 일반 · 3급 · 대외비 중 하나여야 합니다.")
    if not _can_see(user, security_level):
        raise ValidationFailed("본인 보안 등급보다 높은 등급의 문서는 올릴 수 없습니다.")

    UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
    tmp = UPLOAD_DIR / f".upload_{uuid4().hex}{ext}"
    dest = UPLOAD_DIR / f"{doc_id}_{version}{ext}"
    with tmp.open("wb") as out:
        shutil.copyfileobj(file.file, out)

    try:
        document_service.check_readable(tmp.as_posix())
        result = document_service.create_document(
            doc_id=doc_id, title=title, dept_id=dept_id, security_level=security_level,
            version=version, effective_from=effective_from,
            file_path=dest.as_posix(), file_format=ext.lstrip("."),
            uploader_clearance=user["clearance"],
        )
    except Exception:
        tmp.unlink(missing_ok=True)
        raise
    tmp.replace(dest)
    logger.info("문서 등록: %s %s (%s · %s)", doc_id, version, security_level, user["emp_no"])

    job_id = document_service.start_ingest_job(doc_id=doc_id, version=version, path=dest.as_posix(),
                                               kind="upload", replaced=result["replaced"])
    background.add_task(document_service.run_ingest_job, job_id)
    return {**result, "job_id": job_id}


@router.get("/jobs/{job_id}", response_model=JobOut)
def read_job(job_id: str, user: CurrentUserDep) -> dict:
    return document_service.get_job(job_id)


@router.get("/{doc_id}", response_model=DocumentOut)
def read_document(doc_id: str, user: CurrentUserDep) -> dict:
    return _visible_document(doc_id, user)


@router.get("/{doc_id}/versions", response_model=list[VersionOut])
def list_versions(doc_id: str, user: CurrentUserDep) -> list[dict]:
    _visible_document(doc_id, user)
    return document_service.list_versions(doc_id=doc_id)


@router.post("/{doc_id}/versions/{version}/reindex", response_model=JobOut, status_code=202)
def reindex_version(doc_id: str, version: str, background: BackgroundTasks,
                    user: CurrentUserDep) -> dict:
    _visible_document(doc_id, user)
    job_id = document_service.start_reindex_job(doc_id=doc_id, version=version)
    background.add_task(document_service.run_ingest_job, job_id)
    return document_service.get_job(job_id)

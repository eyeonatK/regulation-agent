from __future__ import annotations

from datetime import date
from typing import Literal

from pydantic import BaseModel, Field


class DocumentOut(BaseModel):
    doc_id: str = Field(examples=["DOC-HR-014"])
    title: str
    dept: str
    version: str = Field(examples=["v2.0"])
    security_level: Literal["일반", "3급", "대외비"]
    file_format: str = Field(examples=["docx"])
    status: Literal["현행", "만료"]

    effective_from: date
    expires_at: date | None = None
    index_status: Literal["대기", "재임베딩", "완료", "보관"] = "대기"
    index_progress: int = Field(default=0, ge=0, le=100)


class VersionOut(BaseModel):
    version: str = Field(examples=["v2.0"])
    status: Literal["현행", "만료"]
    effective_from: date
    expires_at: date | None = None
    chunk_count: int = 0
    embed_model: str | None = None
    index_status: Literal["대기", "재임베딩", "완료", "보관"] = "대기"
    indexed_at: date | None = None
    searchable: bool = False
    period: str = Field(examples=["2025-07-01 ~"])


class DocumentCreateOut(BaseModel):
    doc_id: str = Field(examples=["DOC-HR-014"])
    title: str
    version: str = Field(examples=["v2.0"])
    file_format: str = Field(examples=["docx"])
    file_path: str = Field(examples=["uploads/DOC-HR-014_v2.0.docx"])
    created: bool = Field(
        description="문서 자체가 이번에 새로 생겼으면 True, 판만 더했으면 False"
    )
    job_id: str = Field(examples=["37c9f41b"])


class JobOut(BaseModel):
    job_id: str = Field(examples=["37c9f41b"])
    doc_id: str = Field(examples=["DOC-FI-009"])
    version: str = Field(examples=["v1.4"])
    status: Literal["대기", "진행 중", "완료", "실패"]
    progress: int = Field(default=0, ge=0, le=100)
    steps: list[dict]
    chunk_count: int = 0
    message: str = ""

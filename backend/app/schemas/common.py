from __future__ import annotations

from typing import Literal

from pydantic import BaseModel


class HealthOut(BaseModel):
    status: Literal["ok"]


class ErrorOut(BaseModel):
    code: str
    message: str
    detail: str | None = None

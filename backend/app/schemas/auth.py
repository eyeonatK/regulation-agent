from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field


class LoginIn(BaseModel):
    emp_no: str = Field(examples=["2016-0231"])
    password: str = Field(min_length=1)


class UserOut(BaseModel):
    id: int
    emp_no: str = Field(examples=["2016-0231"])
    name: str
    dept: str = Field(examples=["인사총무"])
    role: Literal["일반", "팀장", "관리자"]
    clearance: Literal["일반", "3급", "대외비"]


class LoginOut(UserOut):
    access_token: str
    token_type: Literal["bearer"] = "bearer"

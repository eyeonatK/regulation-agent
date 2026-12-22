from __future__ import annotations

import logging
import uuid
from collections.abc import Iterator
from typing import Annotated

import jwt
from fastapi import Depends, Header, Request
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.core.exceptions import AuthFailed, PermissionDenied
from app.core.logging import get_logger
from app.core.security import MIN_SECRET_BYTES, decode_access_token
from app.db.session import get_sessionmaker
from app.services import auth_service

SettingsDep = Annotated[Settings, Depends(get_settings)]


def get_request_id(request: Request) -> str:
    return request.headers.get("X-Request-ID") or uuid.uuid4().hex[:8]


RequestIdDep = Annotated[str, Depends(get_request_id)]


def get_request_logger(request_id: RequestIdDep) -> logging.Logger:
    return get_logger(f"api.req.{request_id}")


LoggerDep = Annotated[logging.Logger, Depends(get_request_logger)]


def get_db() -> Iterator[Session]:
    db = get_sessionmaker()()
    try:
        yield db
    finally:
        db.close()


SessionDep = Annotated[Session, Depends(get_db)]


def get_checkpointer() -> Iterator[object]:
    from app.db.checkpoint import open_checkpointer

    with open_checkpointer() as cp:
        yield cp


CheckpointerDep = Annotated[object, Depends(get_checkpointer)]


def require_jwt_secret(settings: Settings) -> str:
    secret = settings.jwt_secret.get_secret_value() if settings.jwt_secret else ""
    if len(secret.encode()) < MIN_SECRET_BYTES:
        get_logger(__name__).error("JWT_SECRET 이 없거나 %d바이트보다 짧습니다 (.env 확인)",
                                   MIN_SECRET_BYTES)
        raise AuthFailed("로그인을 확인할 수 없습니다. 관리자에게 JWT_SECRET 설정을 알려 주세요.")
    return secret


def get_current_user_optional(
    settings: SettingsDep,
    authorization: Annotated[str | None, Header()] = None,
) -> dict | None:
    if authorization is None:
        return None
    scheme, _, token = authorization.partition(" ")
    if scheme != "Bearer" or not token:
        raise AuthFailed("로그인이 필요합니다.")
    secret = require_jwt_secret(settings)
    try:
        emp_no = decode_access_token(token, secret=secret)
    except jwt.InvalidTokenError as exc:
        raise AuthFailed("다시 로그인해 주세요.") from exc
    return auth_service.get_me(emp_no)


OptionalUserDep = Annotated[dict | None, Depends(get_current_user_optional)]


def get_current_user(user: OptionalUserDep) -> dict:
    if user is None:
        raise AuthFailed("로그인이 필요합니다.")
    return user


CurrentUserDep = Annotated[dict, Depends(get_current_user)]


def get_admin_user(user: CurrentUserDep) -> dict:
    if user.get("role") != "관리자":
        raise PermissionDenied("관리자만 볼 수 있습니다.")
    return user


AdminUserDep = Annotated[dict, Depends(get_admin_user)]

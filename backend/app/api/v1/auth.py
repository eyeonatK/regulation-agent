from __future__ import annotations

from fastapi import APIRouter

from app.api.v1.deps import CurrentUserDep, SettingsDep, require_jwt_secret
from app.core.security import create_access_token
from app.schemas.auth import LoginIn, LoginOut, UserOut
from app.services import auth_service

router = APIRouter(prefix="/auth", tags=["auth"])


@router.post("/login", response_model=LoginOut)
def login(body: LoginIn, settings: SettingsDep) -> dict:
    secret = require_jwt_secret(settings)
    user = auth_service.authenticate(body.emp_no, body.password)
    token = create_access_token(user["emp_no"], secret=secret,
                                minutes=settings.jwt_expire_minutes)
    return {**user, "access_token": token, "token_type": "bearer"}


@router.get("/me", response_model=UserOut)
def me(user: CurrentUserDep) -> dict:
    return user

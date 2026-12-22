from __future__ import annotations

from datetime import datetime, timedelta, timezone

import bcrypt
import jwt

ALGORITHM = "HS256"

MIN_SECRET_BYTES = 32


def hash_password(raw: str) -> str:
    return bcrypt.hashpw(raw.encode(), bcrypt.gensalt()).decode()


def verify_password(raw: str, hashed: str) -> bool:
    try:
        return bcrypt.checkpw(raw.encode(), hashed.encode())
    except (ValueError, TypeError):
        return False


def _check_secret(secret: str) -> None:
    if len(secret.encode()) < MIN_SECRET_BYTES:
        raise ValueError(
            f"JWT_SECRET 이 {MIN_SECRET_BYTES}바이트보다 짧습니다. "
            "python -c \"import secrets; print(secrets.token_urlsafe(32))\" 로 만드세요"
        )


def create_access_token(sub: str, *, secret: str, minutes: int,
                        now: datetime | None = None) -> str:
    if not isinstance(sub, str):
        raise TypeError(f"sub 는 사번 문자열이어야 합니다 (받은 것: {type(sub).__name__})")
    _check_secret(secret)
    now = now or datetime.now(timezone.utc)
    if now.tzinfo is None:
        raise ValueError("now 는 시간대가 붙은 시각이어야 합니다 — datetime.now(timezone.utc)")
    claims = {"sub": sub, "iat": now, "exp": now + timedelta(minutes=minutes)}
    return jwt.encode(claims, secret, algorithm=ALGORITHM)


def decode_access_token(token: str, *, secret: str) -> str:
    _check_secret(secret)
    claims = jwt.decode(token, secret, algorithms=[ALGORITHM],
                        options={"require": ["sub", "iat", "exp"]})
    return claims["sub"]

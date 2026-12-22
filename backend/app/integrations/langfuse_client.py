from __future__ import annotations

from contextlib import contextmanager

from app.core.config import get_settings
from app.core.logging import get_logger

log = get_logger(__name__)

_client = None
_tried = False


def get_client():
    global _client, _tried
    if _tried:
        return _client
    _tried = True

    settings = get_settings()
    if not settings.langfuse_enabled:
        return None

    if not settings.langfuse_public_key or settings.langfuse_secret_key is None:
        log.warning("LANGFUSE_ENABLED=true 인데 키가 비어 있습니다. 관측을 건너뜁니다")
        return None

    try:
        from langfuse import Langfuse

        _client = Langfuse(
            public_key=settings.langfuse_public_key,
            secret_key=settings.langfuse_secret_key.get_secret_value(),
            host=settings.langfuse_host,
        )
    except Exception as exc:
        log.warning("Langfuse 클라이언트를 만들지 못했습니다 (무시하고 계속): %s", exc)
        _client = None
    return _client


_warned = False


def _quiet(message: str, exc: Exception) -> None:
    global _warned
    if not _warned:
        _warned = True
        log.warning("%s (무시하고 계속): %s", message, exc)
    else:
        log.debug("%s: %s", message, exc)


@contextmanager
def trace(name: str, *, run_id: str, user_id: str = "", metadata: dict | None = None):
    client = get_client()
    handle = None
    if client is not None:
        try:
            handle = client.trace(
                id=run_id,
                name=name,
                user_id=user_id,
                metadata=metadata or {},
            )
        except Exception as exc:
            _quiet("Langfuse 트레이스를 시작하지 못했습니다", exc)

    try:
        yield handle
    finally:
        pass


def score(run_id: str, name: str, value: float) -> None:
    client = get_client()
    if client is None:
        return
    try:
        client.score(trace_id=run_id, name=name, value=value)
    except Exception as exc:
        _quiet("Langfuse 점수를 남기지 못했습니다", exc)

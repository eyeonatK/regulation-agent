import pytest
from pydantic import ValidationError

from app.core.config import Settings, get_settings


def test_get_settings_returns_same_instance() -> None:
    assert get_settings() is get_settings()


def test_settings_has_safe_defaults(monkeypatch) -> None:
    for key in ("ALLOW_EXTERNAL_SEND", "LLM_MODEL", "DAILY_CALL_LIMIT"):
        monkeypatch.delenv(key, raising=False)
    settings = Settings(_env_file=None)
    assert settings.allow_external_send is False
    assert settings.llm_model == "claude-haiku-4-5"
    assert settings.daily_call_limit == 200


def test_env_overrides_after_cache_clear(monkeypatch) -> None:
    monkeypatch.setenv("DAILY_CALL_LIMIT", "5")
    get_settings.cache_clear()
    assert get_settings().daily_call_limit == 5
    get_settings.cache_clear()


def test_settings_rejects_out_of_range(monkeypatch) -> None:
    monkeypatch.setenv("MAX_TOKENS", "40000")
    get_settings.cache_clear()
    with pytest.raises(ValidationError):
        get_settings()
    get_settings.cache_clear()


def test_mask_keeps_only_head() -> None:
    from app.core.config import mask

    assert mask("sk-ant-api03-abcdefghijklmnop") == "sk-ant...(29자)"
    assert mask(None) == "(없음)" and mask("") == "(없음)"


def test_unexpected_error_detail_only_in_debug(monkeypatch) -> None:
    from fastapi.testclient import TestClient

    from app.main import app

    @app.get("/_boom_for_test")
    def boom() -> dict:
        raise RuntimeError("비밀 내부 정보")

    try:
        with TestClient(app, raise_server_exceptions=False) as c:
            body = c.get("/_boom_for_test").json()
            assert body["code"] == "internal_error" and body["detail"] is None
            monkeypatch.setenv("DEBUG", "true")
            get_settings.cache_clear()
            assert "비밀 내부 정보" in c.get("/_boom_for_test").json()["detail"]
    finally:
        app.router.routes[:] = [r for r in app.router.routes if getattr(r, "path", "") != "/_boom_for_test"]
        get_settings.cache_clear()

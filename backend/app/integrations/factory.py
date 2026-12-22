from __future__ import annotations

from functools import lru_cache

from app.core.config import get_settings
from app.core.exceptions import ModeNotAvailable
from app.integrations.ports import EmbedderPort, LLMPort, RerankerPort, SlackPort


@lru_cache
def get_llm() -> LLMPort:
    from app.integrations.llm_claude import ClaudeLLM

    return ClaudeLLM()


@lru_cache
def get_embedder() -> EmbedderPort:
    from app.integrations.local_embed import LocalEmbedder

    return LocalEmbedder()


@lru_cache
def get_cross_encoder() -> RerankerPort:
    from app.integrations.local_rerank import LocalCrossEncoder

    return LocalCrossEncoder()


@lru_cache
def _live_slack() -> SlackPort:
    from app.integrations.slack import SlackClient

    return SlackClient()


def get_slack() -> SlackPort:
    if not get_settings().allow_external_send:
        raise ModeNotAvailable("외부 전송이 꺼져 있습니다(ALLOW_EXTERNAL_SEND=false)")
    return _live_slack()

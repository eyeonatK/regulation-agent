from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

from app.core.config import get_settings
from app.integrations.factory import get_embedder


def embed_documents(
    texts: list[str],
    *,
    batch: int = 50,
    on_progress: Callable[[int, int], None] | None = None,
) -> list[list[float]]:
    embedder = get_embedder()
    out: list[list[float]] = []
    total = len(texts)
    for i in range(0, total, batch):
        out.extend(embedder.embed_documents(texts[i:i + batch]))
        if on_progress is not None:
            on_progress(min(i + batch, total), total)
    return out


def embed_query(text: str) -> list[float]:
    return get_embedder().embed_query(text)


def embed_dim() -> int:
    return int(getattr(get_embedder(), "dim", 0))


def model_label() -> str:
    return f"local/{Path(get_settings().embed_model_dir).name}"

from __future__ import annotations

import os
from pathlib import Path

from app.core.config import get_settings
from app.core.exceptions import ExternalServiceError
from app.core.logging import get_logger

log = get_logger(__name__)


class LocalEmbedder:
    name = "local"

    def __init__(self) -> None:
        folder = Path(get_settings().embed_model_dir)
        if not folder.is_dir():
            raise ExternalServiceError(
                f"임베딩 모델 폴더를 찾을 수 없습니다: {folder}",
                detail="python scripts/download_models.py 로 모델을 받거나, .env 의 "
                       "EMBED_MODEL_DIR 을 실제 폴더 경로로 바꾸세요.",
            )
        os.environ["HF_HUB_OFFLINE"] = "1"
        from sentence_transformers import SentenceTransformer

        try:
            self._model = SentenceTransformer(str(folder))
        except Exception as exc:
            raise ExternalServiceError(f"임베딩 모델을 열지 못했습니다: {folder}") from exc
        self.dim: int = int(self._model.get_embedding_dimension())
        log.info("로컬 임베딩 모델 준비: %s · %d차원", folder, self.dim)

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        vectors = self._model.encode(texts, normalize_embeddings=True)
        return [[float(x) for x in v] for v in vectors]

    def embed_query(self, text: str) -> list[float]:
        return self.embed_documents([text])[0]

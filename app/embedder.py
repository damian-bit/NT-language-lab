import threading
from collections.abc import Callable
from typing import Any

from app.models import EmbeddingError

DEFAULT_MODEL = "paraphrase-multilingual-MiniLM-L12-v2"


def load_sentence_transformer(model_name: str = DEFAULT_MODEL) -> Any:
    from sentence_transformers import SentenceTransformer

    return SentenceTransformer(model_name)


class Embedder:
    def __init__(self, factory: Callable[[], Any] = load_sentence_transformer) -> None:
        self._factory = factory
        self._model: Any = None
        self._lock = threading.Lock()

    def _get_model(self) -> Any:
        with self._lock:
            if self._model is None:
                try:
                    self._model = self._factory()
                except Exception as error:
                    raise EmbeddingError("embedding model failed to load") from error
            return self._model

    def encode(self, text: str) -> list[float]:
        model = self._get_model()
        try:
            return [float(x) for x in model.encode(text)]
        except Exception as error:
            raise EmbeddingError("embedding failed") from error

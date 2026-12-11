import os
from collections.abc import Mapping
from dataclasses import dataclass

from app.models import ConfigError

DISABLE_VALUES = ("1", "true", "yes", "on")


@dataclass(frozen=True)
class Settings:
    chroma_db_path: str
    llm_base_url: str
    llm_model: str
    llm_timeout_seconds: int
    embedding_model: str
    disable_llm: bool

    @property
    def llm_enabled(self) -> bool:
        return not self.disable_llm and bool(self.llm_base_url)


def _timeout(raw: str) -> int:
    try:
        value = int(raw.strip())
    except ValueError:
        value = 0
    if value < 1:
        raise ConfigError(
            f"LLM_TIMEOUT_SECONDS must be a positive integer, got {raw!r}"
        )
    return value


def load_settings(env: Mapping[str, str] | None = None) -> Settings:
    if env is None:
        env = os.environ
    return Settings(
        chroma_db_path=env.get("CHROMA_DB_PATH") or "./chroma_db",
        llm_base_url=env.get("LLM_BASE_URL", "").strip().rstrip("/"),
        llm_model=env.get("LLM_MODEL") or "Phi-3 Mini Instruct",
        llm_timeout_seconds=_timeout(env.get("LLM_TIMEOUT_SECONDS", "120")),
        embedding_model=env.get("EMBEDDING_MODEL")
        or "paraphrase-multilingual-MiniLM-L12-v2",
        disable_llm=env.get("DISABLE_LLM", "").strip().lower() in DISABLE_VALUES,
    )

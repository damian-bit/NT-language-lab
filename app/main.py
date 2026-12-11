import streamlit as st

from app import ui
from app.config import Settings, load_settings
from app.embedder import Embedder, load_sentence_transformer
from app.llm import LLMClient
from app.models import ConfigError, NTLabError
from app.search import SearchService
from app.store import ChromaVerseStore


@st.cache_resource
def init_search(settings: Settings) -> SearchService:
    embedder = Embedder(lambda: load_sentence_transformer(settings.embedding_model))
    return SearchService(ChromaVerseStore(settings.chroma_db_path), embedder)


@st.cache_resource
def init_llm(settings: Settings) -> LLMClient:
    return LLMClient(
        settings.llm_base_url, settings.llm_model, settings.llm_timeout_seconds
    )


def run() -> None:
    ui.configure_page()
    try:
        settings = load_settings()
    except ConfigError as error:
        st.error(f"❌ {error}")
        st.stop()
    try:
        search = init_search(settings)
    except NTLabError as error:
        st.error(f"❌ Error inicializando RAG: {error}")
        st.stop()
    llm = init_llm(settings) if settings.llm_enabled else None
    ui.render(search, llm)

import pytest
import streamlit as st
from streamlit.testing.v1 import AppTest

from tests.conftest import make_base


def run_main():
    from app.main import run

    run()


@pytest.fixture(autouse=True)
def clean(monkeypatch):
    st.cache_resource.clear()
    for name in ("LLM_BASE_URL", "DISABLE_LLM", "LLM_TIMEOUT_SECONDS", "LLM_MODEL"):
        monkeypatch.delenv(name, raising=False)
    yield
    st.cache_resource.clear()


def start(monkeypatch, db, **env):
    monkeypatch.setenv("CHROMA_DB_PATH", str(db))
    for name, value in env.items():
        monkeypatch.setenv(name, value)
    return AppTest.from_function(run_main, default_timeout=30).run()


def sidebar_text(at):
    return " ".join(
        e.value for e in list(at.sidebar.warning) + list(at.sidebar.success)
    )


def test_t3_12_ca8_sidebar_counts_greek_documents(tmp_path, monkeypatch):
    make_base(tmp_path / "db", marked=True)
    at = start(monkeypatch, tmp_path / "db")
    assert any("Versículos indexados: 2" in i.value for i in at.sidebar.info)


def test_t3_2_ca19_llm_flag_in_sidebar(tmp_path, monkeypatch):
    make_base(tmp_path / "db", marked=True)
    db = tmp_path / "db"
    for raw in ("1", "TRUE", " yes ", "on"):
        st.cache_resource.clear()
        at = start(monkeypatch, db, DISABLE_LLM=raw, LLM_BASE_URL="http://x:1")
        assert "Inactiva" in sidebar_text(at)
    st.cache_resource.clear()
    assert "Inactiva" in sidebar_text(start(monkeypatch, db))
    st.cache_resource.clear()
    at = start(monkeypatch, db, DISABLE_LLM="0", LLM_BASE_URL="http://x:1")
    assert "Activa" in sidebar_text(at)
    assert "Inactiva" not in sidebar_text(at)


def test_t3_3_ca20_bad_timeout_stops_app(tmp_path, monkeypatch):
    make_base(tmp_path / "db", marked=True)
    at = start(monkeypatch, tmp_path / "db", LLM_TIMEOUT_SECONDS="abc")
    assert any("LLM_TIMEOUT_SECONDS" in e.value for e in at.error)
    assert len(at.tabs) == 0
    st.cache_resource.clear()
    at = start(monkeypatch, tmp_path / "db", LLM_TIMEOUT_SECONDS="120")
    assert not at.error and len(at.tabs) == 2


def test_t3_13_ca9_missing_folder_or_collection(tmp_path, monkeypatch):
    at = start(monkeypatch, tmp_path / "missing")
    assert any("Error inicializando RAG" in e.value for e in at.error)
    assert len(at.tabs) == 0
    assert not (tmp_path / "missing").exists()
    empty = tmp_path / "empty"
    empty.mkdir()
    (empty / "ntlab_schema.json").write_text("{}", encoding="utf-8")
    st.cache_resource.clear()
    at = start(monkeypatch, empty)
    assert any("Error inicializando RAG" in e.value for e in at.error)
    assert len(at.tabs) == 0


def test_t3_14_ca28_unmarked_folder_asks_for_migration(tmp_path, monkeypatch):
    make_base(tmp_path / "db")
    at = start(monkeypatch, tmp_path / "db")
    assert any("Falta migrar chroma_db: ver README" in e.value for e in at.error)
    assert len(at.tabs) == 0

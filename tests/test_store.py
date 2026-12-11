import chromadb
import pytest

from app.models import StoreUnavailable
from app.store import ChromaVerseStore
from tests.conftest import make_base


def test_t2_5_missing_folder_is_unavailable_and_is_not_created(tmp_path):
    with pytest.raises(StoreUnavailable):
        ChromaVerseStore(str(tmp_path / "nada"))

    assert not (tmp_path / "nada").exists()


def test_t2_5_missing_collection_is_unavailable_and_is_not_created(tmp_path):
    folder = tmp_path / "base"
    client = chromadb.PersistentClient(path=str(folder))
    client.create_collection("otra", embedding_function=None)
    (folder / "ntlab_schema.json").write_text("{}", encoding="utf-8")

    with pytest.raises(StoreUnavailable):
        ChromaVerseStore(str(folder))

    names = [
        c.name for c in chromadb.PersistentClient(path=str(folder)).list_collections()
    ]
    assert names == ["otra"]


def test_t2_14_folder_without_marker_is_refused_without_calling_chromadb(
    tmp_path, monkeypatch
):
    make_base(tmp_path / "old")

    def forbidden(*args, **kwargs):
        raise AssertionError("chromadb must not be invoked")

    monkeypatch.setattr(chromadb, "PersistentClient", forbidden)

    with pytest.raises(StoreUnavailable, match="Falta migrar chroma_db: ver README"):
        ChromaVerseStore(str(tmp_path / "old"))


def test_t2_14_folder_with_marker_opens(tmp_path):
    make_base(tmp_path / "ok", marked=True)

    store = ChromaVerseStore(str(tmp_path / "ok"))

    assert store.count() == 3
    assert store.count(where={"idioma": "griego"}) == 2


def test_t2_11_store_query_returns_rows_in_relevance_order(tmp_path):
    make_base(tmp_path / "ok", marked=True)
    store = ChromaVerseStore(str(tmp_path / "ok"))

    rows = store.query([0.1, 0.2, 0.3, 0.4], 10)

    assert sorted(r.id for r in rows) == sorted(
        ["Mateo_1_1_griego", "Mateo_1_1_espanol", "Mateo_1_2_griego"]
    )
    assert all(r.metadata["libro"] == "Mateo" for r in rows)

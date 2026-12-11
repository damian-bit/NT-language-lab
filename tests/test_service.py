import threading
import time

import pytest

from app.embedder import Embedder
from app.models import (
    EmbeddingError,
    InvalidQuery,
    InvalidReference,
    StoreError,
    Verse,
)
from app.search import SearchService
from app.store import ChromaVerseStore, StoredRecord
from tests.conftest import ROOT, make_base


class SpyStore:
    def __init__(self, records=(), rows=(), error=None):
        self.records = list(records)
        self.rows = list(rows)
        self.error = error
        self.calls = []

    def get(self, ids=None, where=None):
        self.calls.append(("get", ids, where))
        if self.error:
            raise self.error
        if ids is not None:
            return [r for r in self.records if r.id in ids]
        conditions = where["$and"]
        return [
            r
            for r in self.records
            if all(r.metadata.get(k) == v for c in conditions for k, v in c.items())
        ]

    def query(self, embedding, n_results):
        self.calls.append(("query", embedding, n_results))
        return self.rows

    def count(self, where=None):
        self.calls.append(("count", where))
        return len([r for r in self.records if r.metadata.get("idioma") == "griego"])


class FakeEmbedder:
    def __init__(self, error=None):
        self.error = error
        self.texts = []

    def encode(self, text):
        self.texts.append(text)
        if self.error:
            raise self.error
        return [0.1, 0.2]


def pair(libro, cap, vers):
    base = f"{libro}_{cap}_{vers}"
    return [
        StoredRecord(
            f"{base}_griego",
            f"g{cap}:{vers}",
            {"libro": libro, "capitulo": cap, "versiculo": vers, "idioma": "griego"},
        ),
        StoredRecord(
            f"{base}_espanol",
            f"e{cap}:{vers}",
            {"libro": libro, "capitulo": cap, "versiculo": vers, "idioma": "espanol"},
        ),
    ]


def test_t2_1_store_failure_is_a_store_error_not_none():
    store = SpyStore(error=RuntimeError("boom"))

    with pytest.raises(StoreError):
        SearchService(store).by_reference("Juan", 3, 16)


def test_t2_2_missing_verse_is_none_after_ids_and_one_where_query():
    store = SpyStore(pair("Juan", 3, 16))

    assert SearchService(store).by_reference("Juan", 99, 99) is None
    assert [c[0] for c in store.calls] == ["get", "get"]
    assert store.calls[1][2] is not None


def test_t2_3_embedding_failure_is_an_embedding_error_not_empty_list():
    service = SearchService(SpyStore(), FakeEmbedder(RuntimeError("no model")))

    with pytest.raises(EmbeddingError):
        service.by_concept("amor")


def test_t2_4_indexed_count_counts_greek_documents(tmp_path):
    make_base(tmp_path / "base", marked=True)

    service = SearchService(ChromaVerseStore(str(tmp_path / "base")))

    assert service.indexed_count() == 2


def test_t2_6_model_loads_once_with_eight_threads():
    loads = []

    class Model:
        def encode(self, text):
            return [1.0, 2.0]

    def slow_factory():
        loads.append(1)
        time.sleep(0.2)
        return Model()

    embedder = Embedder(slow_factory)
    results = []
    barrier = threading.Barrier(8)

    def work():
        barrier.wait()
        results.append(embedder.encode("amor"))

    threads = [threading.Thread(target=work) for _ in range(8)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    assert len(loads) == 1
    assert results == [[1.0, 2.0]] * 8


def test_t2_6_failed_model_load_is_an_embedding_error_and_retried():
    attempts = []

    class Model:
        def encode(self, text):
            return [1.0]

    def flaky():
        attempts.append(1)
        if len(attempts) == 1:
            raise RuntimeError("offline")
        return Model()

    embedder = Embedder(flaky)

    with pytest.raises(EmbeddingError):
        embedder.encode("x")
    assert embedder.encode("x") == [1.0]


@pytest.mark.parametrize(
    ("libro", "capitulo", "versiculo"),
    [
        ("Génesis", 1, 1),
        ("Juan", 0, 1),
        ("Juan", 151, 1),
        ("Juan", 1, 0),
        ("Juan", 1, 201),
    ],
)
def test_t2_10_invalid_reference_never_reaches_the_store(libro, capitulo, versiculo):
    store = SpyStore()

    with pytest.raises(InvalidReference):
        SearchService(store).by_reference(libro, capitulo, versiculo)
    assert store.calls == []


def test_t2_10_limits_150_and_200_are_valid():
    store = SpyStore(pair("Juan", 150, 200))

    verse = SearchService(store).by_reference("Juan", 150, 200)

    assert verse == Verse("Juan", 150, 200, "g150:200", "e150:200")


def test_t2_11_by_concept_uses_one_query_and_one_get_with_unique_verses():
    verses = [("Juan", 3, n) for n in range(1, 13)]
    records = [r for v in verses for r in pair(*v)]
    order = [1, 2, 1, 3, 4, 2, 5, 6, 7, 8, 9, 10, 11, 12, 3, 4, 5, 6, 7, 8, 9, 10]
    order += [11, 12, 1]
    rows = [pair("Juan", 3, n)[0] for n in order]
    assert len(rows) == 25
    store = SpyStore(records, rows)

    result = SearchService(store, FakeEmbedder()).by_concept(
        "amor de Dios al mundo", top_k=10
    )

    assert [v.versiculo for v in result] == [1, 2, 3, 4, 5, 6, 7, 8, 9, 10]
    assert [c[0] for c in store.calls] == ["query", "get"]
    assert len(store.calls[1][1]) == 20


@pytest.mark.parametrize("phrase", ["", "   ", "\n\t"])
def test_t2_12_blank_phrase_is_empty_without_embedding(phrase):
    embedder = FakeEmbedder()

    assert SearchService(SpyStore(), embedder).by_concept(phrase) == []
    assert embedder.texts == []


def test_t2_12_phrase_of_500_processes_and_501_is_rejected():
    embedder = FakeEmbedder()
    service = SearchService(SpyStore(), embedder)

    assert service.by_concept("a" * 500) == []
    assert len(embedder.texts) == 1
    with pytest.raises(InvalidQuery):
        service.by_concept("a" * 501)
    assert len(embedder.texts) == 1


def test_t2_15_verse_with_nonstandard_ids_is_found_by_one_where_query():
    metadata = {"libro": "Juan", "capitulo": 3, "versiculo": 16}
    store = SpyStore(
        [
            StoredRecord("x1", "gr", {**metadata, "idioma": "griego"}),
            StoredRecord("x2", "es", {**metadata, "idioma": "espanol"}),
        ]
    )

    verse = SearchService(store).by_reference("Juan", 3, 16)

    assert verse == Verse("Juan", 3, 16, "gr", "es")
    assert [c[0] for c in store.calls] == ["get", "get"]
    assert store.calls[1][1] is None


def test_t2_12_concept_field_of_the_ui_limits_input_to_500_characters():
    source = (ROOT / "app" / "ui.py").read_text(encoding="utf-8")
    start = source.index("st.text_input(")
    field = source[start : source.index("\n    )", start)]

    assert "max_chars=500" in field

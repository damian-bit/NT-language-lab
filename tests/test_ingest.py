import json

import chromadb
from chromadb.config import Settings

from app.store import SCHEMA_FILE
from scripts import ingest

VERSES = [
    {"libro": "Mateo", "capitulo": 1, "versiculo": 1, "griego": "g1", "espanol": "e1"},
    {"libro": "Mateo", "capitulo": 1, "versiculo": 2, "griego": "g2", "espanol": "e2"},
    {"libro": "Mateo", "capitulo": 1, "versiculo": 3, "griego": "g3", "espanol": "e3"},
]


class FakeEmbedder:
    def encode(self, text):
        return [float(len(text)), 1.0, 0.0, 0.5]


class SpyCollection:
    def __init__(self, inner):
        self.inner = inner
        self.upserts = []

    def upsert(self, **kwargs):
        self.upserts.append(kwargs)
        return self.inner.upsert(**kwargs)


def write_data(tmp_path, verses):
    path = tmp_path / "nt_verses.json"
    path.write_text(json.dumps(verses), encoding="utf-8")
    return path


def open_collection(db):
    return chromadb.PersistentClient(
        path=str(db), settings=Settings(anonymized_telemetry=False)
    ).get_collection("nuevo_testamento", embedding_function=None)


def test_t2_7_ingest_twice_leaves_6_documents_with_one_call_per_verse(tmp_path):
    data = write_data(tmp_path, VERSES)
    db = tmp_path / "db"

    assert ingest.main([str(data), "--db", str(db)], embedder=FakeEmbedder()) == 0
    assert ingest.main([str(data), "--db", str(db)], embedder=FakeEmbedder()) == 0

    assert open_collection(db).count() == 6
    assert (db / SCHEMA_FILE).is_file()


def test_t2_7_each_verse_is_written_with_one_upsert_of_its_two_documents(tmp_path):
    db = tmp_path / "db"
    inner = chromadb.PersistentClient(
        path=str(db), settings=Settings(anonymized_telemetry=False)
    ).create_collection("nuevo_testamento", embedding_function=None)
    spy = SpyCollection(inner)

    result = ingest.ingest(VERSES, spy, FakeEmbedder())

    assert result.failures == []
    assert len(spy.upserts) == 3
    assert spy.upserts[0]["ids"] == ["Mateo_1_1_griego", "Mateo_1_1_espanol"]
    assert [m["idioma"] for m in spy.upserts[0]["metadatas"]] == ["griego", "espanol"]


def test_t2_8_missing_data_file_exits_with_1(tmp_path, capsys):
    code = ingest.main([str(tmp_path / "no.json"), "--db", str(tmp_path / "db")])

    assert code == 1
    assert "no.json" in capsys.readouterr().out


def test_t2_8_failed_verse_is_counted_and_exits_with_1(tmp_path, capsys):
    broken = {"libro": "Mateo", "capitulo": 1, "versiculo": 2, "espanol": "e2"}
    data = write_data(tmp_path, [VERSES[0], broken, VERSES[2]])

    code = ingest.main(
        [str(data), "--db", str(tmp_path / "db")], embedder=FakeEmbedder()
    )

    assert code == 1
    assert "fallaron: 1 (primero: Mateo 1:2)" in capsys.readouterr().out
    assert open_collection(tmp_path / "db").count() == 4


def test_t2_8_ingest_without_failures_exits_with_0(tmp_path, capsys):
    data = write_data(tmp_path, VERSES)

    code = ingest.main(
        [str(data), "--db", str(tmp_path / "db")], embedder=FakeEmbedder()
    )

    assert code == 0
    assert "fallaron" not in capsys.readouterr().out

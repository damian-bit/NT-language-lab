import json
import subprocess
import sys

import chromadb
import numpy as np
import pytest
from chromadb.config import Settings

from scripts import migrate_chroma
from tests.conftest import DESCRIPTION, ROOT, THREE, make_base


def read_export(out):
    lines = (out / "records.jsonl").read_text(encoding="utf-8").splitlines()
    return [json.loads(line) for line in lines]


def open_collection(path):
    client = chromadb.PersistentClient(
        path=str(path), settings=Settings(anonymized_telemetry=False)
    )
    return client.get_collection("nuevo_testamento", embedding_function=None)


def test_t1_1_export_writes_records_embeddings_and_collection(base_dir, tmp_path):
    out = tmp_path / "out"

    code = migrate_chroma.main(["export", "--db", str(base_dir), "--out", str(out)])

    assert code == 0
    records = read_export(out)
    assert len(records) == 3
    assert {r["id"] for r in records} == {r[0] for r in THREE}
    by_id = {r["id"]: r for r in records}
    assert by_id["Mateo_1_1_espanol"]["document"] == "Libro de la genealogía"
    assert by_id["Mateo_1_2_griego"]["metadata"] == {
        "libro": "Mateo",
        "capitulo": 1,
        "versiculo": 2,
        "idioma": "griego",
    }
    embeddings = np.load(out / "embeddings.npy")
    assert embeddings.dtype == np.float32
    assert embeddings.shape == (3, 4)
    stored = open_collection(base_dir).get(
        ids=[r["id"] for r in records], include=["embeddings"]
    )
    for i, record_id in enumerate([r["id"] for r in records]):
        position = list(stored["ids"]).index(record_id)
        assert np.array_equal(
            embeddings[i], np.asarray(stored["embeddings"][position], dtype=np.float32)
        )
    collection = json.loads((out / "collection.json").read_text(encoding="utf-8"))
    assert collection["name"] == "nuevo_testamento"
    assert collection["metadata"] == DESCRIPTION
    assert collection["distance"] == "l2"


def test_t1_1_export_leaves_source_folder_untouched(base_dir, tmp_path):
    def snapshot():
        return {
            p.relative_to(base_dir).as_posix(): p.read_bytes()
            for p in sorted(base_dir.rglob("*"))
            if p.is_file()
        }

    before = snapshot()

    migrate_chroma.main(
        ["export", "--db", str(base_dir), "--out", str(tmp_path / "out")]
    )

    assert snapshot() == before


def test_t1_2_export_of_empty_collection(tmp_path):
    source = tmp_path / "empty"
    make_base(source, rows=[])
    out = tmp_path / "out"

    code = migrate_chroma.main(["export", "--db", str(source), "--out", str(out)])

    assert code == 0
    assert (out / "records.jsonl").read_text(encoding="utf-8") == ""
    assert np.load(out / "embeddings.npy").shape[0] == 0


IMPORT_SCRIPT = """
import sys
from scripts.migrate_chroma import main
code = main(sys.argv[1:])
print("SENTENCE_TRANSFORMERS_LOADED=" + str("sentence_transformers" in sys.modules))
sys.exit(code)
"""


def run_import_in_new_process(export, db):
    return subprocess.run(
        [
            sys.executable,
            "-c",
            IMPORT_SCRIPT,
            "import",
            "--in",
            str(export),
            "--db",
            str(db),
        ],
        cwd=ROOT,
        check=False,
        capture_output=True,
        text=True,
    )


def test_t1_3_import_recreates_collection_without_embedding_model(base_dir, tmp_path):
    out = tmp_path / "out"
    migrate_chroma.main(["export", "--db", str(base_dir), "--out", str(out)])
    new = tmp_path / "nueva"

    result = run_import_in_new_process(out, new)

    assert result.returncode == 0, result.stdout + result.stderr
    assert "SENTENCE_TRANSFORMERS_LOADED=False" in result.stdout
    collection = open_collection(new)
    assert collection.count() == 3
    got = collection.get(include=["documents", "metadatas"])
    expected = {r["id"]: r for r in read_export(out)}
    for i, record_id in enumerate(got["ids"]):
        assert got["documents"][i] == expected[record_id]["document"]
        assert got["metadatas"][i] == expected[record_id]["metadata"]
    assert collection.metadata == DESCRIPTION
    schema = json.loads((new / "ntlab_schema.json").read_text(encoding="utf-8"))
    assert schema["chromadb_version"] == chromadb.__version__
    assert schema["count"] == 3


class SpyCollection:
    def __init__(self, inner, calls, perturb=None):
        self._inner = inner
        self._calls = calls
        self._perturb = perturb

    def upsert(self, ids, documents, metadatas, embeddings):
        self._calls.append(len(ids))
        if self._perturb is not None:
            embeddings = self._perturb(ids, embeddings)
        return self._inner.upsert(
            ids=ids, documents=documents, metadatas=metadatas, embeddings=embeddings
        )

    def __getattr__(self, name):
        return getattr(self._inner, name)


class SpyClient:
    def __init__(self, inner, calls, perturb=None):
        self._inner = inner
        self._calls = calls
        self._perturb = perturb

    def create_collection(self, *args, **kwargs):
        collection = self._inner.create_collection(*args, **kwargs)
        return SpyCollection(collection, self._calls, self._perturb)

    def __getattr__(self, name):
        return getattr(self._inner, name)


def spy_on_client(monkeypatch, calls, perturb=None):
    real = chromadb.PersistentClient

    def factory(*args, **kwargs):
        return SpyClient(real(*args, **kwargs), calls, perturb)

    monkeypatch.setattr(chromadb, "PersistentClient", factory)


def write_export(out, n, dim=4):
    out.mkdir(parents=True)
    ids = [
        f"Libro_{i // 2 + 1}_1_{'griego' if i % 2 == 0 else 'espanol'}"
        for i in range(n)
    ]
    with (out / "records.jsonl").open("w", encoding="utf-8") as handle:
        for i, record_id in enumerate(ids):
            row = {"id": record_id, "document": f"doc {i}", "metadata": {"capitulo": i}}
            handle.write(json.dumps(row, ensure_ascii=False) + "\n")
    rng = np.random.default_rng(3)
    np.save(out / "embeddings.npy", rng.random((n, dim), dtype=np.float32))
    collection = {"name": "nuevo_testamento", "metadata": DESCRIPTION, "distance": "l2"}
    (out / "collection.json").write_text(json.dumps(collection), encoding="utf-8")


def test_t1_4_import_upserts_in_batches_of_1000(tmp_path, monkeypatch):
    out = tmp_path / "out"
    write_export(out, 2001)
    calls = []
    spy_on_client(monkeypatch, calls)

    code = migrate_chroma.main(
        ["import", "--in", str(out), "--db", str(tmp_path / "nueva")]
    )

    assert code == 0
    assert calls == [1000, 1000, 1]


def test_t1_5_verify_passes_for_identical_import(base_dir, tmp_path):
    out = tmp_path / "out"
    new = tmp_path / "nueva"
    migrate_chroma.main(["export", "--db", str(base_dir), "--out", str(out)])
    migrate_chroma.main(["import", "--in", str(out), "--db", str(new)])

    assert migrate_chroma.verify(out, new) == []
    assert migrate_chroma.main(["verify", "--in", str(out), "--db", str(new)]) == 0


def test_t1_6_import_reports_embedding_that_differs_by_one_ulp(
    base_dir, tmp_path, monkeypatch, capsys
):
    out = tmp_path / "out"
    migrate_chroma.main(["export", "--db", str(base_dir), "--out", str(out)])

    def one_ulp(ids, embeddings):
        changed = np.array(embeddings, dtype=np.float32)
        position = list(ids).index("Mateo_1_2_griego")
        changed[position, 0] = np.nextafter(changed[position, 0], np.float32(2))
        return changed

    spy_on_client(monkeypatch, [], perturb=one_ulp)

    code = migrate_chroma.main(
        ["import", "--in", str(out), "--db", str(tmp_path / "nueva")]
    )

    assert code == 1
    assert "Mateo_1_2_griego" in capsys.readouterr().out


def test_t1_7_verify_reports_id_missing_from_collection(base_dir, tmp_path, capsys):
    out = tmp_path / "out"
    new = tmp_path / "nueva"
    migrate_chroma.main(["export", "--db", str(base_dir), "--out", str(out)])
    migrate_chroma.main(["import", "--in", str(out), "--db", str(new)])
    open_collection(new).delete(ids=["Mateo_1_1_espanol"])

    code = migrate_chroma.main(["verify", "--in", str(out), "--db", str(new)])

    assert code == 1
    assert "Mateo_1_1_espanol" in capsys.readouterr().out


def make_single(path, metadata, collection_metadata=None):
    client = chromadb.PersistentClient(
        path=str(path), settings=Settings(anonymized_telemetry=False)
    )
    collection = client.create_collection(
        "nuevo_testamento", metadata=collection_metadata, embedding_function=None
    )
    collection.add(
        ids=["a"],
        embeddings=[[1.0, 0.5]],
        documents=["x"],
        metadatas=[metadata],
    )


def verify_against_changed_metadata(tmp_path, original, changed):
    make_single(tmp_path / "old", original)
    out = tmp_path / "out"
    migrate_chroma.export(str(tmp_path / "old"), str(out))
    make_single(tmp_path / "new", changed)
    return migrate_chroma.verify(out, tmp_path / "new")


def test_t1_5_verify_detects_bool_turned_into_int(tmp_path):
    problems = verify_against_changed_metadata(tmp_path, {"k": True}, {"k": 1})

    assert problems == ["metadata differs: a"]


def test_t1_5_verify_detects_int_turned_into_float(tmp_path):
    problems = verify_against_changed_metadata(tmp_path, {"k": 1}, {"k": 1.0})

    assert problems == ["metadata differs: a"]


def test_t1_5_verify_detects_different_collection_distance(tmp_path):
    make_single(tmp_path / "old", {"k": 1}, {"hnsw:space": "cosine"})
    out = tmp_path / "out"
    migrate_chroma.export(str(tmp_path / "old"), str(out))
    make_single(tmp_path / "new", {"k": 1})

    problems = migrate_chroma.verify(out, tmp_path / "new")

    assert any(p.startswith("distance differs") for p in problems)
    assert "collection metadata differs" in problems


def test_t1_3_import_keeps_cosine_distance_of_the_collection(tmp_path):
    make_single(tmp_path / "old", {"k": 1}, {"hnsw:space": "cosine"})
    out = tmp_path / "out"
    migrate_chroma.export(str(tmp_path / "old"), str(out))

    code = migrate_chroma.main(
        ["import", "--in", str(out), "--db", str(tmp_path / "nueva")]
    )

    assert code == 0
    imported = open_collection(tmp_path / "nueva")
    assert imported.configuration_json["hnsw"]["space"] == "cosine"
    assert imported.metadata == {"hnsw:space": "cosine"}


def test_t1_7_verify_reports_unexpected_id_in_collection(base_dir, tmp_path, capsys):
    out = tmp_path / "out"
    new = tmp_path / "nueva"
    migrate_chroma.main(["export", "--db", str(base_dir), "--out", str(out)])
    migrate_chroma.main(["import", "--in", str(out), "--db", str(new)])
    lines = (out / "records.jsonl").read_text(encoding="utf-8").splitlines()
    removed = json.loads(lines[-1])["id"]
    (out / "records.jsonl").write_text("\n".join(lines[:-1]) + "\n", encoding="utf-8")
    np.save(out / "embeddings.npy", np.load(out / "embeddings.npy")[:-1])

    code = migrate_chroma.main(["verify", "--in", str(out), "--db", str(new)])

    assert code == 1
    assert f"unexpected id: {removed}" in capsys.readouterr().out


def snapshot_tree(path):
    return {
        p.relative_to(path).as_posix(): p.read_bytes()
        for p in sorted(path.rglob("*"))
        if p.is_file()
    }


def exported(base_dir, tmp_path):
    out = tmp_path / "out"
    migrate_chroma.main(["export", "--db", str(base_dir), "--out", str(out)])
    return out


def test_t2_13_import_refuses_destination_with_content(base_dir, tmp_path, capsys):
    out = exported(base_dir, tmp_path)
    target = tmp_path / "nueva"
    target.mkdir()
    (target / "algo.txt").write_text("existente", encoding="utf-8")
    before = snapshot_tree(target)

    code = migrate_chroma.main(["import", "--in", str(out), "--db", str(target)])

    assert code == 1
    assert snapshot_tree(target) == before
    assert "destination" in capsys.readouterr().out


def test_t2_13_import_accepts_an_existing_empty_destination(base_dir, tmp_path):
    out = exported(base_dir, tmp_path)
    target = tmp_path / "nueva"
    target.mkdir()

    code = migrate_chroma.main(["import", "--in", str(out), "--db", str(target)])

    assert code == 0


@pytest.mark.parametrize("missing", ["records.jsonl", "embeddings.npy"])
def test_t2_13_import_refuses_incomplete_export(base_dir, tmp_path, missing):
    out = exported(base_dir, tmp_path)
    (out / missing).unlink()
    target = tmp_path / "nueva"

    code = migrate_chroma.main(["import", "--in", str(out), "--db", str(target)])

    assert code == 1
    assert not target.exists()


def test_t2_13_import_refuses_rows_different_from_ids(base_dir, tmp_path, capsys):
    out = exported(base_dir, tmp_path)
    np.save(out / "embeddings.npy", np.load(out / "embeddings.npy")[:-1])
    target = tmp_path / "nueva"

    code = migrate_chroma.main(["import", "--in", str(out), "--db", str(target)])

    assert code == 1
    assert not target.exists()
    assert "2 embeddings for 3 ids" in capsys.readouterr().out


def test_t2_15_export_lists_up_to_20_ids_outside_the_format(tmp_path, capsys):
    rows = list(THREE) + [
        (f"raro{i}", f"texto {i}", "Mateo", 1, 1, "griego") for i in range(25)
    ]
    make_base(tmp_path / "old", rows=rows)

    code = migrate_chroma.main(
        ["export", "--db", str(tmp_path / "old"), "--out", str(tmp_path / "out")]
    )

    assert code == 0
    printed = capsys.readouterr().out
    assert "25 ids outside the format" in printed
    assert printed.count("  raro") == 20
    assert len(read_export(tmp_path / "out")) == 28

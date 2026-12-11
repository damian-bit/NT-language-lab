"""Export a ChromaDB folder to plain files and import it into another chromadb version.

`export` runs with chromadb 0.4.22 or 1.5.9; `import` and `verify` run with the
project's chromadb. Only numpy and chromadb are needed: no embedding model is loaded.
"""

import argparse
import json
import re
import shutil
import sys
import tempfile
from pathlib import Path

import numpy as np

COLLECTION_NAME = "nuevo_testamento"
BATCH_SIZE = 1000
SCHEMA_FILE = "ntlab_schema.json"
ID_FORMAT = re.compile(r".+_\d+_\d+_(griego|espanol)")
MAX_LISTED_IDS = 20


def _client(path):
    import chromadb
    from chromadb.config import Settings

    return chromadb.PersistentClient(
        path=str(path), settings=Settings(anonymized_telemetry=False)
    )


def _distance(metadata):
    return (metadata or {}).get("hnsw:space", "l2")


def _collection_distance(collection):
    configuration = getattr(collection, "configuration_json", None)
    if isinstance(configuration, dict):
        space = (configuration.get("hnsw") or {}).get("space")
        if space:
            return space
    return _distance(collection.metadata)


def _same_value(left, right):
    if type(left) is not type(right):
        return False
    if isinstance(left, dict):
        return left.keys() == right.keys() and all(
            _same_value(left[key], right[key]) for key in left
        )
    if isinstance(left, list):
        return len(left) == len(right) and all(map(_same_value, left, right))
    return left == right


def _read_batches(collection, include):
    offset = 0
    while True:
        page = collection.get(include=include, limit=BATCH_SIZE, offset=offset)
        if not page["ids"]:
            return
        yield page
        offset += len(page["ids"])


def export(db, out):
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as scratch:
        # Opening a Chroma folder can write to it; the copy keeps the source untouched.
        copy = Path(scratch) / "db"
        shutil.copytree(db, copy)
        collection = _client(copy).get_collection(
            COLLECTION_NAME, embedding_function=None
        )
        metadata = dict(collection.metadata or {})
        embedding_rows = []
        with (out / "records.jsonl").open("w", encoding="utf-8") as handle:
            for page in _read_batches(
                collection, ["documents", "metadatas", "embeddings"]
            ):
                for i, record_id in enumerate(page["ids"]):
                    record = {
                        "id": record_id,
                        "document": page["documents"][i],
                        "metadata": page["metadatas"][i],
                    }
                    handle.write(json.dumps(record, ensure_ascii=False) + "\n")
                    embedding_rows.append(
                        np.asarray(page["embeddings"][i], dtype=np.float32)
                    )
    embeddings = (
        np.stack(embedding_rows)
        if embedding_rows
        else np.zeros((0, 0), dtype=np.float32)
    )
    np.save(out / "embeddings.npy", embeddings)
    description = {
        "name": collection.name,
        "metadata": metadata,
        "distance": _distance(metadata),
    }
    (out / "collection.json").write_text(
        json.dumps(description, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(f"exported {len(embedding_rows)} records to {out}")
    _report_odd_ids(out)
    return 0


def _report_odd_ids(out):
    with (out / "records.jsonl").open(encoding="utf-8") as handle:
        ids = [json.loads(line)["id"] for line in handle if line.strip()]
    odd = [i for i in ids if not ID_FORMAT.fullmatch(i)]
    if odd:
        print(f"{len(odd)} ids outside the format libro_cap_vers_idioma:")
        for record_id in odd[:MAX_LISTED_IDS]:
            print(f"  {record_id}")


def _load_export(source):
    source = Path(source)
    with (source / "records.jsonl").open(encoding="utf-8") as handle:
        records = [json.loads(line) for line in handle if line.strip()]
    embeddings = np.load(source / "embeddings.npy")
    description = json.loads((source / "collection.json").read_text(encoding="utf-8"))
    return records, embeddings, description


def verify(source, db):
    """Return the problems found between an export and a collection (empty list: identical)."""
    records, embeddings, description = _load_export(source)
    collection = _client(db).get_collection(COLLECTION_NAME, embedding_function=None)
    problems = []
    if _collection_distance(collection) != description["distance"]:
        problems.append(
            f"distance differs: {_collection_distance(collection)} "
            f"instead of {description['distance']}"
        )
    if not _same_value(dict(collection.metadata or {}), description["metadata"] or {}):
        problems.append("collection metadata differs")
    stored = {}
    for page in _read_batches(collection, ["documents", "metadatas", "embeddings"]):
        for i, record_id in enumerate(page["ids"]):
            stored[record_id] = (
                page["documents"][i],
                page["metadatas"][i],
                np.asarray(page["embeddings"][i], dtype=np.float32),
            )
    expected_ids = {record["id"] for record in records}
    for record in records:
        if record["id"] not in stored:
            problems.append(f"missing id: {record['id']}")
    for record_id in sorted(set(stored) - expected_ids):
        problems.append(f"unexpected id: {record_id}")
    for i, record in enumerate(records):
        if record["id"] not in stored:
            continue
        document, metadata, vector = stored[record["id"]]
        if document != record["document"]:
            problems.append(f"document differs: {record['id']}")
        if not _same_value(metadata or None, record["metadata"] or None):
            problems.append(f"metadata differs: {record['id']}")
        expected = np.asarray(embeddings[i], dtype=np.float32)
        if vector.shape != expected.shape or not np.array_equal(vector, expected):
            problems.append(f"embedding differs: {record['id']}")
    return problems


def _check_import(source, db):
    """Return why the import must not start (empty list: safe to write)."""
    source = Path(source)
    problems = []
    for name in ("records.jsonl", "embeddings.npy", "collection.json"):
        if not (source / name).is_file():
            problems.append(f"export incomplete: {name} is missing")
    if problems:
        return problems
    records, embeddings, _ = _load_export(source)
    if len(embeddings) != len(records):
        problems.append(
            f"export inconsistent: {len(embeddings)} embeddings for {len(records)} ids"
        )
    destination = Path(db)
    if destination.exists() and (
        not destination.is_dir() or any(destination.iterdir())
    ):
        problems.append(f"destination is not empty: {db}")
    return problems


def import_(source, db):
    import chromadb

    problems = _check_import(source, db)
    if problems:
        print("\n".join(problems))
        return 1
    records, embeddings, description = _load_export(source)
    client = _client(db)
    collection = client.create_collection(
        description["name"],
        metadata=description["metadata"] or None,
        embedding_function=None,
    )
    for start in range(0, len(records), BATCH_SIZE):
        batch = records[start : start + BATCH_SIZE]
        collection.upsert(
            ids=[r["id"] for r in batch],
            documents=[r["document"] for r in batch],
            metadatas=[r["metadata"] for r in batch],
            embeddings=embeddings[start : start + BATCH_SIZE],
        )
    problems = verify(source, db)
    if problems:
        print("\n".join(problems))
        return 1
    schema = {"chromadb_version": chromadb.__version__, "count": len(records)}
    (Path(db) / SCHEMA_FILE).write_text(json.dumps(schema), encoding="utf-8")
    print(f"imported {len(records)} records into {db}: verified")
    return 0


def main(argv=None):
    parser = argparse.ArgumentParser(prog="migrate_chroma.py")
    commands = parser.add_subparsers(dest="command", required=True)
    export_cmd = commands.add_parser("export")
    export_cmd.add_argument("--db", required=True)
    export_cmd.add_argument("--out", required=True)
    for name in ("import", "verify"):
        cmd = commands.add_parser(name)
        cmd.add_argument("--in", dest="source", required=True)
        cmd.add_argument("--db", required=True)
    args = parser.parse_args(argv)
    if args.command == "export":
        return export(args.db, args.out)
    if args.command == "import":
        return import_(args.source, args.db)
    problems = verify(args.source, args.db)
    print("\n".join(problems) if problems else "verified: identical")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())

"""Ingest verses from a JSON file into ChromaDB: `python scripts/ingest.py [data.json] [--db PATH]`.

Each item has `libro`, `capitulo`, `versiculo`, `griego` and `espanol`.
"""

import argparse
import json
import sys
from dataclasses import dataclass, field
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

from app.config import load_settings
from app.embedder import Embedder, load_sentence_transformer
from app.models import ConfigError, EmbeddingError
from app.store import COLLECTION_NAME, write_schema_marker

DEFAULT_DATA = "./data/nt_verses.json"
DESCRIPTION = {"description": "Versículos del Nuevo Testamento en griego y español"}


@dataclass
class IngestResult:
    total: int = 0
    failures: list[tuple[str, object, object]] = field(default_factory=list)


def ingest(verses, collection, embedder) -> IngestResult:
    result = IngestResult(total=len(verses))
    for number, verse in enumerate(verses, 1):
        try:
            libro = str(verse["libro"])
            capitulo = int(verse["capitulo"])
            versiculo = int(verse["versiculo"])
            texts = [str(verse["griego"]), str(verse["espanol"])]
            base = f"{libro}_{capitulo}_{versiculo}"
            collection.upsert(
                ids=[f"{base}_griego", f"{base}_espanol"],
                embeddings=[embedder.encode(text) for text in texts],
                documents=texts,
                metadatas=[
                    {
                        "libro": libro,
                        "capitulo": capitulo,
                        "versiculo": versiculo,
                        "idioma": idioma,
                    }
                    for idioma in ("griego", "espanol")
                ],
            )
        except KeyError, TypeError, ValueError, EmbeddingError:
            result.failures.append(
                (
                    str(verse.get("libro", "?")),
                    verse.get("capitulo", "?"),
                    verse.get("versiculo", "?"),
                )
            )
        if number % 100 == 0:
            print(f"  Procesados {number}/{len(verses)} versículos...")
    return result


def main(argv=None, embedder=None) -> int:
    import chromadb

    parser = argparse.ArgumentParser(prog="ingest.py")
    parser.add_argument("data_path", nargs="?", default=DEFAULT_DATA)
    try:
        settings = load_settings()
    except ConfigError as error:
        print(f"Error: {error}")
        return 1
    parser.add_argument("--db", default=settings.chroma_db_path)
    args = parser.parse_args(argv)

    data_path = Path(args.data_path)
    if not data_path.is_file():
        print(f"Error: no se encuentra el archivo {data_path}")
        return 1
    verses = json.loads(data_path.read_text(encoding="utf-8"))

    client = chromadb.PersistentClient(
        path=args.db, settings=chromadb.config.Settings(anonymized_telemetry=False)
    )
    collection = client.get_or_create_collection(
        COLLECTION_NAME, metadata=DESCRIPTION, embedding_function=None
    )
    result = ingest(
        verses,
        collection,
        embedder
        or Embedder(lambda: load_sentence_transformer(settings.embedding_model)),
    )

    write_schema_marker(args.db, chromadb.__version__, collection.count())
    print(f"Documentos en ChromaDB: {collection.count()}")
    if result.failures:
        libro, capitulo, versiculo = result.failures[0]
        print(
            f"fallaron: {len(result.failures)} "
            f"(primero: {libro} {capitulo}:{versiculo})"
        )
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())

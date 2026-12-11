import json
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Protocol

from app.models import StoreError, StoreUnavailable

COLLECTION_NAME = "nuevo_testamento"
SCHEMA_FILE = "ntlab_schema.json"
NOT_MIGRATED = "Falta migrar chroma_db: ver README"


@dataclass(frozen=True)
class StoredRecord:
    id: str
    document: str
    metadata: Mapping[str, Any]


class VerseStore(Protocol):
    def get(
        self,
        ids: Sequence[str] | None = None,
        where: Mapping[str, Any] | None = None,
    ) -> list[StoredRecord]: ...

    def query(
        self, embedding: Sequence[float], n_results: int
    ) -> list[StoredRecord]: ...

    def count(self, where: Mapping[str, Any] | None = None) -> int: ...


def write_schema_marker(path: str | Path, chromadb_version: str, count: int) -> None:
    schema = {"chromadb_version": chromadb_version, "count": count}
    (Path(path) / SCHEMA_FILE).write_text(json.dumps(schema), encoding="utf-8")


class ChromaVerseStore:
    def __init__(self, path: str) -> None:
        folder = Path(path)
        if not folder.is_dir():
            raise StoreUnavailable(f"database folder not found: {path}")
        if not (folder / SCHEMA_FILE).is_file():
            raise StoreUnavailable(NOT_MIGRATED)
        import chromadb
        from chromadb.config import Settings

        try:
            client = chromadb.PersistentClient(
                path=path, settings=Settings(anonymized_telemetry=False)
            )
            self._collection = client.get_collection(
                COLLECTION_NAME, embedding_function=None
            )
        except Exception as error:
            raise StoreUnavailable(
                f"collection {COLLECTION_NAME} cannot be opened in {path}"
            ) from error

    def get(
        self,
        ids: Sequence[str] | None = None,
        where: Mapping[str, Any] | None = None,
    ) -> list[StoredRecord]:
        try:
            result = self._collection.get(
                ids=list(ids) if ids is not None else None,
                where=dict(where) if where is not None else None,
                include=["documents", "metadatas"],
            )
        except Exception as error:
            raise StoreError("store query failed") from error
        documents = result["documents"] or []
        metadatas = result["metadatas"] or []
        return [
            StoredRecord(id=i, document=d, metadata=dict(m or {}))
            for i, d, m in zip(result["ids"], documents, metadatas)
        ]

    def query(self, embedding: Sequence[float], n_results: int) -> list[StoredRecord]:
        try:
            result = self._collection.query(
                query_embeddings=[list(embedding)],
                n_results=n_results,
                include=["metadatas"],
            )
        except Exception as error:
            raise StoreError("store query failed") from error
        ids = result["ids"][0]
        metadatas = (result["metadatas"] or [[]])[0]
        return [
            StoredRecord(id=i, document="", metadata=dict(m or {}))
            for i, m in zip(ids, metadatas)
        ]

    def count(self, where: Mapping[str, Any] | None = None) -> int:
        try:
            if where is None:
                return self._collection.count()
            return len(self._collection.get(where=dict(where), include=[])["ids"])
        except Exception as error:
            raise StoreError("store query failed") from error

import argparse
import sys
from collections.abc import Callable
from typing import Any, Protocol

from app.models import (
    MAX_CHAPTER,
    MAX_QUERY_LENGTH,
    MAX_VERSE,
    NT_BOOKS,
    EmbeddingError,
    InvalidQuery,
    InvalidReference,
    NTLabError,
    StoreError,
    Verse,
)
from app.store import ChromaVerseStore, StoredRecord, VerseStore

LANGUAGES = ("griego", "espanol")


class QueryEmbedder(Protocol):
    def encode(self, text: str) -> list[float]: ...


def _guard_store[T](call: Callable[[], T]) -> T:
    try:
        return call()
    except StoreError:
        raise
    except Exception as error:
        raise StoreError("store query failed") from error


def _verse_from(
    libro: str, capitulo: int, versiculo: int, records: list[StoredRecord]
) -> Verse | None:
    texts = {r.metadata.get("idioma"): r.document for r in records}
    if not (texts.get("griego") and texts.get("espanol")):
        return None
    return Verse(libro, capitulo, versiculo, texts["griego"], texts["espanol"])


class SearchService:
    def __init__(
        self, store: VerseStore, embedder: QueryEmbedder | None = None
    ) -> None:
        self._store = store
        self._embedder = embedder

    def by_reference(self, libro: str, capitulo: int, versiculo: int) -> Verse | None:
        if (
            libro not in NT_BOOKS
            or not 1 <= capitulo <= MAX_CHAPTER
            or not 1 <= versiculo <= MAX_VERSE
        ):
            raise InvalidReference(f"{libro} {capitulo}:{versiculo}")
        base = f"{libro}_{capitulo}_{versiculo}"
        by_id = _guard_store(
            lambda: self._store.get(ids=[f"{base}_{lang}" for lang in LANGUAGES])
        )
        verse = _verse_from(libro, capitulo, versiculo, self._with_language(by_id))
        if verse is not None:
            return verse
        where: dict[str, Any] = {
            "$and": [
                {"libro": libro},
                {"capitulo": capitulo},
                {"versiculo": versiculo},
            ]
        }
        by_metadata = _guard_store(lambda: self._store.get(where=where))
        return _verse_from(libro, capitulo, versiculo, by_metadata)

    @staticmethod
    def _with_language(records: list[StoredRecord]) -> list[StoredRecord]:
        return [
            r
            if r.metadata.get("idioma")
            else StoredRecord(r.id, r.document, {"idioma": r.id.rsplit("_", 1)[-1]})
            for r in records
        ]

    def by_concept(self, phrase: str, top_k: int = 10) -> list[Verse]:
        phrase = phrase.strip()
        if not phrase or top_k < 1:
            return []
        if len(phrase) > MAX_QUERY_LENGTH:
            raise InvalidQuery(f"phrase longer than {MAX_QUERY_LENGTH} characters")
        if self._embedder is None:
            raise EmbeddingError("no embedder configured")
        try:
            embedding = self._embedder.encode(phrase)
        except EmbeddingError:
            raise
        except Exception as error:
            raise EmbeddingError("embedding failed") from error
        rows = _guard_store(lambda: self._store.query(embedding, max(top_k * 2, 20)))
        refs: list[tuple[str, int, int]] = []
        for row in rows:
            meta = row.metadata
            try:
                ref = (
                    str(meta["libro"]),
                    int(meta["capitulo"]),
                    int(meta["versiculo"]),
                )
            except KeyError, TypeError, ValueError:
                continue
            if ref not in refs:
                refs.append(ref)
            if len(refs) == top_k:
                break
        if not refs:
            return []
        ids = [f"{b}_{c}_{v}_{lang}" for b, c, v in refs for lang in LANGUAGES]
        records = {r.id: r for r in _guard_store(lambda: self._store.get(ids=ids))}
        verses = []
        for libro, capitulo, versiculo in refs:
            base = f"{libro}_{capitulo}_{versiculo}"
            found = [
                records[f"{base}_{lang}"]
                for lang in LANGUAGES
                if f"{base}_{lang}" in records
            ]
            verse = _verse_from(libro, capitulo, versiculo, self._with_language(found))
            if verse is not None:
                verses.append(verse)
        return verses

    def indexed_count(self) -> int:
        return _guard_store(lambda: self._store.count(where={"idioma": "griego"}))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python3 -m app.search")
    parser.add_argument("--db", required=True)
    parser.add_argument("--book", required=True)
    parser.add_argument("--chapter", required=True, type=int)
    parser.add_argument("--verse", required=True, type=int)
    args = parser.parse_args(argv)

    try:
        service = SearchService(ChromaVerseStore(args.db))
        verse = service.by_reference(args.book, args.chapter, args.verse)
    except NTLabError as error:
        print(f"{type(error).__name__}: {error}", file=sys.stderr)
        return 1
    if verse is None:
        print(f"{args.book} {args.chapter}:{args.verse} not found", file=sys.stderr)
        return 1
    print(f"{verse.libro} {verse.capitulo}:{verse.versiculo}")
    print(f"Griego: {verse.griego}")
    print(f"Español: {verse.espanol}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

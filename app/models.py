from dataclasses import dataclass


@dataclass(frozen=True)
class VerseRef:
    libro: str
    capitulo: int
    versiculo: int


@dataclass(frozen=True)
class Verse:
    libro: str
    capitulo: int
    versiculo: int
    griego: str
    espanol: str


class NTLabError(Exception):
    pass


class StoreError(NTLabError):
    pass


class StoreUnavailable(StoreError):
    pass


class EmbeddingError(NTLabError):
    pass


class InvalidReference(NTLabError):
    pass


class InvalidQuery(NTLabError):
    pass


class ConfigError(NTLabError):
    pass


class LLMError(NTLabError):
    pass


class LLMUnavailable(LLMError):
    pass


class LLMBadResponse(LLMError):
    pass


NT_BOOKS = (
    "Mateo", "Marcos", "Lucas", "Juan", "Hechos", "Romanos",
    "1 Corintios", "2 Corintios", "Gálatas", "Efesios", "Filipenses",
    "Colosenses", "1 Tesalonicenses", "2 Tesalonicenses", "1 Timoteo",
    "2 Timoteo", "Tito", "Filemón", "Hebreos", "Santiago", "1 Pedro",
    "2 Pedro", "1 Juan", "2 Juan", "3 Juan", "Judas", "Apocalipsis",
)  # fmt: skip
MAX_CHAPTER = 150
MAX_VERSE = 200
MAX_QUERY_LENGTH = 500

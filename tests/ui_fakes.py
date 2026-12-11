from app import ui
from app.models import StoreError, Verse
from app.search import SearchService
from app.store import StoredRecord

BOOKS = ["Mateo", "Marcos", "Lucas", "Juan"]


def make_records(count=12):
    records = []
    for n in range(1, count + 1):
        for lang in ("griego", "espanol"):
            records.append(
                StoredRecord(
                    f"Juan_3_{n}_{lang}",
                    f"{lang} texto {n} " + "x" * 70,
                    {"libro": "Juan", "capitulo": 3, "versiculo": n, "idioma": lang},
                )
            )
    return records


class FakeStore:
    def __init__(self, records=None, error=None):
        self.records = make_records() if records is None else records
        self.error = error

    def get(self, ids=None, where=None):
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
        rows = [r for r in self.records if r.metadata["idioma"] == "griego"]
        return [StoredRecord(r.id, "", r.metadata) for r in rows][:n_results]

    def count(self, where=None):
        if self.error:
            raise StoreError("down")
        return len([r for r in self.records if r.metadata["idioma"] == "griego"])


class FakeEmbedder:
    def __init__(self, error=None):
        self.error = error
        self.calls = 0

    def encode(self, text):
        self.calls += 1
        if self.error:
            raise self.error
        return [0.1, 0.2]


class FakeLLM:
    chat_url = "http://llm.test/v1/chat/completions"

    def __init__(self, text="analisis generado", error=None):
        self.text = text
        self.error = error
        self.prompts = []

    def generate(self, prompt):
        self.prompts.append(prompt)
        if self.error:
            raise self.error
        return self.text


class Wiring:
    store = FakeStore()
    embedder = FakeEmbedder()
    llm: FakeLLM | None = FakeLLM()

    @classmethod
    def reset(cls, store=None, embedder=None, llm="default"):
        cls.store = store or FakeStore()
        cls.embedder = embedder or FakeEmbedder()
        cls.llm = FakeLLM() if llm == "default" else llm


def run():
    ui.configure_page()
    ui.render(SearchService(Wiring.store, Wiring.embedder), Wiring.llm)


def sample_verse():
    return Verse("Juan", 3, 16, "g", "e")

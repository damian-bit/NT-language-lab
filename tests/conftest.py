import json
import os
import socket
import sys
from pathlib import Path

import chromadb
import numpy as np
import pytest
from chromadb.config import Settings

os.environ.setdefault("HF_HUB_OFFLINE", "1")
os.environ.setdefault("TRANSFORMERS_OFFLINE", "1")

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

DESCRIPTION = {"description": "Versículos del Nuevo Testamento en griego y español"}

THREE = [
    ("Mateo_1_1_griego", "Βίβλος γενέσεως", "Mateo", 1, 1, "griego"),
    ("Mateo_1_1_espanol", "Libro de la genealogía", "Mateo", 1, 1, "espanol"),
    ("Mateo_1_2_griego", "Ἀβραὰμ ἐγέννησεν", "Mateo", 1, 2, "griego"),
]


def make_base(path, rows=THREE, dim=4, marked=False):
    client = chromadb.PersistentClient(
        path=str(path), settings=Settings(anonymized_telemetry=False)
    )
    collection = client.create_collection(
        "nuevo_testamento", metadata=DESCRIPTION, embedding_function=None
    )
    if rows:
        rng = np.random.default_rng(7)
        embeddings = rng.random((len(rows), dim), dtype=np.float32)
        collection.add(
            ids=[r[0] for r in rows],
            documents=[r[1] for r in rows],
            metadatas=[
                {"libro": r[2], "capitulo": r[3], "versiculo": r[4], "idioma": r[5]}
                for r in rows
            ],
            embeddings=embeddings,
        )
    if marked:
        (Path(path) / "ntlab_schema.json").write_text(
            json.dumps({"chromadb_version": "1.5.9", "count": len(rows)}),
            encoding="utf-8",
        )
    return client


@pytest.fixture
def base_dir(tmp_path):
    path = tmp_path / "old"
    make_base(path)
    return path


@pytest.fixture(autouse=True)
def _block_sockets(monkeypatch):
    def refuse(self, *args, **kwargs):
        raise RuntimeError("network is blocked in tests")

    monkeypatch.setattr(socket.socket, "connect", refuse)

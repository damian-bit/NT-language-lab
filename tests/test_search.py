import dataclasses
import subprocess
import sys

import pytest

from app import search
from app.models import Verse
from app.search import SearchService
from app.store import ChromaVerseStore, StoredRecord
from scripts import migrate_chroma
from tests.conftest import ROOT, make_base


class FakeStore:
    def __init__(self, records):
        self._records = {r.id: r for r in records}

    def get(self, ids=None, where=None):
        return [self._records[i] for i in ids or [] if i in self._records]

    def query(self, embedding, n_results):
        return []

    def count(self, where=None):
        return 0


def test_t1_8_by_reference_returns_frozen_verse():
    store = FakeStore(
        [
            StoredRecord("Juan_3_16_griego", "Οὕτως γὰρ", {}),
            StoredRecord("Juan_3_16_espanol", "Porque de tal manera", {}),
        ]
    )

    verse = SearchService(store).by_reference("Juan", 3, 16)

    assert verse == Verse(
        libro="Juan",
        capitulo=3,
        versiculo=16,
        griego="Οὕτως γὰρ",
        espanol="Porque de tal manera",
    )
    with pytest.raises(dataclasses.FrozenInstanceError):
        verse.griego = "otro"


def test_t1_9_search_cli_prints_verse_from_imported_base(tmp_path):
    rows = [
        ("Juan_3_16_griego", "Οὕτως γὰρ ἠγάπησεν", "Juan", 3, 16, "griego"),
        (
            "Juan_3_16_espanol",
            "Porque de tal manera amó Dios",
            "Juan",
            3,
            16,
            "espanol",
        ),
    ]
    make_base(tmp_path / "old", rows=rows, marked=True)
    migrate_chroma.main(
        ["export", "--db", str(tmp_path / "old"), "--out", str(tmp_path / "out")]
    )
    migrate_chroma.main(
        ["import", "--in", str(tmp_path / "out"), "--db", str(tmp_path / "nueva")]
    )

    result = subprocess.run(
        [
            sys.executable,
            "-m",
            "app.search",
            "--db",
            str(tmp_path / "nueva"),
            "--book",
            "Juan",
            "--chapter",
            "3",
            "--verse",
            "16",
        ],
        cwd=ROOT,
        check=False,
        capture_output=True,
        text=True,
    )

    assert result.returncode == 0, result.stderr
    assert "Juan 3:16" in result.stdout
    assert "Οὕτως γὰρ ἠγάπησεν" in result.stdout
    assert "Porque de tal manera amó Dios" in result.stdout


def test_t1_9_store_get_filters_by_where(tmp_path):
    make_base(tmp_path / "base", marked=True)
    store = ChromaVerseStore(str(tmp_path / "base"))

    records = store.get(where={"idioma": "espanol"})

    assert [r.id for r in records] == ["Mateo_1_1_espanol"]
    assert records[0].document == "Libro de la genealogía"
    assert records[0].metadata["versiculo"] == 1


def test_t1_9_search_cli_reports_verse_not_found(tmp_path, capsys):
    make_base(tmp_path / "base", marked=True)

    code = search.main(
        [
            "--db",
            str(tmp_path / "base"),
            "--book",
            "Juan",
            "--chapter",
            "3",
            "--verse",
            "16",
        ]
    )

    assert code == 1
    captured = capsys.readouterr()
    assert "Juan 3:16 not found" in captured.err
    assert captured.out == ""

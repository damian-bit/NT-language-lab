import json

from scripts import process_data


def spanish_json(path, verses_by_chapter):
    books = [{"chapters": []} for _ in range(66)]
    books[39] = {"chapters": verses_by_chapter}
    path.parent.mkdir(parents=True)
    path.write_text(json.dumps(books), encoding="utf-8")


def test_t2_9_merge_reports_verses_present_in_only_one_language():
    spanish = {"Mateo": {1: {1: "a", 2: "b", 3: "c"}}}
    greek = {"Mateo": {1: {1: "x", 4: "y", 5: "z"}}}

    merged, skipped = process_data.merge_data(spanish, greek)

    assert [(v["capitulo"], v["versiculo"]) for v in merged] == [(1, 1)]
    assert skipped["solo griego"] == [("Mateo", 1, 4), ("Mateo", 1, 5)]
    assert skipped["solo español"] == [("Mateo", 1, 2), ("Mateo", 1, 3)]


def test_t2_9_report_names_totals_book_and_chapter(capsys):
    skipped = {
        "solo griego": [("Mateo", 1, 4), ("Mateo", 1, 5)],
        "solo español": [("Mateo", 2, 1)],
    }

    process_data.report_skipped(skipped)

    out = capsys.readouterr().out
    assert "omitidos: 3 (solo griego: 2, solo español: 1)" in out
    assert "Mateo 1: solo griego 4, 5" in out
    assert "Mateo 2: solo español 1" in out


def test_t2_9_main_without_inputs_exits_with_1(tmp_path, capsys):
    assert process_data.main(base_dir=tmp_path) == 1
    assert "es_rvr.json" in capsys.readouterr().out

    (tmp_path / "data" / "es_rvr").mkdir(parents=True)
    (tmp_path / "data" / "es_rvr" / "es_rvr.json").write_text("[]", encoding="utf-8")
    assert process_data.main(base_dir=tmp_path) == 1
    assert "greek_nt" in capsys.readouterr().out


def test_t2_9_main_with_complete_inputs_writes_the_merged_file(tmp_path, capsys):
    spanish_json(tmp_path / "data" / "es_rvr" / "es_rvr.json", [["uno", "dos", "tres"]])
    greek = tmp_path / "data" / "greek_nt"
    greek.mkdir(parents=True)
    (greek / "61-Mt-morphgnt.txt").write_text(
        "010101 N- ---NSM- Βίβλος x x x\n010102 N- ---NSM- λόγος x x x\n"
        "010104 N- ---NSM- ἀρχή x x x\n",
        encoding="utf-8",
    )

    code = process_data.main(base_dir=tmp_path)

    assert code == 0
    out = capsys.readouterr().out
    assert "omitidos: 2 (solo griego: 1, solo español: 1)" in out
    merged = json.loads((tmp_path / "data" / "nt_verses.json").read_text("utf-8"))
    assert [v["versiculo"] for v in merged] == [1, 2]

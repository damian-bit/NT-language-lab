import ast
import re
import socket
import subprocess
import sys
from pathlib import Path

import pytest

from tests.conftest import ROOT

APP = sorted((ROOT / "app").glob("*.py"))
SCRIPTS = sorted((ROOT / "scripts").glob("*.py"))


def imports_of(path):
    tree = ast.parse(path.read_text(encoding="utf-8"))
    found = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            found.update(a.name.split(".")[0] for a in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            found.add(node.module.split(".")[0])
    return found


def test_t3_15_ca21_layers_do_not_cross():
    ui_files = [ROOT / "app" / "ui.py", ROOT / "app" / "main.py", ROOT / "app.py"]
    search_files = [ROOT / "app" / n for n in ("search.py", "prompts.py", "config.py")]
    data_files = [ROOT / "app" / n for n in ("store.py", "embedder.py")]
    for path in ui_files:
        assert not imports_of(path) & {"chromadb", "requests", "sentence_transformers"}
    for path in search_files:
        assert "streamlit" not in imports_of(path), path
    for path in data_files:
        assert not imports_of(path) & {"streamlit", "requests"}, path


def test_t3_1_ca18_only_config_reads_environment():
    for path in APP + SCRIPTS:
        if path.name == "config.py":
            continue
        source = path.read_text(encoding="utf-8")
        assert "os.environ" not in source, path
        assert "os.getenv" not in source, path
        assert "environ" not in imports_of(path), path


def test_t3_9_ca5_no_bare_or_silent_except():
    ruff = Path(sys.executable).parent / "ruff"
    result = subprocess.run(
        [str(ruff), "check", "--select", "E722,BLE001", "app", "scripts"],
        check=False,
        cwd=ROOT,
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, result.stdout


def read(name):
    return (ROOT / name).read_text(encoding="utf-8")


def test_t3_18_ca30_same_port_everywhere():
    dockerfile, readme, compose = (
        read("Dockerfile"),
        read("README.md"),
        read("docker-compose.yml"),
    )
    assert "ENV PORT=7860" in dockerfile
    assert re.search(r"^EXPOSE 7860$", dockerfile, re.MULTILINE)
    assert re.search(r"^app_port: 7860$", readme, re.MULTILINE)
    assert '"8501:7860"' in compose


def test_t3_19_ca31_image_and_pins():
    dockerfile = read("Dockerfile")
    assert dockerfile.startswith("FROM python:3.14-slim")
    assert re.search(r"^USER 1000$", dockerfile, re.MULTILINE)
    assert re.search(r"COPY --chown=1000:1000 chroma_db/", dockerfile)
    for name in ("requirements.txt", "requirements-dev.txt"):
        for line in read(name).splitlines():
            if line.strip() and not line.startswith("-r"):
                assert re.fullmatch(r"[A-Za-z0-9_.-]+==[0-9][^=\s]*", line), line
    dev = read("requirements-dev.txt")
    assert "pytest==9.2.0" in dev and "ruff==0.17.7" in dev


def test_t3_20_ca32_tests_run_offline():
    import os

    assert os.environ["HF_HUB_OFFLINE"] == "1"
    with pytest.raises(RuntimeError, match="network is blocked"):
        socket.socket().connect(("127.0.0.1", 9))


def test_t3_21_ca33_docs_match_code():
    readme, architecture = read("README.md"), read("ARCHITECTURE.md")
    for needle in (
        "3.14",
        "migrate_chroma.py export",
        "migrate_chroma.py import",
        "pytest",
        "7860",
    ):
        assert needle in readme, needle
    named = set(re.findall(r"app/(\w+)\.py", architecture))
    assert {"ui", "main", "search", "store", "llm", "config"} <= named
    for name in named:
        assert (ROOT / "app" / f"{name}.py").is_file(), name
    assert not (ROOT / "app" / "rag.py").exists()
    assert not (ROOT / "app" / "llm_client.py").exists()


def test_t3_22_ca34_no_remote_chroma_or_other_ports():
    files = [
        *APP,
        *SCRIPTS,
        ROOT / "app.py",
        ROOT / "Dockerfile",
        ROOT / "docker-compose.yml",
        ROOT / "README.md",
        ROOT / "ARCHITECTURE.md",
    ]
    for path in files:
        text = path.read_text(encoding="utf-8")
        assert "chromadb.HttpClient" not in text, path
        assert "chroma run" not in text, path
    assert re.findall(r"^EXPOSE (\d+)", read("Dockerfile"), re.MULTILINE) == ["7860"]
    published = re.findall(r'-\s*"?\d+:(\d+)"?', read("docker-compose.yml"))
    assert set(published) == {"7860"}

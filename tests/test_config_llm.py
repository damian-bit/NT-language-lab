import dataclasses

import pytest
import requests

from app.config import Settings, load_settings
from app.llm import LLMClient
from app.models import ConfigError, LLMBadResponse, LLMError, LLMUnavailable, Verse
from app.prompts import build_comparison_prompt


def test_t3_1_ca18_defaults_and_trailing_slash():
    s = load_settings({})
    assert s == Settings(
        chroma_db_path="./chroma_db",
        llm_base_url="",
        llm_model="Phi-3 Mini Instruct",
        llm_timeout_seconds=120,
        embedding_model="paraphrase-multilingual-MiniLM-L12-v2",
        disable_llm=False,
    )
    assert load_settings({"LLM_BASE_URL": "http://x:8080/"}).llm_base_url == (
        "http://x:8080"
    )
    with pytest.raises(dataclasses.FrozenInstanceError):
        s.llm_model = "other"  # type: ignore[misc]


@pytest.mark.parametrize("raw", ["1", "true", "TRUE", " yes ", "On"])
def test_t3_2_ca19_disable_values(raw):
    s = load_settings({"DISABLE_LLM": raw, "LLM_BASE_URL": "http://x"})
    assert s.disable_llm and not s.llm_enabled


def test_t3_2_ca19_enabled_needs_url():
    assert not load_settings({"DISABLE_LLM": "0"}).llm_enabled
    assert not load_settings({}).llm_enabled
    assert load_settings({"DISABLE_LLM": "0", "LLM_BASE_URL": "http://x"}).llm_enabled


@pytest.mark.parametrize("raw", ["abc", "0", "-5", ""])
def test_t3_3_ca20_bad_timeout(raw):
    with pytest.raises(ConfigError, match="LLM_TIMEOUT_SECONDS"):
        load_settings({"LLM_TIMEOUT_SECONDS": raw})


def test_t3_3_ca20_timeout_lower_bound_is_one():
    assert load_settings({"LLM_TIMEOUT_SECONDS": "1"}).llm_timeout_seconds == 1


def test_t3_3_ca20_good_timeout():
    assert load_settings({"LLM_TIMEOUT_SECONDS": "120"}).llm_timeout_seconds == 120


class Resp:
    def __init__(self, data=None, status=200):
        self.data = data
        self.status = status

    def raise_for_status(self):
        if self.status >= 400:
            raise requests.exceptions.HTTPError(f"HTTP {self.status}")

    def json(self):
        if self.data is None:
            raise ValueError("no json")
        return self.data


GOOD = {"choices": [{"message": {"content": "  texto  "}}]}


def client_with(monkeypatch, outcome):
    def post(url, json=None, timeout=None):
        if isinstance(outcome, Exception):
            raise outcome
        return outcome

    monkeypatch.setattr("app.llm.requests.post", post)
    return LLMClient("http://llm.test/", "m", 7)


def test_t3_4_ca3_success_strips(monkeypatch):
    assert client_with(monkeypatch, Resp(GOOD)).generate("p") == "texto"


@pytest.mark.parametrize(
    "outcome",
    [
        requests.exceptions.ConnectionError("refused"),
        requests.exceptions.Timeout("slow"),
        Resp(status=500),
    ],
)
def test_t3_4_ca3_unavailable(monkeypatch, outcome):
    with pytest.raises(LLMUnavailable) as info:
        client_with(monkeypatch, outcome).generate("p")
    assert isinstance(info.value, LLMError)


@pytest.mark.parametrize(
    "data",
    [{}, {"choices": []}, {"choices": [{"message": {"content": "  "}}]}, None],
)
def test_t3_4_ca3_bad_response(monkeypatch, data):
    with pytest.raises(LLMBadResponse):
        client_with(monkeypatch, Resp(data)).generate("p")


def test_t3_4_ca3_payload_and_url(monkeypatch):
    seen = {}

    def post(url, json=None, timeout=None):
        seen.update(url=url, json=json, timeout=timeout)
        return Resp(GOOD)

    monkeypatch.setattr("app.llm.requests.post", post)
    client = LLMClient("http://llm.test/", "m", 7)
    client.generate("PROMPT")
    assert seen["url"] == "http://llm.test/v1/chat/completions" == client.chat_url
    assert seen["timeout"] == 7
    assert seen["json"]["messages"] == [{"role": "user", "content": "PROMPT"}]
    assert seen["json"]["stream"] is False and seen["json"]["model"] == "m"


def test_t3_6_ca4_prompt_has_context_and_instructions():
    verse = Verse("Juan", 3, 16, "GRIEGO", "ESPANOL")
    prompt = build_comparison_prompt(verse)
    assert "LIBRO: Juan" in prompt and "GRIEGO" in prompt and "ESPANOL" in prompt
    assert "Realiza una comparación lingüística" in prompt
    assert build_comparison_prompt(verse) == prompt

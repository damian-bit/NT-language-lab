import requests

from app.models import LLMBadResponse, LLMError, LLMUnavailable

__all__ = ["LLMBadResponse", "LLMClient", "LLMError", "LLMUnavailable"]


class LLMClient:
    def __init__(self, base_url: str, model: str, timeout: int) -> None:
        self.model = model
        self.timeout = timeout
        self.chat_url = f"{base_url.rstrip('/')}/v1/chat/completions"

    def generate(self, prompt: str) -> str:
        payload = {
            "model": self.model,
            "messages": [{"role": "user", "content": prompt}],
            "stream": False,
        }
        try:
            response = requests.post(self.chat_url, json=payload, timeout=self.timeout)
            response.raise_for_status()
        except requests.exceptions.RequestException as error:
            raise LLMUnavailable(str(error)) from error
        try:
            content = response.json()["choices"][0]["message"]["content"]
        except (ValueError, KeyError, IndexError, TypeError) as error:
            raise LLMBadResponse("response without choices") from error
        if not isinstance(content, str) or not content.strip():
            raise LLMBadResponse("empty response content")
        return content.strip()

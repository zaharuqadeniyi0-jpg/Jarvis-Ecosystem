from __future__ import annotations
from dataclasses import dataclass
from typing import Any, Protocol
from urllib.parse import quote
import httpx

@dataclass(frozen=True)
class ModelConfig:
    provider: str
    model: str
    base_url: str | None = None
    temperature: float = 0.4

@dataclass
class ModelReply:
    text: str
    provider: str
    model: str
    usage: dict[str, Any]

class ModelProvider(Protocol):
    async def complete(self, config: ModelConfig, messages: list[dict[str, str]]) -> ModelReply: ...

class ProviderError(RuntimeError):
    pass

class OpenAICompatibleProvider:
    """Adapter for OpenAI-compatible chat-completions APIs. Reads secrets only from env."""
    def __init__(self, api_key: str, base_url: str = "https://api.openai.com/v1", client: httpx.AsyncClient | None = None):
        if not api_key:
            raise ValueError("Provider API key is not configured")
        self.api_key, self.base_url = api_key, base_url.rstrip("/")
        self.client = client or httpx.AsyncClient(timeout=httpx.Timeout(90.0, connect=15.0))

    async def complete(self, config: ModelConfig, messages: list[dict[str, str]]) -> ModelReply:
        try:
            response = await self.client.post(
                self.base_url + "/chat/completions",
                headers={"Authorization": "Bearer " + self.api_key},
                json={"model": config.model, "messages": messages, "temperature": config.temperature},
            )
            response.raise_for_status()
            data = response.json()
            text = data["choices"][0]["message"]["content"]
            if not isinstance(text, str):
                raise ProviderError("Provider returned a non-text response")
            return ModelReply(text, config.provider, config.model, data.get("usage") or {})
        except (httpx.HTTPError, KeyError, IndexError, ValueError) as exc:
            raise ProviderError(f"OpenAI-compatible provider request failed: {exc}") from exc

class GeminiProvider:
    """Gemini Developer API adapter. Requires a Gemini API key; a consumer AI subscription is not an API key."""
    def __init__(self, api_key: str, client: httpx.AsyncClient | None = None):
        if not api_key:
            raise ValueError("Gemini API key is not configured")
        self.api_key = api_key
        self.client = client or httpx.AsyncClient(timeout=httpx.Timeout(90.0, connect=15.0))

    async def complete(self, config: ModelConfig, messages: list[dict[str, str]]) -> ModelReply:
        contents = []
        system_parts = []
        for message in messages:
            role, content = message["role"], message["content"]
            if role == "system":
                system_parts.append(content)
            else:
                contents.append({"role": "model" if role == "assistant" else "user", "parts": [{"text": content}]})
        body: dict[str, Any] = {
            "contents": contents,
            "generationConfig": {"temperature": config.temperature},
        }
        if system_parts:
            body["systemInstruction"] = {"parts": [{"text": "\n\n".join(system_parts)}]}
        url = "https://generativelanguage.googleapis.com/v1beta/models/" + quote(config.model, safe="") + ":generateContent"
        try:
            response = await self.client.post(url, params={"key": self.api_key}, json=body)
            response.raise_for_status()
            data = response.json()
            candidates = data.get("candidates") or []
            parts = candidates[0].get("content", {}).get("parts", []) if candidates else []
            text = "".join(part.get("text", "") for part in parts)
            if not text:
                raise ProviderError("Gemini returned no text candidate")
            return ModelReply(text, "gemini", config.model, data.get("usageMetadata") or {})
        except (httpx.HTTPError, KeyError, IndexError, ValueError) as exc:
            raise ProviderError(f"Gemini request failed: {exc}") from exc

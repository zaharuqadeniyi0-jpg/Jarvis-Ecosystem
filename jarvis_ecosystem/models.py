from __future__ import annotations
from dataclasses import dataclass, field
from typing import Any, Protocol
from urllib.parse import quote
import json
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
    tool_calls: list[dict[str, Any]] = field(default_factory=list)

class ModelProvider(Protocol):
    async def complete(self, config: ModelConfig, messages: list[dict[str, Any]], tools: list[dict[str, Any]] | None = None) -> ModelReply: ...

class ProviderError(RuntimeError):
    pass

class OpenAICompatibleProvider:
    """OpenAI-compatible chat completions adapter with function calling."""
    def __init__(self, api_key: str, base_url: str = "https://api.openai.com/v1", client: httpx.AsyncClient | None = None):
        if not api_key:
            raise ValueError("Provider API key is not configured")
        self.api_key, self.base_url = api_key, base_url.rstrip("/")
        self.client = client or httpx.AsyncClient(timeout=httpx.Timeout(90.0, connect=15.0))

    async def complete(self, config: ModelConfig, messages: list[dict[str, Any]], tools: list[dict[str, Any]] | None = None) -> ModelReply:
        payload: dict[str, Any] = {"model": config.model, "messages": messages, "temperature": config.temperature}
        if tools:
            payload["tools"] = [{"type":"function","function":tool} for tool in tools]
            payload["tool_choice"] = "auto"
        try:
            response = await self.client.post(self.base_url + "/chat/completions",
                headers={"Authorization":"Bearer "+self.api_key}, json=payload)
            response.raise_for_status()
            data=response.json(); message=data["choices"][0]["message"]
            calls=[]
            for call in message.get("tool_calls") or []:
                function=call.get("function") or {}
                try: arguments=json.loads(function.get("arguments") or "{}")
                except json.JSONDecodeError as exc: raise ProviderError("Model returned invalid JSON tool arguments") from exc
                if not isinstance(arguments,dict): raise ProviderError("Tool arguments must be a JSON object")
                calls.append({"id":call.get("id"),"name":function.get("name"),"arguments":arguments})
            text=message.get("content") or ""
            if not isinstance(text,str): raise ProviderError("Provider returned a non-text response")
            if not text and not calls: raise ProviderError("Provider returned neither text nor tool calls")
            return ModelReply(text,config.provider,config.model,data.get("usage") or {},calls)
        except (httpx.HTTPError,KeyError,IndexError,ValueError) as exc:
            if isinstance(exc,ProviderError): raise
            raise ProviderError(f"OpenAI-compatible provider request failed: {exc}") from exc

class GeminiProvider:
    """Gemini Developer API adapter. Requires an API key, not a consumer AI subscription."""
    def __init__(self, api_key: str, client: httpx.AsyncClient | None = None):
        if not api_key: raise ValueError("Gemini API key is not configured")
        self.api_key=api_key
        self.client=client or httpx.AsyncClient(timeout=httpx.Timeout(90.0,connect=15.0))

    async def complete(self, config: ModelConfig, messages: list[dict[str, Any]], tools: list[dict[str, Any]] | None = None) -> ModelReply:
        contents=[];system_parts=[]
        for message in messages:
            role,content=message["role"],message["content"]
            if role=="system": system_parts.append(content)
            else: contents.append({"role":"model" if role=="assistant" else "user","parts":[{"text":content}]})
        body:dict[str,Any]={"contents":contents,"generationConfig":{"temperature":config.temperature}}
        if system_parts: body["systemInstruction"]={"parts":[{"text":"\n\n".join(system_parts)}]}
        if tools:
            body["tools"]=[{"functionDeclarations":[{"name":t["name"],"description":t.get("description",""),"parameters":t.get("parameters") or {"type":"object","properties":{}}} for t in tools]}]
        url="https://generativelanguage.googleapis.com/v1beta/models/"+quote(config.model,safe="")+":generateContent"
        try:
            response=await self.client.post(url,params={"key":self.api_key},json=body)
            response.raise_for_status();data=response.json()
            candidates=data.get("candidates") or [];parts=candidates[0].get("content",{}).get("parts",[]) if candidates else []
            text="";calls=[]
            for part in parts:
                if part.get("text"):text+=part["text"]
                if part.get("functionCall"):
                    call=part["functionCall"];args=call.get("args") or {}
                    if not isinstance(args,dict):raise ProviderError("Gemini tool arguments must be an object")
                    calls.append({"id":None,"name":call.get("name"),"arguments":args})
            if not text and not calls:raise ProviderError("Gemini returned neither text nor function calls")
            return ModelReply(text,"gemini",config.model,data.get("usageMetadata") or {},calls)
        except (httpx.HTTPError,KeyError,IndexError,ValueError) as exc:
            if isinstance(exc,ProviderError):raise
            raise ProviderError(f"Gemini request failed: {exc}") from exc

class OllamaProvider:
    """Local Ollama chat API adapter; no cloud API key required."""
    def __init__(self, base_url: str = "http://127.0.0.1:11434", client: httpx.AsyncClient | None = None):
        self.base_url=base_url.rstrip("/")
        self.client=client or httpx.AsyncClient(timeout=httpx.Timeout(180.0,connect=5.0))

    async def complete(self,config:ModelConfig,messages:list[dict[str,Any]],tools:list[dict[str,Any]]|None=None)->ModelReply:
        payload:dict[str,Any]={"model":config.model,"messages":messages,"stream":False,"options":{"temperature":config.temperature}}
        if tools:payload["tools"]=[{"type":"function","function":tool} for tool in tools]
        try:
            response=await self.client.post(self.base_url+"/api/chat",json=payload)
            response.raise_for_status();data=response.json();message=data.get("message") or {}
            calls=[]
            for call in message.get("tool_calls") or []:
                function=call.get("function") or {};args=function.get("arguments") or {}
                if not isinstance(args,dict):raise ProviderError("Ollama tool arguments must be an object")
                calls.append({"id":None,"name":function.get("name"),"arguments":args})
            text=message.get("content") or ""
            if not text and not calls:raise ProviderError("Ollama returned neither text nor tool calls")
            usage={"prompt_tokens":data.get("prompt_eval_count",0),"completion_tokens":data.get("eval_count",0)}
            return ModelReply(text,"ollama",config.model,usage,calls)
        except (httpx.HTTPError,KeyError,ValueError) as exc:
            if isinstance(exc,ProviderError):raise
            raise ProviderError(f"Ollama request failed: {exc}") from exc

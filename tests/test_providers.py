import httpx
import pytest
from jarvis_ecosystem.models import GeminiProvider, ModelConfig, OpenAICompatibleProvider

@pytest.mark.asyncio
async def test_openai_compatible_adapter_parses_chat_response():
 async def handler(request):
  assert request.url.path.endswith("/chat/completions")
  return httpx.Response(200,json={"choices":[{"message":{"content":"hello"}}],"usage":{"total_tokens":3}})
 client=httpx.AsyncClient(transport=httpx.MockTransport(handler))
 provider=OpenAICompatibleProvider("test-key","https://provider.test/v1",client)
 reply=await provider.complete(ModelConfig("openai-compatible","test-model"),[{"role":"user","content":"hi"}])
 assert reply.text=="hello" and reply.usage["total_tokens"]==3
 await client.aclose()

@pytest.mark.asyncio
async def test_gemini_adapter_maps_roles_and_parses_response():
 async def handler(request):
  body=__import__("json").loads(request.content)
  assert body["contents"][0]["role"]=="user"
  assert body["contents"][1]["role"]=="model"
  return httpx.Response(200,json={"candidates":[{"content":{"parts":[{"text":"Gemini reply"}]}}],"usageMetadata":{"totalTokenCount":5}})
 client=httpx.AsyncClient(transport=httpx.MockTransport(handler))
 provider=GeminiProvider("test-key",client)
 reply=await provider.complete(ModelConfig("gemini","gemini-test"),[{"role":"user","content":"hi"},{"role":"assistant","content":"hello"}])
 assert reply.text=="Gemini reply"
 await client.aclose()

@pytest.mark.asyncio
async def test_ollama_adapter_parses_local_function_calls():
 from jarvis_ecosystem.models import OllamaProvider
 async def handler(request):
  body=__import__("json").loads(request.content)
  assert body["model"]=="qwen3:4b"
  assert body["stream"] is False
  return httpx.Response(200,json={"message":{"content":"","tool_calls":[{"function":{"name":"system.status","arguments":{}}}]},"prompt_eval_count":10,"eval_count":2})
 client=httpx.AsyncClient(transport=httpx.MockTransport(handler))
 provider=OllamaProvider("http://ollama.test",client)
 reply=await provider.complete(ModelConfig("ollama","qwen3:4b"),[{"role":"user","content":"status"}],[{"name":"system.status","description":"status","parameters":{"type":"object","properties":{}}}])
 assert reply.tool_calls[0]["name"]=="system.status"
 assert reply.usage["prompt_tokens"]==10
 await client.aclose()

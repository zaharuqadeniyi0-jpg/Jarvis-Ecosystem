import pytest
from jarvis_ecosystem.core import Store
from jarvis_ecosystem.models import ModelConfig, ModelReply
from jarvis_ecosystem.runtime import AgentRuntime

class FakeProvider:
 def __init__(self):self.calls=[]
 async def complete(self,config,messages,tools=None):
  self.calls.append((config,messages))
  return ModelReply("reply from "+config.model,config.provider,config.model,{"total_tokens":2})

def test_agent_model_configs_are_independent_and_secrets_are_not_stored(tmp_path):
 r=AgentRuntime(Store(tmp_path/"db.sqlite"))
 jarvis=r.configure("jarvis",ModelConfig("gemini","gemini-fast"))
 r.configure("vision",ModelConfig("openai-compatible","reasoner"))
 assert jarvis["provider"]=="gemini"
 assert r.get_config("vision")["model"]=="reasoner"
 assert "api_key" not in jarvis

@pytest.mark.asyncio
async def test_agent_conversations_persist_and_do_not_cross_agents(tmp_path):
 store=Store(tmp_path/"db.sqlite");r=AgentRuntime(store);fake=FakeProvider()
 r.set_provider("gemini",fake)
 r.configure("jarvis",ModelConfig("gemini","model-a"))
 r.configure("vision",ModelConfig("gemini","model-b"))
 jc=r.create_conversation("jarvis");vc=r.create_conversation("vision")
 answer=await r.chat(jc["id"],"jarvis","hello")
 assert answer["reply"]=="reply from model-a"
 assert len(r.history(jc["id"],"jarvis"))==2
 assert r.history(vc["id"],"vision")==[]
 with pytest.raises(KeyError):r.history(jc["id"],"vision")
 assert fake.calls[0][0].model=="model-a"

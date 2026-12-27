import pytest
from jarvis_ecosystem.core import Guardian, Risk, Store, Tool
from jarvis_ecosystem.gateway import ToolGateway
from jarvis_ecosystem.models import ModelConfig, ModelReply
from jarvis_ecosystem.runtime import AgentRuntime

class ToolCallingProvider:
 def __init__(self):self.n=0;self.seen_tools=[]
 async def complete(self,config,messages,tools=None):
  self.seen_tools.append(tools)
  self.n+=1
  if self.n==1:return ModelReply("",config.provider,config.model,{},[{"name":"system.status","arguments":{}}])
  assert "TOOL OUTPUT" in messages[-1]["content"]
  return ModelReply("The runtime is online.",config.provider,config.model,{})

@pytest.mark.asyncio
async def test_agent_executes_model_tool_call_through_gateway(tmp_path):
 store=Store(tmp_path/"db.sqlite");runtime=AgentRuntime(store);provider=ToolCallingProvider()
 runtime.set_provider("gemini",provider);runtime.configure("jarvis",ModelConfig("gemini","test-model"))
 gateway=ToolGateway(store,Guardian())
 gateway.register(Tool("system.status",Risk.READ,lambda:{"status":"online"},("jarvis",),"Read runtime status",{"type":"object","properties":{}}))
 runtime.set_tool_gateway(gateway)
 conversation=runtime.create_conversation("jarvis")
 result=await runtime.chat(conversation["id"],"jarvis","Check system status")
 assert result["reply"]=="The runtime is online."
 assert result["tool_calls"]==1
 assert provider.seen_tools[0][0]["name"]=="system.status"

class ApprovalRequestProvider:
 def __init__(self):self.calls=0
 async def complete(self,config,messages,tools=None):
  self.calls+=1
  if self.calls>1:raise AssertionError("Model must pause after an approval request")
  return ModelReply("",config.provider,config.model,{},[{"name":"workspace.create","arguments":{"path":"hello.txt","content":"hello"}}])

@pytest.mark.asyncio
async def test_runtime_pauses_until_owner_approves_write(tmp_path):
 store=Store(tmp_path/"db.sqlite");runtime=AgentRuntime(store);provider=ApprovalRequestProvider()
 runtime.set_provider("gemini",provider);runtime.configure("jarvis",ModelConfig("gemini","test-model"))
 gateway=ToolGateway(store,Guardian())
 gateway.register(Tool("workspace.create",Risk.CONSEQUENTIAL,lambda path,content:{"created":True},("jarvis",),"Create new file",{"type":"object","properties":{"path":{"type":"string"},"content":{"type":"string"}}}))
 runtime.set_tool_gateway(gateway);conversation=runtime.create_conversation("jarvis")
 result=await runtime.chat(conversation["id"],"jarvis","Create hello.txt")
 assert provider.calls==1
 assert "approval" in result["reply"].lower()
 assert len(gateway.pending_actions())==1

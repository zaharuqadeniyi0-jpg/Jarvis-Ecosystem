from __future__ import annotations
import os, hmac
from pathlib import Path
from typing import Any
from fastapi import BackgroundTasks, FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field
from .core import AGENTS, Council, Phase, Guardian, Risk, Store, Tool, Trust
from .gateway import ToolGateway
from .models import ModelConfig, ProviderError
from .runtime import AgentRuntime
from .council_runtime import CouncilOrchestrator
from .workspace import Workspace
from .collaboration import AgentMessenger
from .security_tools import WorkspaceSecurityScanner
from .desktop_tools import DesktopTools
from .tasks import AgentTaskManager

store=Store(Path(os.environ.get("JARVIS_DB","~/.jarvis-ecosystem/state.sqlite")).expanduser())
workspace=Workspace()
messenger=AgentMessenger(store)
security_scanner=WorkspaceSecurityScanner(workspace)
desktop=DesktopTools()
guardian=Guardian(); gateway=ToolGateway(store,guardian); council=Council(store); runtime=AgentRuntime(store); council_runtime=CouncilOrchestrator(store,runtime); task_manager=AgentTaskManager(store,runtime)
gateway.register(Tool("system.status",Risk.READ,lambda:{"status":"online","agents":list(AGENTS)},tuple(AGENTS),"Read the local runtime status",{"type":"object","properties":{},"additionalProperties":False}))
gateway.register(Tool("memory.remember",Risk.REVERSIBLE,lambda agent_id,content:store.remember(agent_id,content,Trust.AGENT),tuple(AGENTS),"Save a private memory for the calling agent",{"type":"object","properties":{"content":{"type":"string","description":"The fact or preference to remember"}},"required":["content"],"additionalProperties":False}))
gateway.register(Tool("memory.recall",Risk.READ,lambda agent_id,query="":store.recall(agent_id,query),tuple(AGENTS),"Search the calling agent's private memory",{"type":"object","properties":{"query":{"type":"string","description":"Optional text to search for"}},"additionalProperties":False}))
gateway.register(Tool("workspace.list",Risk.READ,lambda path=".":workspace.list_files(path),tuple(AGENTS),"List files and folders inside the JARVIS workspace",{"type":"object","properties":{"path":{"type":"string","description":"Relative folder path; use . for workspace root"}},"additionalProperties":False}))
gateway.register(Tool("workspace.read",Risk.READ,lambda path:workspace.read_file(path),tuple(AGENTS),"Read a UTF-8 text file inside the JARVIS workspace",{"type":"object","properties":{"path":{"type":"string","description":"Relative path to a workspace text file"}},"required":["path"],"additionalProperties":False}))
gateway.register(Tool("workspace.create",Risk.CONSEQUENTIAL,lambda path,content:workspace.create_file(path,content),tuple(AGENTS),"Create a new UTF-8 text file inside the JARVIS workspace; never overwrites existing files",{"type":"object","properties":{"path":{"type":"string","description":"Relative new file path"},"content":{"type":"string","description":"UTF-8 file content; maximum 100 KB"}},"required":["path","content"],"additionalProperties":False}))
gateway.register(Tool("workspace.update",Risk.CONSEQUENTIAL,lambda path,content,expected_sha256:workspace.update_file(path,content,expected_sha256),tuple(AGENTS),"Update an existing workspace text file only if its SHA-256 still matches; creates a backup and requires owner approval",{"type":"object","properties":{"path":{"type":"string"},"content":{"type":"string","description":"Replacement UTF-8 content; maximum 100 KB"},"expected_sha256":{"type":"string","description":"SHA-256 of the current file returned by workspace.read"}},"required":["path","content","expected_sha256"],"additionalProperties":False}))
gateway.register(Tool("agents.invite",Risk.REVERSIBLE,lambda agent_id,recipient,subject,body,proposed_time=None:messenger.invite(agent_id,recipient,subject,body,proposed_time),tuple(AGENTS),"Send an invitation to another agent; the recipient must accept, decline or propose another time",{"type":"object","properties":{"recipient":{"type":"string","enum":list(AGENTS)},"subject":{"type":"string"},"body":{"type":"string"},"proposed_time":{"type":"string"}},"required":["recipient","subject","body"],"additionalProperties":False}))
gateway.register(Tool("agents.inbox",Risk.READ,lambda agent_id,status=None:messenger.inbox(agent_id,status),tuple(AGENTS),"Read invitations and responses involving the calling agent",{"type":"object","properties":{"status":{"type":"string","enum":["pending","accepted","declined","reschedule_proposed"]}},"additionalProperties":False}))
gateway.register(Tool("security.scan_file",Risk.READ,lambda path:security_scanner.scan_file(path),("karen","ultron"),"Run heuristic static security checks on a workspace source file",{"type":"object","properties":{"path":{"type":"string","description":"Relative workspace file path"}},"required":["path"],"additionalProperties":False}))
gateway.register(Tool("security.scan_workspace",Risk.READ,lambda path=".":security_scanner.scan_workspace(path),("karen","ultron"),"Run bounded heuristic static security checks across the workspace",{"type":"object","properties":{"path":{"type":"string","description":"Relative folder path; use . for workspace root"}},"additionalProperties":False}))
gateway.register(Tool("desktop.open_app",Risk.CONSEQUENTIAL,lambda app_id:desktop.open_app(app_id),("jarvis","friday"),"Open one of the explicitly allowlisted desktop applications; requires owner approval",{"type":"object","properties":{"app_id":{"type":"string","enum":["notepad","calculator","file-manager"]}},"required":["app_id"],"additionalProperties":False}))
gateway.register(Tool("desktop.open_url",Risk.CONSEQUENTIAL,lambda url:desktop.open_url(url),("jarvis","friday"),"Open a public HTTP or HTTPS URL in the system browser; requires owner approval",{"type":"object","properties":{"url":{"type":"string","format":"uri"}},"required":["url"],"additionalProperties":False}))
runtime.set_tool_gateway(gateway)
app=FastAPI(title="JARVIS Ecosystem API",version="0.3.0")
app.add_middleware(CORSMiddleware,allow_origins=["http://127.0.0.1:5173","http://localhost:5173","tauri://localhost","http://tauri.localhost"],allow_credentials=True,allow_methods=["*"],allow_headers=["*"])

@app.middleware("http")
async def owner_token_guard(request:Request, call_next):
 token=os.environ.get("JARVIS_OWNER_TOKEN")
 if token and request.method in {"POST","PUT","PATCH","DELETE"}:
  supplied=request.headers.get("x-jarvis-token","")
  if not hmac.compare_digest(token,supplied):
   from fastapi.responses import JSONResponse
   return JSONResponse(status_code=401,content={"detail":"Owner token required"})
 return await call_next(request)

class CouncilCreate(BaseModel):
 brief:str=Field(min_length=1,max_length=12000)
 participants:list[str]=Field(min_length=1,max_length=6)
class Proposal(BaseModel):
 agent_id:str
 content:str=Field(min_length=1,max_length=20000)
class PhaseChange(BaseModel):phase:Phase
class AssignmentItem(BaseModel):
 title:str=Field(min_length=1,max_length=160)
 description:str=Field(min_length=1,max_length=12000)
 agent_id:str
class AssignmentsCreate(BaseModel):
 tasks:list[AssignmentItem]=Field(min_length=1,max_length=12)
class ToolCall(BaseModel):
 agent_id:str
 arguments:dict[str,Any]=Field(default_factory=dict)
 external_context:bool=False
 approval_id:str|None=None
 task_id:str|None=None
 step_id:str|None=None
class ModelConfigInput(BaseModel):
 provider:str
 model:str=Field(min_length=1,max_length=200)
 base_url:str|None=None
 temperature:float=Field(default=0.4,ge=0,le=2)
class ConversationCreate(BaseModel):
 title:str=Field(default="New conversation",max_length=160)
class ChatInput(BaseModel):
 content:str=Field(min_length=1,max_length=20000)
class AgentTaskCreate(BaseModel):
 title:str=Field(min_length=1,max_length=160)
 instructions:str=Field(min_length=1,max_length=12000)

@app.get("/health")
def health():return {"status":"ok","audit_chain_valid":store.verify_audit(),"agent_count":len(AGENTS)}
@app.get("/agents")
def agents():
 return [{"id":a.id,"name":a.name,"purpose":a.purpose,"default_model_profile":a.model_profile,"allowed_tools":list(a.tools),"model_config":runtime.get_config(a.id),"model_routes":runtime.get_routes(a.id)} for a in AGENTS.values()]
class AgentInvite(BaseModel):
 recipient:str
 subject:str=Field(min_length=1,max_length=160)
 body:str=Field(min_length=1,max_length=12000)
 proposed_time:str|None=None
class AgentResponse(BaseModel):
 agent_id:str
 response:str
 reply:str=""
 proposed_time:str|None=None

@app.get("/agents/{agent_id}/messages")
def agent_messages(agent_id:str,status:str|None=None):
 try:return messenger.inbox(agent_id,status)
 except ValueError as e:raise HTTPException(400,str(e)) from e
@app.post("/agents/{sender}/messages",status_code=201)
def send_agent_invite(sender:str,body:AgentInvite):
 try:return messenger.invite(sender,body.recipient,body.subject,body.body,body.proposed_time)
 except ValueError as e:raise HTTPException(400,str(e)) from e
@app.post("/agent-messages/{message_id}/respond")
def respond_agent_invite(message_id:str,body:AgentResponse):
 try:return messenger.respond(message_id,body.agent_id,body.response,body.reply,body.proposed_time)
 except KeyError as e:raise HTTPException(404,str(e)) from e
 except PermissionError as e:raise HTTPException(403,str(e)) from e
 except ValueError as e:raise HTTPException(400,str(e)) from e
@app.get("/agents/{agent_id}/tasks")
def list_agent_tasks(agent_id:str,limit:int=50):
 try:return task_manager.list(agent_id,limit)
 except ValueError as e:raise HTTPException(404,str(e)) from e
@app.post("/agents/{agent_id}/tasks",status_code=202)
async def create_agent_task(agent_id:str,body:AgentTaskCreate,background_tasks:BackgroundTasks):
 try:
  task=task_manager.create(agent_id,body.title,body.instructions)
  background_tasks.add_task(task_manager.run,task["id"])
  return task
 except ValueError as e:raise HTTPException(400,str(e)) from e
@app.get("/agent-tasks/{task_id}")
def get_agent_task(task_id:str):
 try:return task_manager.get(task_id)
 except KeyError as e:raise HTTPException(404,str(e)) from e
@app.post("/agent-tasks/{task_id}/resume",status_code=202)
async def resume_agent_task(task_id:str,background_tasks:BackgroundTasks):
 try:
  task=task_manager.get(task_id)
  if task["status"]!="awaiting_approval":raise HTTPException(409,"Only tasks waiting for owner approval can be resumed")
  background_tasks.add_task(task_manager.run,task_id)
  return {"queued":True,"task_id":task_id}
 except KeyError as e:raise HTTPException(404,str(e)) from e
@app.get("/agents/{agent_id}/model")
def get_agent_model(agent_id:str):
 if agent_id not in AGENTS:raise HTTPException(404,"Unknown agent")
 return runtime.get_config(agent_id)
@app.put("/agents/{agent_id}/model")
def set_agent_model(agent_id:str,body:ModelConfigInput):
 try:return runtime.configure(agent_id,ModelConfig(body.provider,body.model,body.base_url,body.temperature))
 except ValueError as e:raise HTTPException(400,str(e)) from e
@app.get("/agents/{agent_id}/conversations")
def list_conversations(agent_id:str,limit:int=50):
 try:return runtime.list_conversations(agent_id,limit)
 except ValueError as e:raise HTTPException(404,str(e)) from e
@app.get("/agents/{agent_id}/models/routes")
def get_agent_model_routes(agent_id:str):
 try:return runtime.get_routes(agent_id)
 except ValueError as e:raise HTTPException(404,str(e)) from e
@app.put("/agents/{agent_id}/models/routes/{task_type}")
def set_agent_model_route(agent_id:str,task_type:str,body:ModelConfigInput):
 try:return runtime.configure_route(agent_id,task_type,ModelConfig(body.provider,body.model,body.base_url,body.temperature))
 except ValueError as e:raise HTTPException(400,str(e)) from e
@app.post("/agents/{agent_id}/conversations",status_code=201)
def create_conversation(agent_id:str,body:ConversationCreate):
 try:return runtime.create_conversation(agent_id,body.title)
 except ValueError as e:raise HTTPException(404,str(e)) from e
@app.get("/agents/{agent_id}/conversations/{conversation_id}/messages")
def history(agent_id:str,conversation_id:str,limit:int=40):
 try:return runtime.history(conversation_id,agent_id,limit)
 except KeyError as e:raise HTTPException(404,str(e)) from e
@app.post("/agents/{agent_id}/conversations/{conversation_id}/messages")
async def chat(agent_id:str,conversation_id:str,body:ChatInput):
 try:return await runtime.chat(conversation_id,agent_id,body.content)
 except KeyError as e:raise HTTPException(404,str(e)) from e
 except ValueError as e:raise HTTPException(400,str(e)) from e
 except ProviderError as e:raise HTTPException(503,str(e)) from e
@app.get("/tools")
def list_tools():return [{"name":t.name,"risk":t.risk.value,"allowed_agents":list(t.agents)} for t in gateway.tools.values()]
@app.post("/councils",status_code=201)
def create_council(body:CouncilCreate):
 try:return council.create(body.brief,body.participants)
 except ValueError as e:raise HTTPException(400,str(e)) from e
@app.post("/councils/{cid}/run")
async def run_council(cid:str):
 try:return await council_runtime.run_independent_and_review(cid)
 except KeyError as e:raise HTTPException(404,str(e)) from e
 except ValueError as e:raise HTTPException(400,str(e)) from e
 except ProviderError as e:raise HTTPException(503,str(e)) from e
@app.get("/councils/{cid}")
def get_council(cid:str):
 try:return council.get(cid)
 except KeyError as e:raise HTTPException(404,str(e)) from e
@app.post("/councils/{cid}/phase")
def advance(cid:str,body:PhaseChange):
 try:return council.advance(cid,body.phase)
 except (KeyError,ValueError) as e:raise HTTPException(400,str(e)) from e
@app.post("/councils/{cid}/proposals",status_code=201)
def submit(cid:str,body:Proposal):
 try:return council.submit(cid,body.agent_id,body.content)
 except (KeyError,ValueError) as e:raise HTTPException(400,str(e)) from e
@app.get("/councils/{cid}/proposals")
def proposals(cid:str):
 try:return council.proposals(cid)
 except (KeyError,ValueError) as e:raise HTTPException(400,str(e)) from e
@app.get("/guardian/status")
def guardian_status():return {"stopped":guardian.stopped}

@app.get("/guardian/pending")
def pending_actions():
 return gateway.pending_actions()
@app.get("/councils/{cid}/assignments")
def list_council_assignments(cid:str):
 try:council.get(cid);return council_runtime.list_assignments(cid)
 except KeyError as e:raise HTTPException(404,str(e)) from e
@app.post("/councils/{cid}/assignments",status_code=201)
def create_council_assignments(cid:str,body:AssignmentsCreate):
 try:return council_runtime.create_assignments(cid,[t.model_dump() for t in body.tasks])
 except KeyError as e:raise HTTPException(404,str(e)) from e
 except ValueError as e:raise HTTPException(400,str(e)) from e
@app.post("/councils/{cid}/execute")
async def execute_council_assignments(cid:str):
 try:return await council_runtime.execute_assignments(cid)
 except KeyError as e:raise HTTPException(404,str(e)) from e
 except ValueError as e:raise HTTPException(400,str(e)) from e
 except ProviderError as e:raise HTTPException(503,str(e)) from e
@app.post("/councils/{cid}/assignments/{assignment_id}/retry")
def retry_council_assignment(cid:str,assignment_id:str):
 try:return council_runtime.retry_assignment(cid,assignment_id)
 except KeyError as e:raise HTTPException(404,str(e)) from e
 except ValueError as e:raise HTTPException(409,str(e)) from e
@app.post("/councils/{cid}/finalize")
async def finalize_council(cid:str):
 try:return await council_runtime.finalize(cid)
 except KeyError as e:raise HTTPException(404,str(e)) from e
 except ValueError as e:raise HTTPException(400,str(e)) from e
 except ProviderError as e:raise HTTPException(503,str(e)) from e
@app.post("/guardian/pending/{pending_id}/approve")
def approve_pending(pending_id:str):
 try:return gateway.approve_pending(pending_id)
 except KeyError as e:raise HTTPException(404,str(e)) from e
 except ValueError as e:raise HTTPException(409,str(e)) from e
@app.post("/guardian/pending/{pending_id}/reject")
def reject_pending(pending_id:str):
 try:return gateway.reject_pending(pending_id)
 except KeyError as e:raise HTTPException(404,str(e)) from e
 except ValueError as e:raise HTTPException(409,str(e)) from e
@app.post("/guardian/stop")
def stop():guardian.stop();store.audit("guardian.emergency_stop",{"source":"owner_api"});return {"stopped":True}
@app.post("/guardian/resume")
def resume():guardian.resume();store.audit("guardian.resumed",{"source":"owner_api"});return {"stopped":False}
@app.post("/tools/{name:path}")
def invoke(name:str,body:ToolCall):
 if body.agent_id not in AGENTS:raise HTTPException(400,"Unknown agent")
 result=gateway.invoke(name,body.arguments,body.agent_id,body.external_context,body.approval_id,body.task_id,body.step_id)
 if result.get("error")=="unknown tool":raise HTTPException(404,result["error"])
 return result

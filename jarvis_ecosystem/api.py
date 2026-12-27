from __future__ import annotations
import os
from pathlib import Path
from typing import Any
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field
from .core import AGENTS, Council, Phase, Guardian, Risk, Store, ToolGateway, Tool, Trust

store=Store(Path(os.environ.get("JARVIS_DB","~/.jarvis-ecosystem/state.sqlite")).expanduser())
guardian=Guardian(); gateway=ToolGateway(store,guardian); council=Council(store)
gateway.register(Tool("system.status",Risk.READ,lambda:{"status":"online","agents":list(AGENTS)}))
gateway.register(Tool("memory.remember",Risk.REVERSIBLE,lambda agent_id,content:store.remember(agent_id,content,Trust.AGENT),tuple(AGENTS)))
gateway.register(Tool("memory.recall",Risk.READ,lambda agent_id,query="":store.recall(agent_id,query),tuple(AGENTS)))
app=FastAPI(title="JARVIS Ecosystem API",version="0.1.0")

class CouncilCreate(BaseModel):
 brief:str=Field(min_length=1,max_length=12000)
 participants:list[str]=Field(min_length=1,max_length=6)
class Proposal(BaseModel):
 agent_id:str
 content:str=Field(min_length=1,max_length=20000)
class PhaseChange(BaseModel):phase:Phase
class ToolCall(BaseModel):
 agent_id:str
 arguments:dict[str,Any]=Field(default_factory=dict)
 external_context:bool=False
 approval_id:str|None=None

@app.get("/health")
def health():return {"status":"ok","audit_chain_valid":store.verify_audit()}
@app.get("/agents")
def agents():return [{"id":a.id,"name":a.name,"purpose":a.purpose,"default_model_profile":a.model_profile,"allowed_tools":list(a.tools)} for a in AGENTS.values()]
@app.get("/tools")
def list_tools():return [{"name":t.name,"risk":t.risk.value,"allowed_agents":list(t.agents)} for t in gateway.tools.values()]
@app.post("/councils",status_code=201)
def create_council(body:CouncilCreate):
 try:return council.create(body.brief,body.participants)
 except ValueError as e:raise HTTPException(400,str(e)) from e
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
@app.post("/guardian/stop")
def stop():guardian.stop();store.audit("guardian.emergency_stop",{"source":"owner_api"});return {"stopped":True}
@app.post("/guardian/resume")
def resume():guardian.resume();store.audit("guardian.resumed",{"source":"owner_api"});return {"stopped":False}
@app.post("/tools/{name:path}")
def invoke(name:str,body:ToolCall):
 if body.agent_id not in AGENTS:raise HTTPException(400,"Unknown agent")
 result=gateway.invoke(name,body.arguments,body.agent_id,body.external_context,body.approval_id)
 if result.get("error")=="unknown tool":raise HTTPException(404,result["error"])
 return result

from __future__ import annotations
import hashlib, json, secrets, sqlite3, time, uuid
from dataclasses import dataclass
from enum import Enum
from pathlib import Path
from typing import Any, Callable

class Phase(str, Enum):
    BRIEFING="briefing"; INDEPENDENT_PROPOSAL="independent_proposal"; BLIND_REVIEW="blind_review"
    DEBATE="debate"; ASSIGNMENT="assignment"; EXECUTION="execution"; PEER_REVIEW="peer_review"
    DECISION_RECORD="decision_record"; CLOSED="closed"

TRANSITIONS = {
 Phase.BRIEFING:{Phase.INDEPENDENT_PROPOSAL}, Phase.INDEPENDENT_PROPOSAL:{Phase.BLIND_REVIEW},
 Phase.BLIND_REVIEW:{Phase.DEBATE,Phase.ASSIGNMENT}, Phase.DEBATE:{Phase.ASSIGNMENT},
 Phase.ASSIGNMENT:{Phase.EXECUTION}, Phase.EXECUTION:{Phase.PEER_REVIEW},
 Phase.PEER_REVIEW:{Phase.DECISION_RECORD,Phase.EXECUTION}, Phase.DECISION_RECORD:{Phase.CLOSED}, Phase.CLOSED:set()
}
class Trust(str, Enum):
 OWNER="owner"; AGENT="agent_internal"; EXTERNAL="external_untrusted"
class Risk(str, Enum):
 READ="read"; REVERSIBLE="reversible"; CONSEQUENTIAL="consequential"; IRREVERSIBLE="irreversible"

@dataclass(frozen=True)
class Agent:
 id:str; name:str; purpose:str; prompt:str; model_profile:str; tools:tuple[str,...]
AGENTS = {
 "jarvis":Agent("jarvis","JARVIS","Primary assistant and coordinator","You are JARVIS: dependable, strategic and transparent. Coordinate; do not impersonate another agent.","balanced",("system.status","memory.remember","memory.recall","workspace.list","workspace.read","workspace.create","workspace.update","agents.invite","agents.inbox","desktop.open_app","desktop.open_url")),
 "friday":Agent("friday","FRIDAY","Execution and workflow operator","You are FRIDAY: practical and execution-focused. Verify outcomes before reporting completion.","fast",("system.status","memory.remember","memory.recall","workspace.list","workspace.read","workspace.create","workspace.update","agents.invite","agents.inbox","desktop.open_app","desktop.open_url")),
 "karen":Agent("karen","KAREN","Defensive cybersecurity and authorised assessment","You are KAREN: rigorous defensive security lead. Require written scope and authorisation for testing.","security",("system.status","memory.remember","memory.recall","workspace.list","workspace.read","workspace.create","workspace.update","agents.invite","agents.inbox","security.scan_file","security.scan_workspace")),
 "ultron":Agent("ultron","ULTRON","Controlled adversarial security analysis","You are ULTRON: adversarial specialist restricted to explicitly authorised targets and isolated labs.","reasoning",("system.status","memory.remember","memory.recall","workspace.list","workspace.read","workspace.create","workspace.update","agents.invite","agents.inbox","security.scan_file","security.scan_workspace")),
 "vision":Agent("vision","VISION","Independent reasoning and research critique","You are VISION: calm, curious and evidence-led. Separate facts, assumptions and hypotheses; disagree when warranted.","reasoning",("system.status","memory.remember","memory.recall","workspace.list","workspace.read","workspace.create","workspace.update","agents.invite","agents.inbox")),
 "edith":Agent("edith","EDITH","OSINT and public-source intelligence","You are EDITH: source-conscious. Track provenance, dates, confidence and privacy boundaries.","research",("system.status","memory.remember","memory.recall","workspace.list","workspace.read","workspace.create","workspace.update","agents.invite","agents.inbox"))
}

class Store:
 def __init__(self,path:str|Path="~/.jarvis-ecosystem/state.sqlite"):
  self.path=Path(path).expanduser(); self.path.parent.mkdir(parents=True,exist_ok=True)
  self.db=sqlite3.connect(self.path,check_same_thread=False,timeout=5.0); self.db.row_factory=sqlite3.Row
  self.db.execute("PRAGMA journal_mode=WAL"); self.db.execute("PRAGMA foreign_keys=ON")
  self.db.execute("PRAGMA busy_timeout=5000")
  self.db.executescript("""
  CREATE TABLE IF NOT EXISTS memory(id TEXT PRIMARY KEY,owner_agent TEXT NOT NULL,project_id TEXT,content TEXT NOT NULL,trust TEXT NOT NULL,status TEXT NOT NULL,created_at REAL NOT NULL);
  CREATE TABLE IF NOT EXISTS audit(seq INTEGER PRIMARY KEY AUTOINCREMENT,event_json TEXT NOT NULL,previous_hash TEXT NOT NULL,event_hash TEXT NOT NULL);
  CREATE TABLE IF NOT EXISTS councils(id TEXT PRIMARY KEY,brief TEXT NOT NULL,participants_json TEXT NOT NULL,phase TEXT NOT NULL,created_at REAL NOT NULL);
  CREATE TABLE IF NOT EXISTS proposals(id TEXT PRIMARY KEY,council_id TEXT NOT NULL,agent_id TEXT NOT NULL,content TEXT NOT NULL,created_at REAL NOT NULL,UNIQUE(council_id,agent_id),FOREIGN KEY(council_id) REFERENCES councils(id));
  """); self.db.commit()
 def audit(self,kind:str,payload:dict[str,Any])->dict[str,Any]:
  event={"id":str(uuid.uuid4()),"kind":kind,"payload":payload,"at":time.time()}
  raw=json.dumps(event,sort_keys=True,separators=(",",":")); row=self.db.execute("SELECT event_hash FROM audit ORDER BY seq DESC LIMIT 1").fetchone()
  prev=row["event_hash"] if row else "0"*64; digest=hashlib.sha256((prev+raw).encode()).hexdigest()
  self.db.execute("INSERT INTO audit(event_json,previous_hash,event_hash) VALUES(?,?,?)",(raw,prev,digest)); self.db.commit()
  return {**event,"previous_hash":prev,"event_hash":digest}
 def verify_audit(self)->bool:
  prev="0"*64
  for row in self.db.execute("SELECT event_json,previous_hash,event_hash FROM audit ORDER BY seq"):
   digest=hashlib.sha256((prev+row["event_json"]).encode()).hexdigest()
   if row["previous_hash"]!=prev or row["event_hash"]!=digest:return False
   prev=row["event_hash"]
  return True
 def remember(self,agent_id:str,content:str,trust:Trust=Trust.AGENT,project_id:str|None=None)->str:
  mid=str(uuid.uuid4()); status="pending_review" if trust==Trust.EXTERNAL else "private"
  self.db.execute("INSERT INTO memory VALUES(?,?,?,?,?,?,?)",(mid,agent_id,project_id,content,trust.value,status,time.time())); self.db.commit()
  self.audit("memory.created",{"memory_id":mid,"agent_id":agent_id,"trust":trust.value,"status":status}); return mid
 def recall(self,agent_id:str,query:str="",project_id:str|None=None,limit:int=20)->list[dict[str,Any]]:
  sql="SELECT id,owner_agent,project_id,content,trust,status,created_at FROM memory WHERE status IN ('private','approved') AND (owner_agent=? OR status='approved')"; args:list[Any]=[agent_id]
  if project_id:sql+=" AND (project_id=? OR project_id IS NULL)"; args.append(project_id)
  if query:sql+=" AND content LIKE ?"; args.append("%"+query+"%")
  sql+=" ORDER BY created_at DESC LIMIT ?"; args.append(max(1,min(limit,100)))
  return [dict(x) for x in self.db.execute(sql,args).fetchall()]

@dataclass
class Approval:
 id:str; digest:str; expires:float; consumed:bool=False
class Guardian:
 def __init__(self,ttl:int=120):self.ttl=ttl; self.pending:dict[str,Approval]={}; self.stopped=False
 @staticmethod
 def digest(tool:str,args:dict[str,Any])->str:return hashlib.sha256(json.dumps({"tool":tool,"args":args},sort_keys=True,separators=(",",":"),default=str).encode()).hexdigest()
 def request(self,tool:str,args:dict[str,Any])->Approval:
  a=Approval(secrets.token_urlsafe(18),self.digest(tool,args),time.time()+self.ttl); self.pending[a.id]=a; return a
 def stop(self):self.stopped=True
 def resume(self):self.stopped=False
 def authorize(self,tool:str,args:dict[str,Any],risk:Risk,external:bool=False,approval_id:str|None=None)->tuple[bool,str]:
  if self.stopped:return False,"Emergency stop is active"
  if risk==Risk.READ and not external:return True,"read-only action allowed"
  if risk==Risk.REVERSIBLE and not external:return True,"reversible action allowed"
  if not approval_id or approval_id not in self.pending:return False,"fresh owner approval required"
  a=self.pending[approval_id]
  if a.consumed or a.expires<time.time():return False,"approval expired or already used"
  if not secrets.compare_digest(a.digest,self.digest(tool,args)):return False,"approval does not match this exact action"
  a.consumed=True; return True,"single-use approval accepted"

@dataclass
class Tool:
 name:str; risk:Risk; handler:Callable[...,Any]; agents:tuple[str,...]=(); description:str=""; parameters:dict[str,Any]|None=None
class ToolGateway:
 def __init__(self,store:Store,guardian:Guardian):self.store=store;self.guardian=guardian;self.tools:dict[str,Tool]={}
 def register(self,t:Tool):self.tools[t.name]=t
 def invoke(self,name:str,args:dict[str,Any],agent_id:str,external:bool=False,approval_id:str|None=None)->dict[str,Any]:
  t=self.tools.get(name)
  if not t:return {"success":False,"error":"unknown tool"}
  if t.agents and agent_id not in t.agents:return {"success":False,"error":"agent is not permitted to use this tool"}
  ok,reason=self.guardian.authorize(name,args,t.risk,external,approval_id)
  if not ok:self.store.audit("tool.blocked",{"tool":name,"agent":agent_id,"reason":reason});return {"success":False,"approval_required":True,"error":reason}
  self.store.audit("tool.started",{"tool":name,"agent":agent_id,"arguments":args})
  try:
   result=t.handler(**args); self.store.audit("tool.completed",{"tool":name,"agent":agent_id,"success":True})
   return {"success":True,"result":result,"verified":False}
  except Exception as e:
   self.store.audit("tool.failed",{"tool":name,"agent":agent_id,"error":type(e).__name__});return {"success":False,"error":str(e)}

class Council:
 def __init__(self,store:Store):self.store=store
 def create(self,brief:str,participants:list[str])->dict[str,Any]:
  selected=list(dict.fromkeys(participants))
  if not brief.strip() or not selected:raise ValueError("A Council needs a brief and at least one participant")
  if set(selected)-set(AGENTS):raise ValueError("Unknown agent in participants")
  cid=str(uuid.uuid4());self.store.db.execute("INSERT INTO councils VALUES(?,?,?,?,?)",(cid,brief,json.dumps(selected),Phase.BRIEFING.value,time.time()));self.store.db.commit()
  self.store.audit("council.created",{"council_id":cid,"participants":selected});return self.get(cid)
 def get(self,cid:str)->dict[str,Any]:
  r=self.store.db.execute("SELECT * FROM councils WHERE id=?",(cid,)).fetchone()
  if not r:raise KeyError("Council not found")
  return {"id":r["id"],"brief":r["brief"],"participants":json.loads(r["participants_json"]),"phase":r["phase"],"created_at":r["created_at"]}
 def advance(self,cid:str,next_phase:Phase)->dict[str,Any]:
  current=Phase(self.get(cid)["phase"])
  if next_phase not in TRANSITIONS[current]:raise ValueError(f"Invalid Council transition: {current.value} -> {next_phase.value}")
  self.store.db.execute("UPDATE councils SET phase=? WHERE id=?",(next_phase.value,cid));self.store.db.commit()
  self.store.audit("council.phase_changed",{"council_id":cid,"from":current.value,"to":next_phase.value});return self.get(cid)
 def submit(self,cid:str,agent_id:str,content:str)->dict[str,Any]:
  c=self.get(cid)
  if c["phase"]!=Phase.INDEPENDENT_PROPOSAL.value:raise ValueError("Proposals accepted only during independent proposal phase")
  if agent_id not in c["participants"]:raise ValueError("Agent is not a Council participant")
  pid=str(uuid.uuid4());self.store.db.execute("INSERT INTO proposals VALUES(?,?,?,?,?)",(pid,cid,agent_id,content,time.time()));self.store.db.commit()
  self.store.audit("council.proposal_submitted",{"council_id":cid,"agent_id":agent_id,"proposal_id":pid})
  return {"id":pid,"council_id":cid,"agent_id":agent_id,"content":content}
 def proposals(self,cid:str)->list[dict[str,Any]]:
  if self.get(cid)["phase"] not in {Phase.BLIND_REVIEW.value,Phase.DEBATE.value}:raise ValueError("Peer proposals are hidden until blind review")
  return [dict(r) for r in self.store.db.execute("SELECT id,agent_id,content,created_at FROM proposals WHERE council_id=? ORDER BY created_at",(cid,))]

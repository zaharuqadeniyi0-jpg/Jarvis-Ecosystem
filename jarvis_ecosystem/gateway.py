from __future__ import annotations
import hashlib, json, time, uuid
from typing import Any
from .core import Guardian, Store, Tool, ToolGateway as BaseToolGateway

class ToolGateway(BaseToolGateway):
    """Governed gateway with durable idempotency and owner approval queue."""
    def __init__(self, store: Store, guardian: Guardian):
        super().__init__(store, guardian)
        self.store.db.executescript("""
        CREATE TABLE IF NOT EXISTS tool_invocations(
          idempotency_key TEXT PRIMARY KEY, task_id TEXT NOT NULL, step_id TEXT NOT NULL,
          tool_name TEXT NOT NULL, args_hash TEXT NOT NULL, status TEXT NOT NULL,
          result_json TEXT, started_at REAL NOT NULL, updated_at REAL NOT NULL
        );
        CREATE TABLE IF NOT EXISTS pending_actions(
          pending_id TEXT PRIMARY KEY, task_id TEXT NOT NULL, step_id TEXT NOT NULL,
          tool_name TEXT NOT NULL, arguments_json TEXT NOT NULL, agent_id TEXT NOT NULL,
          external_context INTEGER NOT NULL, status TEXT NOT NULL,
          created_at REAL NOT NULL, updated_at REAL NOT NULL
        );
        """)
        self.store.db.commit()

    @staticmethod
    def _key(task_id: str, step_id: str, tool_name: str, args: dict[str, Any]) -> tuple[str, str]:
        canonical=json.dumps(args,sort_keys=True,separators=(",",":"),default=str)
        args_hash=hashlib.sha256(canonical.encode()).hexdigest()
        material="|".join((task_id,step_id,tool_name,args_hash))
        return hashlib.sha256(material.encode()).hexdigest(),args_hash

    def invoke(self,name:str,args:dict[str,Any],agent_id:str,external:bool=False,
               approval_id:str|None=None,task_id:str|None=None,step_id:str|None=None)->dict[str,Any]:
        spec=self.tools.get(name)
        if name.startswith(("memory.","agents.")):
            if "agent_id" in args and args["agent_id"]!=agent_id:
                return {"success":False,"error":"agent-scoped tools cannot act as another agent"}
            args={**args,"agent_id":agent_id}
        if not spec:return {"success":False,"error":"unknown tool"}
        needs_ledger=spec.risk.value in {"consequential","irreversible"}
        if bool(task_id)!=bool(step_id):return {"success":False,"error":"task_id and step_id must be supplied together"}
        if needs_ledger and not(task_id and step_id):
            return {"success":False,"error":"task_id and step_id are required for consequential or irreversible actions"}
        key=None
        if task_id and step_id:
            key,args_hash=self._key(task_id,step_id,name,args)
            prior=self.store.db.execute("SELECT status,result_json,args_hash FROM tool_invocations WHERE idempotency_key=?",(key,)).fetchone()
            if prior:
                if prior["args_hash"]!=args_hash:return {"success":False,"error":"idempotency key collision; reconcile manually"}
                if prior["status"]=="completed":return {"success":True,"result":json.loads(prior["result_json"]),"cached":True,"verified":False}
                return {"success":False,"error":"previous execution is in-flight or ambiguous; reconcile downstream state before retrying","reconciliation_required":True}
            now=time.time()
            self.store.db.execute("INSERT INTO tool_invocations VALUES(?,?,?,?,?,?,?,?,?)",(key,task_id,step_id,name,args_hash,"in_flight",None,now,now))
            self.store.db.commit()
        result=super().invoke(name,args,agent_id,external,approval_id)
        if key:
            if result.get("approval_required"):
                self.store.db.execute("DELETE FROM tool_invocations WHERE idempotency_key=?",(key,))
                pending_id=str(uuid.uuid4());now=time.time()
                self.store.db.execute("INSERT INTO pending_actions VALUES(?,?,?,?,?,?,?,?,?,?)",
                    (pending_id,task_id,step_id,name,json.dumps(args,ensure_ascii=False),agent_id,int(external),"pending",now,now))
                result["pending_action_id"]=pending_id
            elif result.get("success"):
                self.store.db.execute("UPDATE tool_invocations SET status='completed',result_json=?,updated_at=? WHERE idempotency_key=?",
                    (json.dumps(result.get("result"),default=str),time.time(),key))
            else:
                self.store.db.execute("UPDATE tool_invocations SET status='unknown',updated_at=? WHERE idempotency_key=?",(time.time(),key))
            self.store.db.commit()
        return result

    def pending_actions(self)->list[dict[str,Any]]:
        rows=self.store.db.execute("SELECT pending_id,task_id,step_id,tool_name,arguments_json,agent_id,status,created_at FROM pending_actions WHERE status='pending' ORDER BY created_at").fetchall()
        return [{"pending_id":r["pending_id"],"task_id":r["task_id"],"step_id":r["step_id"],"tool_name":r["tool_name"],"arguments":json.loads(r["arguments_json"]),"agent_id":r["agent_id"],"status":r["status"],"created_at":r["created_at"]} for r in rows]

    def approve_pending(self,pending_id:str)->dict[str,Any]:
        row=self.store.db.execute("SELECT * FROM pending_actions WHERE pending_id=?",(pending_id,)).fetchone()
        if not row:raise KeyError("Pending action not found")
        if row["status"]!="pending":raise ValueError("Pending action is no longer awaiting approval")
        claimed=self.store.db.execute("UPDATE pending_actions SET status='approving',updated_at=? WHERE pending_id=? AND status='pending'",(time.time(),pending_id))
        self.store.db.commit()
        if claimed.rowcount!=1:raise ValueError("Pending action was already claimed")
        args=json.loads(row["arguments_json"])
        approval=self.guardian.request(row["tool_name"],args)
        result=self.invoke(row["tool_name"],args,row["agent_id"],bool(row["external_context"]),approval.id,row["task_id"],row["step_id"])
        status="executed" if result.get("success") else "unknown"
        self.store.db.execute("UPDATE pending_actions SET status=?,updated_at=? WHERE pending_id=?",(status,time.time(),pending_id))
        self.store.db.commit()
        self.store.audit("tool.owner_approval",{"pending_id":pending_id,"tool":row["tool_name"],"agent_id":row["agent_id"],"success":bool(result.get("success"))})
        return result

    def reject_pending(self,pending_id:str)->dict[str,Any]:
        row=self.store.db.execute("SELECT status FROM pending_actions WHERE pending_id=?",(pending_id,)).fetchone()
        if not row:raise KeyError("Pending action not found")
        if row["status"]!="pending":raise ValueError("Pending action is no longer awaiting a decision")
        self.store.db.execute("UPDATE pending_actions SET status='rejected',updated_at=? WHERE pending_id=?",(time.time(),pending_id))
        self.store.db.commit()
        self.store.audit("tool.owner_rejected",{"pending_id":pending_id})
        return {"rejected":True}

from __future__ import annotations
import json,time,uuid
from typing import Any
from .core import AGENTS,Store

class AgentMessenger:
    """Persistent invitations and agent-to-agent responses; invitations never imply consent."""
    def __init__(self,store:Store):
        self.store=store
        self.store.db.execute("""
        CREATE TABLE IF NOT EXISTS agent_messages(
          id TEXT PRIMARY KEY,sender TEXT NOT NULL,recipient TEXT NOT NULL,
          subject TEXT NOT NULL,body TEXT NOT NULL,proposed_time TEXT,
          status TEXT NOT NULL,reply TEXT,reply_time TEXT,created_at REAL NOT NULL,updated_at REAL NOT NULL
        )""")
        self.store.db.commit()

    def invite(self,sender:str,recipient:str,subject:str,body:str,proposed_time:str|None=None)->dict[str,Any]:
        if sender not in AGENTS or recipient not in AGENTS:raise ValueError("Unknown agent")
        if sender==recipient:raise ValueError("An agent cannot invite itself")
        if not subject.strip() or len(subject)>160:raise ValueError("Subject must contain 1 to 160 characters")
        if not body.strip() or len(body)>12000:raise ValueError("Message must contain 1 to 12000 characters")
        mid=str(uuid.uuid4());now=time.time()
        self.store.db.execute("INSERT INTO agent_messages VALUES(?,?,?,?,?,?,?,?,?,?,?)",
            (mid,sender,recipient,subject,body,proposed_time,"pending",None,None,now,now))
        self.store.db.commit()
        self.store.audit("agent.invitation_sent",{"message_id":mid,"sender":sender,"recipient":recipient})
        return self.get(mid)

    def get(self,message_id:str)->dict[str,Any]:
        row=self.store.db.execute("SELECT * FROM agent_messages WHERE id=?",(message_id,)).fetchone()
        if not row:raise KeyError("Agent message not found")
        return dict(row)

    def inbox(self,agent_id:str,status:str|None=None,limit:int=50)->list[dict[str,Any]]:
        if agent_id not in AGENTS:raise ValueError("Unknown agent")
        sql="SELECT * FROM agent_messages WHERE (recipient=? OR sender=?)";args:list[Any]=[agent_id,agent_id]
        if status:
            if status not in {"pending","accepted","declined","reschedule_proposed"}:raise ValueError("Invalid message status")
            sql+=" AND status=?";args.append(status)
        sql+=" ORDER BY created_at DESC LIMIT ?";args.append(max(1,min(limit,100)))
        return [dict(r) for r in self.store.db.execute(sql,args).fetchall()]

    def respond(self,message_id:str,recipient:str,response:str,reply:str="",proposed_time:str|None=None)->dict[str,Any]:
        row=self.store.db.execute("SELECT * FROM agent_messages WHERE id=?",(message_id,)).fetchone()
        if not row:raise KeyError("Agent message not found")
        if row["recipient"]!=recipient:raise PermissionError("Only the invited agent can respond")
        if row["status"]!="pending":raise ValueError("Invitation is no longer pending")
        if response not in {"accept","decline","reschedule"}:raise ValueError("Response must be accept, decline or reschedule")
        if response=="reschedule" and not proposed_time:raise ValueError("A proposed time is required to reschedule")
        status={"accept":"accepted","decline":"declined","reschedule":"reschedule_proposed"}[response]
        self.store.db.execute("UPDATE agent_messages SET status=?,reply=?,reply_time=?,updated_at=? WHERE id=? AND status='pending'",
            (status,reply[:4000],proposed_time,time.time(),message_id))
        self.store.db.commit()
        self.store.audit("agent.invitation_responded",{"message_id":message_id,"recipient":recipient,"status":status})
        return self.get(message_id)

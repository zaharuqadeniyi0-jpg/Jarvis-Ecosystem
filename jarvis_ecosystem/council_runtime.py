from __future__ import annotations
import asyncio, json, time, uuid
from typing import Any
from .core import Council, Phase, Store
from .models import ModelConfig, ProviderError
from .runtime import AgentRuntime

class CouncilOrchestrator:
    """Runs isolated proposals first, then anonymised peer review in parallel."""
    def __init__(self, store: Store, runtime: AgentRuntime):
        self.store, self.runtime, self.council = store, runtime, Council(store)
        self.store.db.executescript("""
        CREATE TABLE IF NOT EXISTS council_debates(
          id TEXT PRIMARY KEY,council_id TEXT NOT NULL,round_number INTEGER NOT NULL,
          agent_id TEXT NOT NULL,content TEXT NOT NULL,created_at REAL NOT NULL,
          UNIQUE(council_id,round_number,agent_id),
          FOREIGN KEY(council_id) REFERENCES councils(id)
        );
        CREATE TABLE IF NOT EXISTS council_reviews(
          id TEXT PRIMARY KEY,council_id TEXT NOT NULL,reviewer_agent TEXT NOT NULL,
          content TEXT NOT NULL,created_at REAL NOT NULL,
          UNIQUE(council_id,reviewer_agent),
          FOREIGN KEY(council_id) REFERENCES councils(id)
        );
        CREATE TABLE IF NOT EXISTS council_assignments(
          id TEXT PRIMARY KEY,council_id TEXT NOT NULL,title TEXT NOT NULL,description TEXT NOT NULL,
          assigned_agent TEXT NOT NULL,status TEXT NOT NULL,conversation_id TEXT,task_id TEXT,
          result_json TEXT,created_at REAL NOT NULL,updated_at REAL NOT NULL,
          FOREIGN KEY(council_id) REFERENCES councils(id)
        );
        CREATE TABLE IF NOT EXISTS council_assignment_reviews(
          id TEXT PRIMARY KEY,assignment_id TEXT NOT NULL,reviewer_agent TEXT NOT NULL,
          content TEXT NOT NULL,created_at REAL NOT NULL,
          UNIQUE(assignment_id,reviewer_agent),
          FOREIGN KEY(assignment_id) REFERENCES council_assignments(id)
        );
        CREATE TABLE IF NOT EXISTS council_decisions(
          council_id TEXT PRIMARY KEY,lead_agent TEXT NOT NULL,content TEXT NOT NULL,created_at REAL NOT NULL,
          FOREIGN KEY(council_id) REFERENCES councils(id)
        )""")
        self.store.db.commit()

    def create_assignments(self,council_id:str,tasks:list[dict[str,str]])->list[dict[str,Any]]:
        session=self.council.get(council_id)
        phase=Phase(session["phase"])
        if phase==Phase.DEBATE:self.council.advance(council_id,Phase.ASSIGNMENT)
        elif phase!=Phase.ASSIGNMENT:raise ValueError("Assignments can only be added after Council debate")
        if not tasks or len(tasks)>12:raise ValueError("Provide between 1 and 12 assignments")
        created=[]
        for task in tasks:
            title=str(task.get("title","")).strip()
            description=str(task.get("description","")).strip()
            agent=str(task.get("agent_id","")).strip()
            if not title or len(title)>160:raise ValueError("Task title must contain 1 to 160 characters")
            if not description or len(description)>12000:raise ValueError("Task description must contain 1 to 12000 characters")
            if agent not in session["participants"]:raise ValueError("Each task must be assigned to a Council participant")
            aid=str(uuid.uuid4());now=time.time()
            self.store.db.execute("INSERT INTO council_assignments VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                (aid,council_id,title,description,agent,"queued",None,None,None,now,now))
            created.append(aid)
        self.store.db.commit()
        self.store.audit("council.assignments_created",{"council_id":council_id,"assignment_ids":created})
        return self.list_assignments(council_id)

    def list_assignments(self,council_id:str)->list[dict[str,Any]]:
        rows=self.store.db.execute("SELECT * FROM council_assignments WHERE council_id=? ORDER BY created_at",(council_id,)).fetchall()
        return [dict(r)|{"result":json.loads(r["result_json"]) if r["result_json"] else None} for r in rows]

    async def execute_assignments(self,council_id:str)->dict[str,Any]:
        session=self.council.get(council_id)
        phase=Phase(session["phase"])
        if phase not in {Phase.ASSIGNMENT,Phase.EXECUTION}:
            raise ValueError("Council must be in assignment or execution phase")
        all_rows=self.store.db.execute("SELECT COUNT(*) AS n FROM council_assignments WHERE council_id=?",(council_id,)).fetchone()
        if all_rows["n"]==0:raise ValueError("Create at least one Council assignment before execution")
        if phase==Phase.ASSIGNMENT:
            self.council.advance(council_id,Phase.EXECUTION)
        rows=self.store.db.execute("SELECT * FROM council_assignments WHERE council_id=? AND status IN ('queued','awaiting_approval') ORDER BY created_at",(council_id,)).fetchall()
        for row in rows:
            aid=row["id"];agent=row["assigned_agent"];conversation_id=row["conversation_id"];task_id=row["task_id"] or aid
            try:
                if row["status"]=="awaiting_approval":
                    states=[r["status"] for r in self.store.db.execute("SELECT status FROM pending_actions WHERE task_id=?",(task_id,))]
                    if any(s in {"pending","approving"} for s in states):continue
                    if any(s in {"rejected","unknown"} for s in states):
                        self.store.db.execute("UPDATE council_assignments SET status='blocked',updated_at=? WHERE id=?",(time.time(),aid));self.store.db.commit();continue
                    resume_id=aid+":resume:"+str(uuid.uuid4())
                    completed_actions=[]
                    if self.runtime.gateway is not None:
                        completed_actions=[{"tool":r["tool_name"],"result":json.loads(r["result_json"]) if r["result_json"] else None}
                            for r in self.store.db.execute("SELECT tool_name,result_json FROM tool_invocations WHERE task_id=? AND status='completed' ORDER BY started_at",(task_id,))]
                    prompt="The previously requested consequential action has now been approved and executed. Its recorded results are: "+json.dumps(completed_actions,ensure_ascii=False)+" . Continue this assignment, verify the result where possible, and report what is complete and what remains. Do not repeat completed actions."
                    result=await self.runtime.chat(conversation_id,agent,prompt,task_id=resume_id)
                else:
                    if not conversation_id:
                        conv=self.runtime.create_conversation(agent,"Council task: "+row["title"])
                        conversation_id=conv["id"]
                    self.store.db.execute("UPDATE council_assignments SET status='running',conversation_id=?,task_id=?,updated_at=? WHERE id=?",(conversation_id,task_id,time.time(),aid));self.store.db.commit()
                    result=await self.runtime.chat(conversation_id,agent,row["description"],task_id=task_id)
                pending=0
                if self.runtime.gateway is not None:
                    pending=self.store.db.execute("SELECT COUNT(*) AS n FROM pending_actions WHERE task_id=? AND status IN ('pending','approving')",(result.get("task_id",task_id),)).fetchone()["n"]
                status="awaiting_approval" if pending else "completed"
                self.store.db.execute("UPDATE council_assignments SET status=?,conversation_id=?,task_id=?,result_json=?,updated_at=? WHERE id=?",
                    (status,conversation_id,result.get("task_id",task_id),json.dumps(result,ensure_ascii=False,default=str),time.time(),aid))
                self.store.db.commit()
            except Exception as exc:
                self.store.db.execute("UPDATE council_assignments SET status='failed',result_json=?,updated_at=? WHERE id=?",
                    (json.dumps({"error":str(exc)}),time.time(),aid));self.store.db.commit()
        remaining=self.store.db.execute("SELECT COUNT(*) AS n FROM council_assignments WHERE council_id=? AND status NOT IN ('completed')",(council_id,)).fetchone()["n"]
        if remaining==0 and Phase(self.council.get(council_id)["phase"])==Phase.EXECUTION:
            self.council.advance(council_id,Phase.PEER_REVIEW)
        return {"council":self.council.get(council_id),"assignments":self.list_assignments(council_id)}

    def retry_assignment(self,council_id:str,assignment_id:str)->dict[str,Any]:
        row=self.store.db.execute("SELECT * FROM council_assignments WHERE id=? AND council_id=?",(assignment_id,council_id)).fetchone()
        if not row:raise KeyError("Council assignment not found")
        if row["status"] not in {"failed","blocked"}:raise ValueError("Only failed or blocked assignments can be retried")
        if row["task_id"] and self.runtime.gateway is not None:
            states=[r["status"] for r in self.store.db.execute("SELECT status FROM pending_actions WHERE task_id=?",(row["task_id"],))]
            if any(s in {"pending","approving"} for s in states):raise ValueError("Resolve pending owner approvals before retrying")
            if "unknown" in states:raise ValueError("An earlier action has ambiguous execution state; reconcile it before retrying")
            invocations=self.store.db.execute("SELECT tool_name,status FROM tool_invocations WHERE task_id=?",(row["task_id"],)).fetchall()
            for invocation in invocations:
                spec=self.runtime.gateway.tools.get(invocation["tool_name"])
                if spec and spec.risk.value in {"consequential","irreversible"} and invocation["status"] in {"completed","in_flight","unknown"}:
                    raise ValueError("A consequential action may already have occurred; reconcile it before retrying")
        task_id=assignment_id+":retry:"+str(uuid.uuid4())
        self.store.db.execute("UPDATE council_assignments SET status='queued',task_id=?,result_json=NULL,updated_at=? WHERE id=?",(task_id,time.time(),assignment_id))
        self.store.db.commit()
        self.store.audit("council.assignment_requeued",{"council_id":council_id,"assignment_id":assignment_id})
        return dict(self.store.db.execute("SELECT * FROM council_assignments WHERE id=?",(assignment_id,)).fetchone())

    async def finalize(self,council_id:str)->dict[str,Any]:
        session=self.council.get(council_id);phase=Phase(session["phase"])
        if phase not in {Phase.EXECUTION,Phase.PEER_REVIEW,Phase.DECISION_RECORD,Phase.CLOSED}:
            raise ValueError("Council assignments must be executed before finalization")
        if phase==Phase.EXECUTION:
            pending=self.store.db.execute("SELECT COUNT(*) AS n FROM council_assignments WHERE council_id=? AND status!='completed'",(council_id,)).fetchone()["n"]
            if pending:raise ValueError("All assignments must complete before peer review")
            self.council.advance(council_id,Phase.PEER_REVIEW);phase=Phase.PEER_REVIEW
        if phase==Phase.PEER_REVIEW:
            assignments=self.list_assignments(council_id)
            participants=session["participants"]
            for assignment in assignments:
                existing={r["reviewer_agent"] for r in self.store.db.execute("SELECT reviewer_agent FROM council_assignment_reviews WHERE assignment_id=?",(assignment["id"],))}
                reviewers=[p for p in participants if p!=assignment["assigned_agent"] and p not in existing]
                async def review(agent:str,task:dict[str,Any]=assignment):
                    prompt=("PEER REVIEW THIS COMPLETED COUNCIL TASK. Assess correctness, evidence, completeness, risks and remaining work. Preserve disagreement.\n"
                    +json.dumps({"task":task["title"],"description":task["description"],"assigned_agent":task["assigned_agent"],"result":task["result"]},ensure_ascii=False))
                    return agent,await self._ask(agent,prompt)
                results=await asyncio.gather(*(review(agent) for agent in reviewers),return_exceptions=True)
                errors=[str(x) for x in results if isinstance(x,Exception)]
                for item in results:
                    if not isinstance(item,Exception):
                        agent,content=item
                        self.store.db.execute("INSERT INTO council_assignment_reviews VALUES(?,?,?,?,?)",(str(uuid.uuid4()),assignment["id"],agent,content,time.time()))
                self.store.db.commit()
                if errors:raise ProviderError("Some assignment peer reviews failed; completed reviews are saved and retry is safe: "+" | ".join(errors))
            self.council.advance(council_id,Phase.DECISION_RECORD);phase=Phase.DECISION_RECORD
        decision=self.store.db.execute("SELECT * FROM council_decisions WHERE council_id=?",(council_id,)).fetchone()
        if phase==Phase.DECISION_RECORD and not decision:
            lead="jarvis" if "jarvis" in session["participants"] else session["participants"][0]
            assignments=self.list_assignments(council_id)
            reviews=[dict(r) for r in self.store.db.execute(
                "SELECT assignment_id,reviewer_agent,content FROM council_assignment_reviews WHERE assignment_id IN (SELECT id FROM council_assignments WHERE council_id=?)",
                (council_id,)
            )]
            prompt=("Create the final Council decision record. Summarise completed work, evidence, unresolved risks, "
            "minority objections and recommended follow-up. Never invent consensus.\n"
            +json.dumps({"brief":session["brief"],"assignments":assignments,"peer_reviews":reviews},ensure_ascii=False))
            content=await self._ask(lead,prompt)
            self.store.db.execute("INSERT INTO council_decisions VALUES(?,?,?,?)",(council_id,lead,content,time.time()))
            self.store.db.commit()
            decision=self.store.db.execute("SELECT * FROM council_decisions WHERE council_id=?",(council_id,)).fetchone()
        if phase==Phase.DECISION_RECORD and Phase(self.council.get(council_id)["phase"])==Phase.DECISION_RECORD:
            self.council.advance(council_id,Phase.CLOSED)
        return {"council":self.council.get(council_id),"assignments":self.list_assignments(council_id),"decision":dict(decision) if decision else None}

    async def _ask(self, agent_id: str, instruction: str) -> str:
        task_type = "security" if agent_id in {"karen","ultron"} else ("research" if agent_id=="edith" else "reasoning")
        config_data = self.runtime.resolve_config(agent_id,task_type)
        if not config_data:
            raise ProviderError(f"No model configured for Council participant {agent_id}")
        provider_name = config_data["provider"]
        provider = self.runtime.providers.get(provider_name)
        if provider is None:
            provider = self.runtime._provider_from_env(provider_name, config_data.get("base_url"))
            self.runtime.providers[provider_name] = provider
        from .core import AGENTS
        agent = AGENTS[agent_id]
        reply = await provider.complete(
            ModelConfig(provider_name, config_data["model"], config_data.get("base_url"), float(config_data["temperature"])),
            [{"role":"system","content":agent.prompt},{"role":"user","content":instruction}],
        )
        return reply.text

    async def _run_debate_round(self, council_id: str, round_number: int) -> None:
        session=self.council.get(council_id)
        participants=session["participants"]
        proposals=self.council.proposals(council_id)
        reviews=[dict(r) for r in self.store.db.execute(
            "SELECT reviewer_agent,content FROM council_reviews WHERE council_id=? ORDER BY created_at",(council_id,)
        )]
        previous=[dict(r) for r in self.store.db.execute(
            "SELECT round_number,agent_id,content FROM council_debates WHERE council_id=? AND round_number<? ORDER BY round_number,created_at",
            (council_id,round_number)
        )]
        existing={r["agent_id"] for r in self.store.db.execute(
            "SELECT agent_id FROM council_debates WHERE council_id=? AND round_number=?",(council_id,round_number)
        )}
        todo=[agent for agent in participants if agent not in existing]
        async def contribute(agent: str):
            prompt=(
                "COUNCIL DEBATE ROUND "+str(round_number)+"\nBRIEF:\n"+session["brief"]+
                "\nPROPOSALS:\n"+json.dumps(proposals,ensure_ascii=False)+
                "\nPEER REVIEWS:\n"+json.dumps(reviews,ensure_ascii=False)+
                "\nEARLIER DEBATE:\n"+json.dumps(previous,ensure_ascii=False)+
                "\nRespond as your own agent. State what you agree with, what you challenge, evidence or tests needed, "
                "and your updated recommendation. Preserve unresolved dissent; do not pretend consensus."
            )
            return agent,await self._ask(agent,prompt)
        results=await asyncio.gather(*(contribute(agent) for agent in todo),return_exceptions=True)
        errors=[str(x) for x in results if isinstance(x,Exception)]
        for item in results:
            if not isinstance(item,Exception):
                agent,content=item
                self.store.db.execute("INSERT INTO council_debates VALUES(?,?,?,?,?,?)",
                    (str(uuid.uuid4()),council_id,round_number,agent,content,time.time()))
        self.store.db.commit()
        if errors:
            raise ProviderError("Some Council debate contributions failed; completed contributions are saved and retry is safe: "+" | ".join(errors))

    async def run_independent_and_review(self, council_id: str) -> dict[str, Any]:
        session = self.council.get(council_id)
        participants = session["participants"]
        phase = Phase(session["phase"])
        if phase == Phase.BRIEFING:
            missing = [agent for agent in participants if not self.runtime.get_config(agent)]
            if missing:
                raise ProviderError("Configure models for all Council participants first: " + ", ".join(missing))
            self.council.advance(council_id, Phase.INDEPENDENT_PROPOSAL)
            phase = Phase.INDEPENDENT_PROPOSAL

        if phase == Phase.INDEPENDENT_PROPOSAL:
            existing = {r["agent_id"] for r in self.store.db.execute("SELECT agent_id FROM proposals WHERE council_id=?", (council_id,))}
            todo = [agent for agent in participants if agent not in existing]
            async def propose(agent: str):
                prompt = (
                    "COUNCIL BRIEF:\n" + session["brief"] +
                    "\n\nProduce your independent proposal. Do not assume you know what other agents think. "
                    "Include: recommendation, rationale, risks, unknowns, and concrete next steps."
                )
                return agent, await self._ask(agent, prompt)
            results = await asyncio.gather(*(propose(agent) for agent in todo), return_exceptions=True)
            errors = [str(x) for x in results if isinstance(x, Exception)]
            for item in results:
                if not isinstance(item, Exception):
                    agent, content = item
                    self.council.submit(council_id, agent, content)
            if errors:
                raise ProviderError("Some independent proposals failed; successful proposals are saved and retry is safe: " + " | ".join(errors))
            self.council.advance(council_id, Phase.BLIND_REVIEW)
            phase = Phase.BLIND_REVIEW

        if phase == Phase.BLIND_REVIEW:
            proposals = self.council.proposals(council_id)
            anonymous = [{"label":f"Proposal {i+1}","content":p["content"]} for i,p in enumerate(proposals)]
            existing = {r["reviewer_agent"] for r in self.store.db.execute("SELECT reviewer_agent FROM council_reviews WHERE council_id=?", (council_id,))}
            todo = [agent for agent in participants if agent not in existing]
            async def review(agent: str):
                prompt = (
                    "Review these independently submitted proposals. They are intentionally anonymised. "
                    "Do not try to identify authors. Compare strengths, weaknesses, evidence gaps, risks, "
                    "and suggest a combined approach while preserving meaningful disagreements.\n\n" +
                    json.dumps(anonymous, ensure_ascii=False)
                )
                return agent, await self._ask(agent, prompt)
            results = await asyncio.gather(*(review(agent) for agent in todo), return_exceptions=True)
            errors = [str(x) for x in results if isinstance(x, Exception)]
            for item in results:
                if not isinstance(item, Exception):
                    agent, content = item
                    self.store.db.execute("INSERT INTO council_reviews VALUES(?,?,?,?,?)",
                        (str(uuid.uuid4()), council_id, agent, content, time.time()))
            self.store.db.commit()
            if errors:
                raise ProviderError("Some blind reviews failed; successful reviews are saved and retry is safe: " + " | ".join(errors))
            self.council.advance(council_id, Phase.DEBATE)
            phase = Phase.DEBATE

        if phase == Phase.DEBATE:
            await self._run_debate_round(council_id,1)
            await self._run_debate_round(council_id,2)

        final_session = self.council.get(council_id)
        saved_proposals = self.council.proposals(council_id) if final_session["phase"] in {Phase.BLIND_REVIEW.value, Phase.DEBATE.value} else []
        reviews = [dict(r) for r in self.store.db.execute(
            "SELECT reviewer_agent,content,created_at FROM council_reviews WHERE council_id=? ORDER BY created_at",
            (council_id,),
        )]
        debates=[dict(r) for r in self.store.db.execute(
            "SELECT round_number,agent_id,content,created_at FROM council_debates WHERE council_id=? ORDER BY round_number,created_at",
            (council_id,),
        )]
        return {"council":final_session,"proposals":saved_proposals,"reviews":reviews,"debates":debates,"next_phase":"assignment"}

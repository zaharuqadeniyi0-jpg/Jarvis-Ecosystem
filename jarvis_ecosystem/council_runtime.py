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
        )""")
        self.store.db.commit()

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

import pytest
from jarvis_ecosystem.core import Council, Phase, Store
from jarvis_ecosystem.models import ModelConfig, ModelReply
from jarvis_ecosystem.runtime import AgentRuntime
from jarvis_ecosystem.council_runtime import CouncilOrchestrator

class FakeCouncilProvider:
 async def complete(self,config,messages,tools=None):
  prompt=messages[-1]["content"]
  return ModelReply("analysis by "+config.model+" :: "+prompt,config.provider,config.model,{})

@pytest.mark.asyncio
async def test_council_generates_isolated_proposals_then_anonymous_reviews(tmp_path):
 store=Store(tmp_path/"council.sqlite");runtime=AgentRuntime(store);runtime.set_provider("gemini",FakeCouncilProvider())
 for agent in ["jarvis","vision","friday"]:
  runtime.configure(agent,ModelConfig("gemini",agent+"-model"))
 session=Council(store).create("Design a safe autonomous assistant",["jarvis","vision","friday"])
 result=await CouncilOrchestrator(store,runtime).run_independent_and_review(session["id"])
 assert result["council"]["phase"]==Phase.DEBATE.value
 assert len(result["proposals"])==3
 assert len(result["reviews"])==3
 assert len(result["debates"])==6
 assert {d["round_number"] for d in result["debates"]}=={1,2}
 assert all("Proposal 1" in r["content"] or "Proposal 2" in r["content"] or "Proposal 3" in r["content"] for r in result["reviews"])

@pytest.mark.asyncio
async def test_council_assignment_execution_peer_review_and_final_decision(tmp_path):
 store=Store(tmp_path/"full-council.sqlite");runtime=AgentRuntime(store);runtime.set_provider("gemini",FakeCouncilProvider())
 for agent in ["jarvis","vision","friday"]:
  runtime.configure(agent,ModelConfig("gemini",agent+"-model"))
 orchestrator=CouncilOrchestrator(store,runtime)
 session=Council(store).create("Build a useful local assistant",["jarvis","vision","friday"])
 await orchestrator.run_independent_and_review(session["id"])
 orchestrator.create_assignments(session["id"],[{"title":"Inspect local backend","description":"Review the architecture and report risks.","agent_id":"friday"}])
 executed=await orchestrator.execute_assignments(session["id"])
 assert executed["council"]["phase"]==Phase.PEER_REVIEW.value
 assert executed["assignments"][0]["status"]=="completed"
 final=await orchestrator.finalize(session["id"])
 assert final["council"]["phase"]==Phase.CLOSED.value
 assert final["decision"]["content"]

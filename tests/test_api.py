import httpx
import pytest
from jarvis_ecosystem.api import app

@pytest.mark.asyncio
async def test_api_exposes_agents_tools_and_health():
 transport=httpx.ASGITransport(app=app)
 async with httpx.AsyncClient(transport=transport,base_url="http://test") as client:
  health=await client.get("/health")
  agents=await client.get("/agents")
  tools=await client.get("/tools")
 assert health.status_code==200 and health.json()["audit_chain_valid"] is True
 assert {a["id"] for a in agents.json()}=={"jarvis","friday","karen","ultron","vision","edith"}
 names={t["name"] for t in tools.json()}
 assert {"workspace.read","workspace.create","workspace.update","agents.invite","security.scan_workspace"}<=names

def test_council_assignment_routes_are_registered():
 paths=app.openapi()["paths"]
 assert "/councils/{cid}/assignments" in paths
 assert "/councils/{cid}/execute" in paths
 assert "/councils/{cid}/finalize" in paths

@pytest.mark.asyncio
async def test_guardian_status_stop_and_resume_controls():
 transport=httpx.ASGITransport(app=app)
 async with httpx.AsyncClient(transport=transport,base_url="http://test") as client:
  initial=await client.get("/guardian/status")
  stopped=await client.post("/guardian/stop")
  current=await client.get("/guardian/status")
  resumed=await client.post("/guardian/resume")
 assert initial.status_code==200 and initial.json()=={"stopped":False}
 assert stopped.status_code==200 and stopped.json()=={"stopped":True}
 assert current.json()=={"stopped":True}
 assert resumed.status_code==200 and resumed.json()=={"stopped":False}

def test_independent_agent_task_routes_are_registered():
 paths=app.openapi()["paths"]
 assert "/agents/{agent_id}/tasks" in paths
 assert "/agent-tasks/{task_id}" in paths
 assert "/agent-tasks/{task_id}/resume" in paths

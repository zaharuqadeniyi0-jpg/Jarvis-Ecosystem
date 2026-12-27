from jarvis_ecosystem.core import Guardian, Risk, Store, Tool
from jarvis_ecosystem.gateway import ToolGateway

def test_completed_consequential_action_replays_cached_result(tmp_path):
 store=Store(tmp_path/"db.sqlite");guardian=Guardian();gateway=ToolGateway(store,guardian);calls=[]
 gateway.register(Tool("write",Risk.CONSEQUENTIAL,lambda value:calls.append(value) or {"written":value}))
 approval=guardian.request("write",{"value":"hello"})
 first=gateway.invoke("write",{"value":"hello"},"friday",approval_id=approval.id,task_id="task-1",step_id="step-1")
 second=gateway.invoke("write",{"value":"hello"},"friday",task_id="task-1",step_id="step-1")
 assert first["success"] and second["cached"] and calls==["hello"]

def test_consequential_tool_requires_task_and_step_ids(tmp_path):
 store=Store(tmp_path/"db.sqlite");gateway=ToolGateway(store,Guardian())
 gateway.register(Tool("delete",Risk.IRREVERSIBLE,lambda:{"deleted":True}))
 result=gateway.invoke("delete",{},"friday")
 assert not result["success"] and "task_id" in result["error"]

def test_ambiguous_inflight_action_is_not_replayed(tmp_path):
 store=Store(tmp_path/"db.sqlite");gateway=ToolGateway(store,Guardian());gateway.register(Tool("charge",Risk.IRREVERSIBLE,lambda:{"ok":True}))
 key,args_hash=gateway._key("task-x","step-y","charge",{})
 store.db.execute("INSERT INTO tool_invocations VALUES(?,?,?,?,?,?,?,?,?)",(key,"task-x","step-y","charge",args_hash,"in_flight",None,1,1));store.db.commit()
 result=gateway.invoke("charge",{},"friday",task_id="task-x",step_id="step-y")
 assert result["reconciliation_required"]

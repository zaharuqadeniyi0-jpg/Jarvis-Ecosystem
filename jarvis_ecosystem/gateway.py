from __future__ import annotations
import hashlib, json, time
from typing import Any
from .core import Guardian, Store, Tool, ToolGateway as BaseToolGateway

class ToolGateway(BaseToolGateway):
    """Tool gateway with a durable idempotency ledger for consequential actions.

    A crashed in-flight action is never blindly replayed: it is marked ambiguous and
    requires reconciliation against the downstream system before another attempt.
    """
    def __init__(self, store: Store, guardian: Guardian):
        super().__init__(store, guardian)
        self.store.db.execute("""
        CREATE TABLE IF NOT EXISTS tool_invocations(
          idempotency_key TEXT PRIMARY KEY, task_id TEXT NOT NULL, step_id TEXT NOT NULL,
          tool_name TEXT NOT NULL, args_hash TEXT NOT NULL, status TEXT NOT NULL,
          result_json TEXT, started_at REAL NOT NULL, updated_at REAL NOT NULL
        )""")
        self.store.db.commit()

    @staticmethod
    def _key(task_id: str, step_id: str, tool_name: str, args: dict[str, Any]) -> tuple[str, str]:
        canonical = json.dumps(args, sort_keys=True, separators=(",", ":"), default=str)
        args_hash = hashlib.sha256(canonical.encode()).hexdigest()
        key_material = "|".join((task_id, step_id, tool_name, args_hash))
        return hashlib.sha256(key_material.encode()).hexdigest(), args_hash

    def invoke(self, name: str, args: dict[str, Any], agent_id: str,
               external: bool = False, approval_id: str | None = None,
               task_id: str | None = None, step_id: str | None = None) -> dict[str, Any]:
        spec = self.tools.get(name)
        if name.startswith("memory."):
            if "agent_id" in args and args["agent_id"] != agent_id:
                return {"success": False, "error": "agent memory is private to its owner"}
            args = {**args, "agent_id": agent_id}
        if not spec:
            return {"success": False, "error": "unknown tool"}
        needs_ledger = spec.risk.value in {"consequential", "irreversible"}
        if bool(task_id) != bool(step_id):
            return {"success": False, "error": "task_id and step_id must be supplied together"}
        if needs_ledger and not (task_id and step_id):
            return {"success": False, "error": "task_id and step_id are required for consequential or irreversible actions"}
        key = None
        if task_id and step_id:
            key, args_hash = self._key(task_id, step_id, name, args)
            prior = self.store.db.execute("SELECT status,result_json,args_hash FROM tool_invocations WHERE idempotency_key=?", (key,)).fetchone()
            if prior:
                if prior["args_hash"] != args_hash:
                    return {"success": False, "error": "idempotency key collision; reconcile manually"}
                if prior["status"] == "completed":
                    return {"success": True, "result": json.loads(prior["result_json"]), "cached": True, "verified": False}
                return {"success": False, "error": "previous execution is in-flight or ambiguous; reconcile downstream state before retrying", "reconciliation_required": True}
            now = time.time()
            self.store.db.execute("INSERT INTO tool_invocations VALUES(?,?,?,?,?,?,?,?,?)",
                (key, task_id, step_id, name, args_hash, "in_flight", None, now, now))
            self.store.db.commit()
        result = super().invoke(name, args, agent_id, external, approval_id)
        if key:
            if result.get("approval_required"):
                self.store.db.execute("DELETE FROM tool_invocations WHERE idempotency_key=?", (key,))
            elif result.get("success"):
                self.store.db.execute("UPDATE tool_invocations SET status='completed',result_json=?,updated_at=? WHERE idempotency_key=?",
                    (json.dumps(result.get("result"), default=str), time.time(), key))
            else:
                self.store.db.execute("UPDATE tool_invocations SET status='unknown',updated_at=? WHERE idempotency_key=?", (time.time(), key))
            self.store.db.commit()
        return result

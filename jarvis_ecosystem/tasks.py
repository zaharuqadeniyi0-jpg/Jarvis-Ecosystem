from __future__ import annotations

import json
import time
import uuid
from typing import Any

from .core import AGENTS, Store
from .runtime import AgentRuntime


class AgentTaskManager:
    """Durable, agent-owned work queue. Each task runs in that agent's private conversation."""

    def __init__(self, store: Store, runtime: AgentRuntime):
        self.store = store
        self.runtime = runtime
        self.store.db.executescript("""
        CREATE TABLE IF NOT EXISTS agent_tasks(
          id TEXT PRIMARY KEY, agent_id TEXT NOT NULL, title TEXT NOT NULL,
          instructions TEXT NOT NULL, status TEXT NOT NULL, conversation_id TEXT,
          result_json TEXT, error TEXT, created_at REAL NOT NULL, updated_at REAL NOT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_agent_tasks_owner_created
          ON agent_tasks(agent_id, created_at DESC);
        """)
        self.store.db.commit()

    def create(self, agent_id: str, title: str, instructions: str) -> dict[str, Any]:
        if agent_id not in AGENTS:
            raise ValueError("Unknown agent")
        title = title.strip()
        instructions = instructions.strip()
        if not title or len(title) > 160:
            raise ValueError("Task title must contain 1 to 160 characters")
        if not instructions or len(instructions) > 12000:
            raise ValueError("Task instructions must contain 1 to 12000 characters")
        task_id = str(uuid.uuid4())
        now = time.time()
        self.store.db.execute(
            "INSERT INTO agent_tasks VALUES(?,?,?,?,?,?,?,?,?,?)",
            (task_id, agent_id, title, instructions, "queued", None, None, None, now, now),
        )
        self.store.db.commit()
        self.store.audit("agent_task.created", {"task_id": task_id, "agent_id": agent_id, "title": title})
        return self.get(task_id)

    def get(self, task_id: str) -> dict[str, Any]:
        row = self.store.db.execute("SELECT * FROM agent_tasks WHERE id=?", (task_id,)).fetchone()
        if not row:
            raise KeyError("Agent task not found")
        item = dict(row)
        item["result"] = json.loads(item.pop("result_json")) if item.get("result_json") else None
        return item

    def list(self, agent_id: str, limit: int = 50) -> list[dict[str, Any]]:
        if agent_id not in AGENTS:
            raise ValueError("Unknown agent")
        rows = self.store.db.execute(
            "SELECT id FROM agent_tasks WHERE agent_id=? ORDER BY created_at DESC LIMIT ?",
            (agent_id, max(1, min(limit, 100))),
        ).fetchall()
        return [self.get(row["id"]) for row in rows]

    async def run(self, task_id: str) -> dict[str, Any]:
        task = self.get(task_id)
        if task["status"] not in {"queued", "awaiting_approval"}:
            return task

        # Claim atomically. Background-task retries or duplicate resume requests must
        # never execute the same agent task concurrently.
        now = time.time()
        claimed = self.store.db.execute(
            "UPDATE agent_tasks SET status='running',error=NULL,updated_at=? "
            "WHERE id=? AND status IN ('queued','awaiting_approval')",
            (now, task_id),
        )
        self.store.db.commit()
        if claimed.rowcount != 1:
            return self.get(task_id)

        agent_id = task["agent_id"]
        conversation_id = task["conversation_id"]
        try:
            if not conversation_id:
                conversation = self.runtime.create_conversation(agent_id, "Task: " + task["title"])
                conversation_id = conversation["id"]
                self.store.db.execute(
                    "UPDATE agent_tasks SET conversation_id=?,updated_at=? WHERE id=? AND status='running'",
                    (conversation_id, time.time(), task_id),
                )
                self.store.db.commit()
                prompt = (
                    "You have been assigned an independent work item by the owner. Work autonomously within "
                    "your allowed tools and permissions. Make useful progress, create concrete deliverables "
                    "when permitted, and verify results. Do not claim an action succeeded unless its tool "
                    "result confirms it. If blocked, explain the exact blocker and the next safe step.\n\n"
                    "TASK: " + task["title"] + "\n\nACCEPTANCE INSTRUCTIONS:\n" + task["instructions"]
                )
            else:
                prompt = (
                    "Continue your existing assigned task. An owner-approved action may now have completed. "
                    "Review the recorded conversation and tool results, do not repeat completed actions, "
                    "verify what changed, and finish the remaining work.\n\nTASK: " + task["title"]
                )
            result = await self.runtime.chat(conversation_id, agent_id, prompt, task_id=task_id)
            pending = 0
            if self.runtime.gateway is not None:
                pending = self.store.db.execute(
                    "SELECT COUNT(*) AS n FROM pending_actions WHERE task_id=? AND status IN ('pending','approving')",
                    (result.get("task_id", task_id),),
                ).fetchone()["n"]
            status = "awaiting_approval" if pending else "completed"
            self.store.db.execute(
                "UPDATE agent_tasks SET status=?,result_json=?,error=NULL,updated_at=? WHERE id=? AND status='running'",
                (status, json.dumps(result, ensure_ascii=False, default=str), time.time(), task_id),
            )
            self.store.db.commit()
            self.store.audit("agent_task.finished", {"task_id": task_id, "agent_id": agent_id, "status": status})
        except Exception as exc:
            self.store.db.execute(
                "UPDATE agent_tasks SET status='failed',error=?,updated_at=? WHERE id=? AND status='running'",
                (str(exc)[:2000], time.time(), task_id),
            )
            self.store.db.commit()
            self.store.audit("agent_task.failed", {"task_id": task_id, "agent_id": agent_id, "error": type(exc).__name__})
        return self.get(task_id)

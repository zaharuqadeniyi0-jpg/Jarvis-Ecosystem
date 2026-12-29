import asyncio

import pytest

from jarvis_ecosystem.core import Store
from jarvis_ecosystem.models import ModelConfig, ModelReply
from jarvis_ecosystem.runtime import AgentRuntime
from jarvis_ecosystem.tasks import AgentTaskManager


class TaskProvider:
    def __init__(self):
        self.calls = 0

    async def complete(self, config, messages, tools=None):
        self.calls += 1
        await asyncio.sleep(0.02)
        return ModelReply("Completed the assigned work.", config.provider, config.model, {"total_tokens": 5})


@pytest.mark.asyncio
async def test_agent_task_runs_in_its_own_persistent_agent_conversation(tmp_path):
    store = Store(tmp_path / "tasks.sqlite")
    runtime = AgentRuntime(store)
    provider = TaskProvider()
    runtime.set_provider("gemini", provider)
    runtime.configure("friday", ModelConfig("gemini", "friday-model"))
    manager = AgentTaskManager(store, runtime)

    task = manager.create("friday", "Prepare a checklist", "Create a concise implementation checklist.")
    assert task["status"] == "queued"

    finished = await manager.run(task["id"])
    assert finished["status"] == "completed"
    assert finished["result"]["reply"] == "Completed the assigned work."
    assert finished["conversation_id"]
    assert runtime.history(finished["conversation_id"], "friday")
    assert manager.list("friday")[0]["id"] == task["id"]
    assert manager.list("jarvis") == []


@pytest.mark.asyncio
async def test_duplicate_task_runs_are_claimed_once(tmp_path):
    store = Store(tmp_path / "concurrent-tasks.sqlite")
    runtime = AgentRuntime(store)
    provider = TaskProvider()
    runtime.set_provider("gemini", provider)
    runtime.configure("friday", ModelConfig("gemini", "friday-model"))
    manager = AgentTaskManager(store, runtime)
    task = manager.create("friday", "Single execution", "Run once.")

    first, second = await asyncio.gather(manager.run(task["id"]), manager.run(task["id"]))

    assert first["status"] == "completed"
    assert second["status"] in {"running", "completed"}
    assert manager.get(task["id"])["status"] == "completed"
    assert provider.calls == 1


def test_agent_task_rejects_invalid_agent_and_empty_instructions(tmp_path):
    store = Store(tmp_path / "tasks.sqlite")
    manager = AgentTaskManager(store, AgentRuntime(store))
    with pytest.raises(ValueError):
        manager.create("unknown", "Task", "Do work")
    with pytest.raises(ValueError):
        manager.create("jarvis", "Task", " ")

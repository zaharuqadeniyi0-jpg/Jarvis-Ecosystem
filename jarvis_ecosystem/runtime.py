from __future__ import annotations
import json, os, time, uuid
from typing import Any
from .core import AGENTS, Store
from .models import GeminiProvider, ModelConfig, ModelProvider, OpenAICompatibleProvider, ProviderError

class AgentRuntime:
    """Conversation state is agent-scoped; model/provider can change without changing identity."""
    def __init__(self, store: Store):
        self.store = store
        self.providers: dict[str, ModelProvider] = {}
        self._init_tables()

    def _init_tables(self) -> None:
        self.store.db.executescript("""
        CREATE TABLE IF NOT EXISTS agent_configs(
          agent_id TEXT PRIMARY KEY, provider TEXT NOT NULL, model TEXT NOT NULL,
          base_url TEXT, temperature REAL NOT NULL DEFAULT 0.4, updated_at REAL NOT NULL
        );
        CREATE TABLE IF NOT EXISTS conversations(
          id TEXT PRIMARY KEY, agent_id TEXT NOT NULL, title TEXT NOT NULL,
          created_at REAL NOT NULL, updated_at REAL NOT NULL
        );
        CREATE TABLE IF NOT EXISTS conversation_messages(
          id TEXT PRIMARY KEY, conversation_id TEXT NOT NULL, agent_id TEXT NOT NULL,
          role TEXT NOT NULL, content TEXT NOT NULL, provider TEXT, model TEXT,
          usage_json TEXT, created_at REAL NOT NULL,
          FOREIGN KEY(conversation_id) REFERENCES conversations(id)
        );
        """)
        self.store.db.commit()

    def set_provider(self, name: str, provider: ModelProvider) -> None:
        self.providers[name] = provider

    def configure(self, agent_id: str, config: ModelConfig) -> dict[str, Any]:
        if agent_id not in AGENTS:
            raise ValueError("Unknown agent")
        if config.provider not in {"openai-compatible", "gemini"}:
            raise ValueError("Supported providers: openai-compatible, gemini")
        if not config.model.strip() or len(config.model) > 200:
            raise ValueError("Model name is required and must be at most 200 characters")
        if not 0 <= config.temperature <= 2:
            raise ValueError("Temperature must be between 0 and 2")
        self.store.db.execute(
            "INSERT INTO agent_configs(agent_id,provider,model,base_url,temperature,updated_at) VALUES(?,?,?,?,?,?) "
            "ON CONFLICT(agent_id) DO UPDATE SET provider=excluded.provider,model=excluded.model,base_url=excluded.base_url,temperature=excluded.temperature,updated_at=excluded.updated_at",
            (agent_id, config.provider, config.model, config.base_url, config.temperature, time.time()),
        )
        self.store.db.commit()
        self.store.audit("agent.model_configured", {"agent_id": agent_id, "provider": config.provider, "model": config.model})
        return self.get_config(agent_id)

    def get_config(self, agent_id: str) -> dict[str, Any] | None:
        row = self.store.db.execute("SELECT agent_id,provider,model,base_url,temperature,updated_at FROM agent_configs WHERE agent_id=?", (agent_id,)).fetchone()
        return dict(row) if row else None

    def create_conversation(self, agent_id: str, title: str = "New conversation") -> dict[str, Any]:
        if agent_id not in AGENTS:
            raise ValueError("Unknown agent")
        cid = str(uuid.uuid4()); now = time.time()
        self.store.db.execute("INSERT INTO conversations VALUES(?,?,?,?,?)", (cid, agent_id, title[:160], now, now))
        self.store.db.commit()
        self.store.audit("conversation.created", {"conversation_id": cid, "agent_id": agent_id})
        return {"id": cid, "agent_id": agent_id, "title": title[:160], "created_at": now}

    def list_conversations(self, agent_id: str, limit: int = 50) -> list[dict[str, Any]]:
        if agent_id not in AGENTS:
            raise ValueError("Unknown agent")
        rows = self.store.db.execute(
            "SELECT id,agent_id,title,created_at,updated_at FROM conversations WHERE agent_id=? ORDER BY updated_at DESC LIMIT ?",
            (agent_id, max(1, min(limit, 100))),
        ).fetchall()
        return [dict(row) for row in rows]

    def history(self, conversation_id: str, agent_id: str, limit: int = 40) -> list[dict[str, Any]]:
        conversation = self.store.db.execute("SELECT id FROM conversations WHERE id=? AND agent_id=?", (conversation_id, agent_id)).fetchone()
        if not conversation:
            raise KeyError("Conversation not found for this agent")
        rows = self.store.db.execute(
            "SELECT role,content,provider,model,usage_json,created_at FROM conversation_messages WHERE conversation_id=? AND agent_id=? ORDER BY created_at DESC LIMIT ?",
            (conversation_id, agent_id, max(1, min(limit, 100))),
        ).fetchall()
        return [dict(r) | {"usage": json.loads(r["usage_json"]) if r["usage_json"] else {}} for r in reversed(rows)]

    async def chat(self, conversation_id: str, agent_id: str, user_text: str) -> dict[str, Any]:
        if agent_id not in AGENTS:
            raise ValueError("Unknown agent")
        if not user_text.strip() or len(user_text) > 20000:
            raise ValueError("Message must contain 1 to 20000 characters")
        conv = self.store.db.execute("SELECT id FROM conversations WHERE id=? AND agent_id=?", (conversation_id, agent_id)).fetchone()
        if not conv:
            raise KeyError("Conversation not found for this agent")
        config_data = self.get_config(agent_id)
        if not config_data:
            raise ProviderError(f"No model configured for {agent_id}. Configure a provider first.")
        provider_name = config_data["provider"]
        provider = self.providers.get(provider_name)
        if provider is None:
            provider = self._provider_from_env(provider_name, config_data.get("base_url"))
            self.providers[provider_name] = provider
        profile = AGENTS[agent_id]
        prior = self.history(conversation_id, agent_id, 30)
        messages = [{"role": "system", "content": profile.prompt}]
        messages.extend({"role": m["role"], "content": m["content"]} for m in prior if m["role"] in {"user", "assistant"})
        messages.append({"role": "user", "content": user_text})
        config = ModelConfig(provider_name, config_data["model"], config_data.get("base_url"), float(config_data["temperature"]))
        reply = await provider.complete(config, messages)
        now = time.time()
        self.store.db.execute("INSERT INTO conversation_messages VALUES(?,?,?,?,?,?,?,?,?)", (str(uuid.uuid4()), conversation_id, agent_id, "user", user_text, None, None, None, now))
        self.store.db.execute("INSERT INTO conversation_messages VALUES(?,?,?,?,?,?,?,?,?)", (str(uuid.uuid4()), conversation_id, agent_id, "assistant", reply.text, reply.provider, reply.model, json.dumps(reply.usage), now + 0.000001))
        self.store.db.execute("UPDATE conversations SET updated_at=? WHERE id=?", (now, conversation_id))
        self.store.db.commit()
        self.store.audit("conversation.turn_completed", {"conversation_id": conversation_id, "agent_id": agent_id, "provider": reply.provider, "model": reply.model})
        return {"conversation_id": conversation_id, "agent_id": agent_id, "reply": reply.text, "provider": reply.provider, "model": reply.model, "usage": reply.usage}

    @staticmethod
    def _provider_from_env(name: str, base_url: str | None) -> ModelProvider:
        if name == "gemini":
            key = os.environ.get("GEMINI_API_KEY", "")
            return GeminiProvider(key)
        if name == "openai-compatible":
            key = os.environ.get("OPENAI_COMPATIBLE_API_KEY", "")
            return OpenAICompatibleProvider(key, base_url or os.environ.get("OPENAI_COMPATIBLE_BASE_URL", "https://api.openai.com/v1"))
        raise ProviderError("Unsupported provider")

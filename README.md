# JARVIS Ecosystem

Local-first foundations for six distinct AI agents: JARVIS, FRIDAY, KAREN, ULTRON, VISION and EDITH.

## Implemented in this branch
- Six distinct agent identity profiles, responsibilities, model-profile defaults and tool allowlists.
- SQLite WAL storage for agent-private memory, per-agent conversations, Council sessions, proposals and hash-chained audit events.
- Guardian policy outside the model: emergency stop, risk tiers, expiring single-use approvals bound to exact tool arguments, and escalation for untrusted external context.
- Tool Gateway with per-agent allowlists.
- Council state machine with independent proposals hidden until blind review.
- FastAPI service for agent registry, model configuration, persistent conversations, Council, Guardian and tools.
- OpenAI-compatible and Gemini Developer API adapters.
- Automated tests and GitHub Actions workflow.

## Model/provider configuration
Provider credentials are read from environment variables and are never stored in SQLite or returned by the API:
- GEMINI_API_KEY for Gemini Developer API.
- OPENAI_COMPATIBLE_API_KEY for OpenAI-compatible providers.
- Optional OPENAI_COMPATIBLE_BASE_URL for a custom endpoint.

Google AI Pro is a consumer subscription, not itself a Gemini Developer API key. This adapter currently uses the Gemini API key route; subscription-account OAuth is not implemented and must not be represented as supported.

Configure an agent model with PUT /agents/{agent_id}/model:
    {"provider":"gemini","model":"gemini-2.5-flash","temperature":0.4}
For an OpenAI-compatible endpoint:
    {"provider":"openai-compatible","model":"model-name","base_url":"https://provider.example/v1","temperature":0.4}

Create a conversation at POST /agents/{agent_id}/conversations, then send messages to POST /agents/{agent_id}/conversations/{conversation_id}/messages. Each agent's conversation history is isolated.

## Run locally
Python 3.11+:
    py -3.11 -m venv .venv
    .\.venv\Scripts\Activate.ps1
    python -m pip install -e ".[test]"
    uvicorn jarvis_ecosystem.api:app --host 127.0.0.1 --port 8765

Open http://127.0.0.1:8765/docs. Data defaults to ~/.jarvis-ecosystem/state.sqlite; set JARVIS_DB to change it. Run tests with pytest -q.

## Honest scope
This is an executable backend foundation, not yet a finished desktop assistant or fully autonomous six-agent system. Real desktop/browser/filesystem integrations, OS-level permissions, authentication, streaming, provider OAuth, automatic Council orchestration, and desktop UI remain to be built and tested. No placeholder tool is presented as a working desktop action.

## Design references
This independent implementation adapts selected architectural ideas from ITACHI: separate Guardian/policy enforcement, emergency stop, audit history, source trust boundaries and real-state-first UX. It also uses APEX-style per-agent model profiles and tool policies. No ITACHI source files or assets are copied. See https://github.com/techgptoffical/ITACHI and https://github.com/techgptoffical/ITACHI/blob/main/LICENSE.

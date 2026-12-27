# JARVIS Ecosystem

A local-first foundation for six distinct agents: JARVIS, FRIDAY, KAREN, ULTRON, VISION and EDITH.

## Implemented foundation
- Six separate agent identities with their own default model-profile choices and tool allowlists.
- SQLite WAL persistence for agent-private memories, Council sessions, proposals and audit events.
- Guardian policy outside the model: emergency stop, risk tiers, expiring single-use approvals bound to the exact tool and arguments, and stricter handling of untrusted external context.
- Tool Gateway with agent-specific allowlists.
- Council state machine with independent proposals hidden from peers until blind review.
- FastAPI endpoints for health, agent registry, Council, Guardian and tool gateway.

## Honest scope
This is the first backend foundation, not yet six connected LLM runtimes or a finished desktop assistant. Provider adapters, per-agent chat/session persistence, real desktop/browser tools, approval UI and automated Council orchestration remain to be integrated. No placeholder tool is presented as a working desktop action.

## Run locally
Python 3.11+:

    py -3.11 -m venv .venv
    .\.venv\Scripts\Activate.ps1
    python -m pip install -e .[test]
    uvicorn jarvis_ecosystem.api:app --host 127.0.0.1 --port 8765

Open http://127.0.0.1:8765/docs. Data defaults to ~/.jarvis-ecosystem/state.sqlite; set JARVIS_DB to change it. Run tests with pytest.

## Design references
This independent implementation adapts architectural ideas from the public ITACHI project (MIT): separate Guardian/policy enforcement, emergency stop, append-only action history, provider choice, read-back verification and real-state-first UX. It also retains useful APEX patterns such as per-agent model profiles and tool policies. No ITACHI source files or assets are copied. See https://github.com/techgptoffical/ITACHI and https://github.com/techgptoffical/ITACHI/blob/main/LICENSE.

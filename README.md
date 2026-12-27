# JARVIS Ecosystem

Local-first foundations for six independent AI agents: JARVIS, FRIDAY, KAREN, ULTRON, VISION and EDITH.

## Implemented
- Six independent agent identities (JARVIS, FRIDAY, KAREN, ULTRON, VISION and EDITH), each with a distinct operating directive, private conversations, private memory, separate model configuration and tool allowlist.
- Durable per-agent task queues: assign standalone work to any configured agent, run it in its own conversation, track queued/running/approval/completed/failed states, and resume after owner approval.
- SQLite WAL persistence for agent-private memories, per-agent conversations, Council sessions, proposals and hash-chained audit events.
- Guardian policy outside the model: emergency stop, risk tiers, expiring single-use approvals bound to exact tool arguments, and stricter handling of untrusted external context.
- Model function calling through the Tool Gateway, with per-agent schemas, bounded tool hops, and tool results explicitly marked untrusted.
- JARVIS/FRIDAY allowlisted desktop app and HTTP(S) browser-launch tools, gated by owner approval.
- Workspace listing and UTF-8 file reading constrained to the configured root, plus create-only file writing and hash-checked file updates that wait for explicit owner approval; updates create backups.
- Tool Gateway with a durable idempotency ledger. Completed calls replay cached results; ambiguous in-flight irreversible actions are blocked for reconciliation rather than blindly repeated.
- Per-agent model configuration and persistent, isolated conversations, plus task-aware model routing with per-agent overrides for fast, reasoning, research, coding, security and creative tasks.
- OpenAI-compatible, Gemini Developer API, and local Ollama adapters (including function calling).
- Persistent agent-to-agent invitations with accept, decline or reschedule responses.
- KAREN/ULTRON-only bounded static source scanner for selected risky code patterns; findings are heuristic and must be validated.
- Council orchestration: participants create proposals in parallel without seeing peers' work; proposals become available only after the independent phase, then agents perform anonymised peer review, two debate rounds, owner-assigned task execution, assignment peer review and a final decision record.
- React/Vite interface for individual agent chat, model configuration, independent task queues, agent messaging and Council sessions.
- FastAPI API, automated backend tests and frontend production build in GitHub Actions.

## Providers and credentials
Provider secrets are read from environment variables and are not stored in SQLite or returned by the API:
- `GEMINI_API_KEY` for Gemini Developer API.
- `OPENAI_COMPATIBLE_API_KEY` for OpenAI-compatible providers.
- Optional `OPENAI_COMPATIBLE_BASE_URL` for a custom compatible endpoint.
- Optional `OLLAMA_BASE_URL` for a local Ollama server (defaults to `http://127.0.0.1:11434`).

Google AI Pro is a consumer subscription, not itself a Gemini Developer API key. The current Gemini adapter uses the Gemini Developer API key route; consumer-subscription OAuth is not implemented.

Configure a model independently for each agent with `PUT /agents/{agent_id}/model`:
```json
{"provider":"gemini","model":"gemini-2.5-flash","temperature":0.4}
```
For local Ollama, select provider `ollama` and enter a model already installed in Ollama, such as `qwen3:4b`. It requires no cloud API key.

For compatible providers:
```json
{"provider":"openai-compatible","model":"model-name","base_url":"https://provider.example/v1","temperature":0.4}
```

Create a conversation with `POST /agents/{agent_id}/conversations`, send a message to `POST /agents/{agent_id}/conversations/{conversation_id}/messages`, and list prior conversations with `GET /agents/{agent_id}/conversations`.

Assign standalone work with `POST /agents/{agent_id}/tasks` using `{"title":"Prepare an implementation plan","instructions":"Produce a step-by-step plan with acceptance checks."}`. The API queues execution in the selected agent's own conversation. Poll `GET /agents/{agent_id}/tasks` or `GET /agent-tasks/{task_id}` for status and results. If a task pauses for a consequential action, review it in the Guardian approval queue, then call `POST /agent-tasks/{task_id}/resume` to let that agent continue.

Agents can invite one another to collaborate with `agents.invite` and inspect their inbox with `agents.inbox`; the recipient controls acceptance.

For file operations, agents can list/read files under JARVIS_WORKSPACE and request creation of a new file or an update to an existing file. Both appear in the owner approval queue; updates require the current SHA-256 and create a backup before replacing the file. Approve or reject actions in the UI.

To convene a Council, create it with `POST /councils` using a brief and participant IDs, then call `POST /councils/{council_id}/run`. Every selected participant must have a model configured. The run produces independent proposals, anonymised peer reviews and two debate rounds. Add owner-approved task assignments with `POST /councils/{council_id}/assignments`, execute them with `POST /councils/{council_id}/execute`, then run assignment peer review and the final decision record with `POST /councils/{council_id}/finalize`. Consequential tool actions pause for owner approval and can be resumed.

## Run locally
Python 3.11+ and Node.js 20+.

Backend:
```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -e ".[test]"
$env:GEMINI_API_KEY="your-key"
$env:OPENAI_COMPATIBLE_API_KEY="your-key"
uvicorn jarvis_ecosystem.api:app --host 127.0.0.1 --port 8765
```

For the Windows desktop development shell, install Rust (stable MSVC toolchain) and the Microsoft WebView2 Runtime, then run:
```powershell
.\scripts\start-dev.ps1
```
This starts the local Python API and opens the Tauri desktop window. It is a development launcher; the production installer does not yet bundle or supervise the Python backend.

Frontend in a second terminal:
```powershell
cd frontend
npm install
npm run dev
```
Open the Vite URL shown in the terminal (normally http://127.0.0.1:5173). The API docs are at http://127.0.0.1:8765/docs. Data defaults to `~/.jarvis-ecosystem/state.sqlite`; set `JARVIS_DB` to change it. Run backend tests with `pytest -q` and the frontend production build with `cd frontend && npm run build`.

## Visual modes

The desktop/web UI has two visual modes:
- **Cockpit** keeps the standard JARVIS workspace and conversation history visible.
- **Sharingan Focus** is a distraction-reduced red/black interface with an original animated three-tomoe motif, live agent/model/Guardian/approval HUD, and quick actions for chat input, Council, Inbox, model settings and Guardian controls.

Use the mode switch in the top bar or press **Ctrl + Alt + H**. The preference is saved locally in the browser. **Ctrl + Alt + End** activates Guardian emergency stop; use the visible Resume tools control to re-enable tool execution. The Sharingan mode changes presentation and navigation only; it does not change agent identity, model configuration, memory or permissions. The eye graphic is original CSS and does not reuse ITACHI artwork.

## Local security
The API defaults to loopback binding. If `JARVIS_OWNER_TOKEN` is set, all POST/PUT/PATCH/DELETE requests require the matching `X-Jarvis-Token` header. The UI provides a session-only token field. Do not expose this development API to the public internet; production deployment still needs hardened authentication, TLS, secrets management, OS sandboxing and per-tool policy review.

## Remaining engineering work
This is an executable multi-agent foundation, not an unrestricted autonomous operating system. The agents have separate identities, models, memory, conversations, permissions and durable task execution; the Council has independent proposals, blind review, debate, assignment execution and a final decision record. Remaining work includes broader real browser/filesystem/desktop integrations, stronger OS-level sandboxing, streaming responses, richer memory review and retrieval, provider OAuth where supported, cross-process task recovery, signed release distribution and hands-on testing on target Windows hardware. Consequential actions remain gated by Guardian owner approval.

## Design references
This independent implementation adapts selected architecture ideas from the public ITACHI project: separate Guardian/policy enforcement, emergency stop, audit history, source trust boundaries and real-state-first UX. It also applies per-agent model profiles and tool policies. No ITACHI source files or assets are copied. See https://github.com/techgptoffical/ITACHI and https://github.com/techgptoffical/ITACHI/blob/main/LICENSE.

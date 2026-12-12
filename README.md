# FieldPilot AI — *Speak. Diagnose. Act.*

Team **Akatsuki** · Leader: Gururaj Koni · *Build with Google Gemini 2026* · PS02 – Voice-Driven Agentic Workflow Automation

A voice-first, multilingual maintenance workflow: a worker reports an equipment issue by voice, an ADK agent retrieves
machine data, history and manuals, assesses safely, checks real inventory, drafts a ticket, waits for the worker's
confirmation, creates the ticket and requests supervisor approval. A signed-in supervisor decides.

> **All equipment, manuals, parts and people are SYNTHETIC DEMONSTRATION DATA.** FieldPilot is not connected to, and cannot control, any machinery.

## Honest status (what is and is not verified)

| Area | State |
|---|---|
| Backend domain tools, workflow, authz, idempotency, audit | Implemented · **41 pytest tests executed and passing** |
| React UI (dashboard, voice, machines, inventory, tickets, approvals) | Implemented · `tsc` clean · production build OK · 4 vitest tests pass · **not yet exercised in a real browser by me** |
| Gemini Live bridge (`/ws/voice`) | Implemented against `google-genai` 3.9.0. **Verified against the real Gemini Live API via Vertex AI (ADC, `gemini-live-2.5-flash-native-audio`, `us-central1`)**: a scripted client sent the M-102 request as *text*; Gemini made the real tool calls (machine, history, manuals, parts, draft), spoke the safety escalation (audio returned), and after UI confirmation created T-1001 and requested approval A-5001. **Not yet tried with a real microphone/browser** (audio was text-in, audio-out). `gemini-3.8-live` also connected in a bare probe. |
| Browser mic capture / audio playback | Implemented, **untested on real audio hardware** |
| ADK orchestrator + 4 specialist agents | Implemented; structure and tool-identity tests pass. **No successful LLM run yet**: `/api/agent/chat` currently fails with `403 PERMISSION_DENIED: Access requires an eligible paid billing account in a supported region` for text models on the project (even a plain `generate_content`; these calls succeeded once earlier, then consistently failed). Live still works. Needs billing/entitlement fixed by the project owner. Whether `AgentTool` sub-agents inherit session state (identity) is **unverified** |
| Firestore adapter | Implemented, **untested** (no emulator: Java 11 only; no cloud project). Dev uses a clearly-labelled in-memory adapter |
| Firebase Authentication | Backend ID-token verification implemented, **untested**; the UI only has the dev sign-in |
| Docker image / Cloud Run deploy | Dockerfile and instructions written; **Docker and gcloud are not installed here — not built, not deployed.** No URL exists |
| Agent Runtime deployment | Not performed. Packaging in `backend/fieldpilot_agent/` |
| **Gemini Enterprise registration** | **NOT COMPLETED.** Shown as `not_registered` in the API and dashboard. Gemini Live and standalone ADK usage are *not* Gemini Enterprise registration |
| Hindi / Kannada | Language is passed to the agent prompt; **not tested with real speech**. Kannada is labelled experimental |
| Impact metrics | None claimed |

### What you need to provide to finish
1. A Gemini API key (or Vertex AI project) and current model ids → `GEMINI_API_KEY`, `GEMINI_LIVE_MODEL` (must support Live/bidi), `GEMINI_AGENT_MODEL`.
2. A Google Cloud project with billing for Firestore, Cloud Run, Secret Manager; `gcloud` and Docker installed.
3. A Firebase project (Auth) if you want real sign-in.
4. A Gemini Enterprise licence/admin permission for registration (see `docs/GEMINI_ENTERPRISE.md`).

## Quick start (local, dev adapters)

```bash
# backend
cd backend
python -m venv .venv && .venv/Scripts/activate      # Linux/macOS: source .venv/bin/activate
pip install -r requirements.txt pytest pytest-asyncio httpx
cp ../.env.example .env   # ONLY if .env does not exist (this overwrites it!); then fill GEMINI_*
python -m app.seed --reset                          # note: memory adapter is per-process; the server auto-seeds on start
uvicorn app.main:app --port 8000

# frontend (second terminal)
cd frontend && npm install && npm run dev           # http://localhost:5173 (proxies /api and /ws to :8000)
```

Dev users (synthetic, `AUTH_MODE=dev` only): `worker1/worker123`, `worker2/worker123`, `supervisor1/super123`.

Without Gemini credentials the Voice page reports "not configured" — it never pretends to connect. Dashboards, registry,
inventory, tickets and approvals work; tickets can only be created through the agent path.

## Tests
```bash
cd backend && python -m pytest -q        # 41 tests
cd frontend && npm test && npx tsc --noEmit
```
Voice tests use a fake Gemini session and prove bridge logic only.

## How the guarantees are enforced (in code, not prompts)
- **Confirmation**: `draft_maintenance_ticket` only stages a draft. `confirm_draft` is **not a model tool**; it is reachable only from the authenticated UI (WS `confirm` / `POST /api/sessions/{id}/confirm`). `create_maintenance_ticket` refuses without it and rejects any argument differing from the confirmed draft. Confirmation is single-use.
- **No duplicates**: idempotency key (session+machine+description) plus an open-ticket duplicate check across sessions.
- **No self-approval / agent approval**: no approval tool exists for the agent; `decide_approval` requires `role=supervisor`, a pending approval, and `uid ≠ requester/creator`. Roles come from the server-side `users` collection, never client claims.
- **Untrusted docs**: manual passages are returned flagged as untrusted data; prompts forbid following them.
- **Facts from DB**: inventory, history and ticket status come only from tool results; every tool call and outcome is written to `audit_logs`.
- **Safeguards**: per-IP API rate limit, one live session per user, session time cap, daily session cap, 1000-char input limits, Gemini key backend-only.
- No arbitrary DB access and no machine-control command exists.

## Known limitations
- Dev token for WebSockets travels in the query string (use Firebase + short-lived tokens/first-message auth in production).
- Event bus and rate limiter are in-process (single instance); use Pub/Sub / Redis / Cloud Armor when scaling.
- Voice confirmation is a UI button by design; verbally saying "confirm" does not create a ticket.
- Cloud Storage is not used yet (`GCS_BUCKET` reserved for manual PDFs).
- Seed data is idempotent; production reseeding must be run deliberately (`python -m app.seed`).

## Docs
`docs/ARCHITECTURE.md` · `docs/API.md` · `docs/DEPLOY_CLOUD_RUN.md` · `docs/GEMINI_ENTERPRISE.md` · `docs/DEMO_SCRIPT.md` ·
`docs/SUBMISSION_BRIEF.md` · `docs/BUILD_JOURNEY.md` · `docs/DECK_OUTLINE.md`

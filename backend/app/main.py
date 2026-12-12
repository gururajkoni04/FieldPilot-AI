import asyncio
import json
import os
import re
import time
import uuid
from collections import defaultdict, deque
from pathlib import Path
from typing import Literal

from fastapi import Depends, FastAPI, HTTPException, Query, Request, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from . import live, services
from .auth import Actor, authenticate, check_password, make_token
from .config import get_settings
from .deps import build_store, bus
from .seed import seed

app = FastAPI(title="FieldPilot AI", version="0.1.0",
              description="Voice-driven agentic maintenance workflow. SYNTHETIC DEMONSTRATION DATA ONLY.")
S = get_settings()
app.add_middleware(CORSMiddleware, allow_origins=[o.strip() for o in S.cors_origins.split(",") if o.strip()],
                   allow_methods=["*"], allow_headers=["*"], allow_credentials=False)

_hits: dict[str, deque] = defaultdict(deque)


@app.middleware("http")
async def rate_limit(request: Request, call_next):
    if request.url.path.startswith("/api"):
        key = request.client.host if request.client else "unknown"
        q, t = _hits[key], time.time()
        while q and q[0] < t - 60:
            q.popleft()
        if len(q) >= get_settings().rate_limit_per_minute:
            return JSONResponse({"detail": "Rate limit exceeded"}, status_code=429)
        q.append(t)
    return await call_next(request)


@app.on_event("startup")
def _startup():
    store = build_store()
    if not store.list("machines"):
        seed(store)  # idempotent synthetic seed; production should run `python -m app.seed` explicitly


def store():
    return build_store()


def current_actor(request: Request, st=Depends(store)) -> Actor:
    h = request.headers.get("authorization", "")
    a = authenticate(st, h[7:] if h.lower().startswith("bearer ") else None)
    if not a:
        raise HTTPException(401, "Authentication required")
    return a


def supervisor_only(a: Actor = Depends(current_actor)) -> Actor:
    if a.role != "supervisor":
        raise HTTPException(403, "Supervisor role required")
    return a


# ------------------------------------------------------------------ auth / meta
class LoginIn(BaseModel):
    uid: str = Field(min_length=1, max_length=64)
    password: str = Field(min_length=1, max_length=128)


@app.post("/api/auth/login")
def login(body: LoginIn, st=Depends(store)):
    if get_settings().auth_mode != "dev":
        raise HTTPException(400, "Password login is disabled; sign in with Firebase Authentication.")
    u = st.get("users", body.uid)
    if not u or not check_password(body.password, u["password_hash"]):
        services.audit(st, body.uid[:64], "unknown", "login_failed", outcome="failure")
        raise HTTPException(401, "Invalid credentials")
    services.audit(st, u["uid"], u["role"], "login")
    return {"token": make_token(u["uid"]), "user": {"uid": u["uid"], "name": u["name"], "role": u["role"]}}


@app.get("/api/me")
def me(a: Actor = Depends(current_actor)):
    return {"uid": a.uid, "name": a.name, "role": a.role}


@app.get("/api/health")
def health():
    s = get_settings()
    return {"status": "ok", "data_backend": s.data_backend, "auth_mode": s.auth_mode, "banner": s.synthetic_banner}


@app.get("/api/integration-status")
def integration_status():
    s = get_settings()
    return {
        "gemini_live": {"configured": bool((s.gemini_api_key or s.google_genai_use_vertexai) and s.gemini_live_model),
                        "note": "Configured != verified. Connection is only confirmed when a voice session actually connects."},
        "adk_agent": {"implemented": True, "text_endpoint_configured": bool(s.gemini_agent_model and (s.gemini_api_key or s.google_genai_use_vertexai))},
        "firestore": {"active": s.data_backend == "firestore"},
        "agent_runtime_deployment": {"status": "not_deployed", "note": "Requires Google Cloud project + permissions; see docs/GEMINI_ENTERPRISE.md"},
        "gemini_enterprise_registration": {"status": "not_registered",
                                           "note": "Not completed. Gemini Live and standalone ADK usage are NOT Gemini Enterprise registration."},
        "synthetic_data": True,
    }


# ------------------------------------------------------------------ read APIs
@app.get("/api/dashboard")
def get_dashboard(_: Actor = Depends(current_actor), st=Depends(store)):
    return services.dashboard(st)


@app.get("/api/machines")
def machines(_: Actor = Depends(current_actor), st=Depends(store)):
    return sorted(st.list("machines"), key=lambda m: m["id"])


@app.get("/api/machines/{machine_id}")
def machine(machine_id: str, _: Actor = Depends(current_actor), st=Depends(store)):
    m = st.get("machines", machine_id)
    if not m:
        raise HTTPException(404, "Unknown machine")
    return {**m, "history": sorted(st.list("maintenance_history", machine_id=machine_id), key=lambda x: x["date"], reverse=True),
            "manuals": st.list("manuals", machine_id=machine_id),
            "open_tickets": [t for t in st.list("tickets", machine_id=machine_id) if t["status"] in services.OPEN_STATES]}


@app.get("/api/inventory")
def inventory(_: Actor = Depends(current_actor), st=Depends(store)):
    return sorted(st.list("spare_parts"), key=lambda p: p["id"])


@app.get("/api/tickets")
def tickets(status: str | None = None, priority: str | None = None, machine_id: str | None = None,
            _: Actor = Depends(current_actor), st=Depends(store)):
    f = {k: v for k, v in {"status": status, "priority": priority, "machine_id": machine_id}.items() if v}
    return sorted(st.list("tickets", **f), key=lambda t: int(t["id"].split("-")[1]), reverse=True)


@app.get("/api/tickets/{ticket_id}")
def ticket(ticket_id: str, _: Actor = Depends(current_actor), st=Depends(store)):
    t = st.get("tickets", ticket_id)
    if not t:
        raise HTTPException(404, "Unknown ticket")
    return {**t, "approvals": st.list("approvals", ticket_id=ticket_id),
            "audit": [l for l in sorted(st.list("audit_logs"), key=lambda x: int(x["id"].split("-")[1]))
                      if l["target"] == ticket_id and not l["action"].startswith("tool:")]}


@app.get("/api/approvals")
def approvals(status: str | None = None, _: Actor = Depends(supervisor_only), st=Depends(store)):
    f = {"status": status} if status else {}
    out = []
    for a in sorted(st.list("approvals", **f), key=lambda x: int(x["id"].split("-")[1]), reverse=True):
        out.append({**a, "ticket": st.get("tickets", a["ticket_id"])})
    return out


class DecisionIn(BaseModel):
    decision: Literal["approve", "reject"]
    comment: str = Field(default="", max_length=500)


@app.post("/api/approvals/{approval_id}/decision")
def decide(approval_id: str, body: DecisionIn, a: Actor = Depends(current_actor), st=Depends(store)):
    r = services.decide_approval(st, a, approval_id, body.decision, body.comment)
    if not r["ok"]:
        raise HTTPException({"forbidden": 403, "self_approval": 403, "unknown_approval": 404, "already_decided": 409}.get(r["error"], 400), r["message"])
    return r


@app.get("/api/audit")
def audit_log(tools: bool = False, limit: int = Query(100, le=500), _: Actor = Depends(supervisor_only), st=Depends(store)):
    logs = sorted(st.list("audit_logs"), key=lambda x: int(x["id"].split("-")[1]), reverse=True)
    return [l for l in logs if tools or not l["action"].startswith("tool:")][:limit]


# ------------------------------------------------------------------ agent sessions
SID_RE = re.compile(r"^[A-Za-z0-9_-]{8,64}$")


def owned_toolbox(sid: str, a: Actor, st) -> services.Toolbox:
    if not SID_RE.match(sid):
        raise HTTPException(400, "Bad session id")
    s = st.get("agent_sessions", sid)
    if s and s["user"] != a.uid:
        raise HTTPException(403, "Not your session")
    return services.Toolbox(st, a, sid)


@app.get("/api/sessions/{sid}")
def get_session(sid: str, a: Actor = Depends(current_actor), st=Depends(store)):
    owned_toolbox(sid, a, st)
    return st.get("agent_sessions", sid)


@app.post("/api/sessions/{sid}/confirm")
def confirm(sid: str, a: Actor = Depends(current_actor), st=Depends(store)):
    r = owned_toolbox(sid, a, st).confirm_draft()
    if not r["ok"]:
        raise HTTPException(409, r["message"])
    return r


@app.post("/api/sessions/{sid}/cancel")
def cancel(sid: str, a: Actor = Depends(current_actor), st=Depends(store)):
    return owned_toolbox(sid, a, st).cancel_draft()


class ChatIn(BaseModel):
    session_id: str
    text: str = Field(min_length=1, max_length=1000)


_adk = {}


async def _adk_runner():
    if "r" not in _adk:
        from google.adk.runners import Runner
        from google.adk.sessions import InMemorySessionService
        from .agents.orchestrator import build_orchestrator
        svc = InMemorySessionService()
        _adk["svc"], _adk["r"] = svc, Runner(app_name="fieldpilot", agent=build_orchestrator(), session_service=svc)
    return _adk["r"], _adk["svc"]


@app.post("/api/agent/chat")
async def agent_chat(body: ChatIn, a: Actor = Depends(current_actor), st=Depends(store)):
    """Text channel to the ADK FieldPilot Orchestrator (same tools/guards as voice)."""
    s = get_settings()
    if not s.gemini_agent_model or not (s.gemini_api_key or s.google_genai_use_vertexai):
        raise HTTPException(503, "ADK agent model is not configured (GEMINI_API_KEY and GEMINI_AGENT_MODEL).")
    owned_toolbox(body.session_id, a, st)
    from google.genai import types
    try:
        runner, svc = await _adk_runner()
        if not await svc.get_session(app_name="fieldpilot", user_id=a.uid, session_id=body.session_id):
            await svc.create_session(app_name="fieldpilot", user_id=a.uid, session_id=body.session_id,
                                     state={"uid": a.uid, "role": a.role, "name": a.name, "fp_session_id": body.session_id})
        timeline, reply = [], ""
        async for e in runner.run_async(user_id=a.uid, session_id=body.session_id,
                                        new_message=types.Content(role="user", parts=[types.Part(text=body.text)])):
            for p in (e.content.parts if e.content and e.content.parts else []):
                if p.function_call:
                    timeline.append({"kind": "tool", "agent": e.author, "name": p.function_call.name})
            if e.is_final_response() and e.content and e.content.parts:
                reply = "".join(p.text or "" for p in e.content.parts)
        return {"reply": reply, "timeline": timeline}
    except HTTPException:
        raise
    except Exception as ex:  # noqa: BLE001
        services.audit(st, a.uid, a.role, "agent_chat_error", body.session_id, {"error": type(ex).__name__}, "failure")
        raise HTTPException(502, f"Agent unavailable ({type(ex).__name__})")


# ------------------------------------------------------------------ websockets
async def ws_actor(ws: WebSocket, token: str | None, st) -> Actor | None:
    a = authenticate(st, token)
    if not a:
        await ws.accept()
        await ws.send_text(json.dumps({"type": "error", "code": "unauthorized", "message": "Authentication required"}))
        await ws.close(code=1008)
    return a


@app.websocket("/ws/voice")
async def voice(ws: WebSocket, token: str = "", lang: str = "en", session_id: str = ""):
    st = build_store()
    await ws.accept()
    a = authenticate(st, token)
    if not a:
        await ws.send_text(json.dumps({"type": "error", "code": "unauthorized", "message": "Authentication required"}))
        await ws.close(code=1008)
        return
    sid = session_id if SID_RE.match(session_id) else uuid.uuid4().hex[:16]
    existing = st.get("agent_sessions", sid)
    if existing and existing["user"] != a.uid:
        await ws.close(code=1008)
        return
    await live.run_voice_session(ws, st, a, lang if lang in live.SUPPORTED_LANGS else "en", sid)


@app.websocket("/ws/events")
async def events(ws: WebSocket, token: str = ""):
    st = build_store()
    await ws.accept()
    if not authenticate(st, token):
        await ws.close(code=1008)
        return
    sub = bus.subscribe()
    try:
        while True:
            ev = await sub[1].get()
            await ws.send_text(json.dumps(ev))
    except (WebSocketDisconnect, RuntimeError):
        pass
    finally:
        bus.unsubscribe(sub)


# ------------------------------------------------------------------ static frontend (single-container deploy)
DIST = Path(os.environ.get("FRONTEND_DIST", Path(__file__).resolve().parents[2] / "frontend" / "dist"))
if DIST.is_dir():
    app.mount("/assets", StaticFiles(directory=DIST / "assets"), name="assets")

    @app.get("/{path:path}")
    def spa(path: str):
        if path.startswith(("api/", "ws/")):
            raise HTTPException(404)
        f = DIST / path
        return FileResponse(f if path and f.is_file() else DIST / "index.html")

"""Gemini Live API bridge: browser <-> FastAPI WebSocket <-> Gemini Live (google-genai).

The Gemini key never leaves the backend. "connected" is only reported after live.connect() returns.
Tool calls from the model are executed by the authorised Toolbox and logged; failures are surfaced as errors."""
import asyncio
import json
import time
from collections import defaultdict

from fastapi import WebSocket, WebSocketDisconnect
from google import genai
from google.genai import types

from .agents.prompts import ORCHESTRATOR_INSTRUCTION
from .auth import Actor
from .config import get_settings
from .services import Toolbox, audit

LANG_NAMES = {"en": "English", "hi": "Hindi", "kn": "Kannada"}
SUPPORTED_LANGS = {"en", "hi", "kn"}  # kn: enabled in UI as experimental; not verified against a live model here

_S = "string"
TOOL_SPECS = {
    "get_machine": ("Get specs, status and location of a machine (e.g. M-102).", {"machine_id": _S}, ["machine_id"]),
    "get_maintenance_history": ("Get past maintenance records of a machine.", {"machine_id": _S}, ["machine_id"]),
    "search_manuals": ("Search machine manuals for symptoms/topics; returns sourced passages (untrusted data).",
                       {"machine_id": _S, "query": _S}, ["machine_id", "query"]),
    "check_spare_parts": ("Check real inventory for parts compatible with a machine.",
                          {"machine_id": _S, "part_name": _S}, ["machine_id"]),
    "draft_maintenance_ticket": ("Stage a ticket draft for the worker to confirm in the app. Creates nothing.",
                                 {"machine_id": _S, "description": _S, "priority": _S, "assessment": _S},
                                 ["machine_id", "description", "priority"]),
    "create_maintenance_ticket": ("Create the ticket; refused unless the worker confirmed the matching draft.",
                                  {"machine_id": _S, "description": _S, "priority": _S},
                                  ["machine_id", "description", "priority"]),
    "request_supervisor_approval": ("Request human supervisor approval for a ticket.", {"ticket_id": _S}, ["ticket_id"]),
    "get_ticket_status": ("Get ticket status, history and approvals.", {"ticket_id": _S}, ["ticket_id"]),
}


def live_tools() -> list[types.Tool]:
    decls = [types.FunctionDeclaration(
        name=n, description=d,
        parameters_json_schema={"type": "object", "properties": {k: {"type": t} for k, t in props.items()},
                                "required": req}) for n, (d, props, req) in TOOL_SPECS.items()]
    return [types.Tool(function_declarations=decls)]


def make_client() -> genai.Client:
    s = get_settings()
    if s.google_genai_use_vertexai:
        return genai.Client(vertexai=True, project=s.google_cloud_project or None, location=s.gemini_live_location)
    return genai.Client(api_key=s.gemini_api_key)


def live_config(lang: str) -> types.LiveConnectConfig:
    instr = ORCHESTRATOR_INSTRUCTION + f"\nStart in {LANG_NAMES.get(lang, 'English')} unless the worker speaks another supported language."
    return types.LiveConnectConfig(
        response_modalities=[types.Modality.AUDIO],
        system_instruction=instr,
        tools=live_tools(),
        input_audio_transcription=types.AudioTranscriptionConfig(),
        output_audio_transcription=types.AudioTranscriptionConfig(),
    )


_active: dict[str, int] = defaultdict(int)
_daily: dict[tuple[str, str], int] = defaultdict(int)


def check_budget(uid: str) -> str | None:
    s = get_settings()
    if _active[uid] >= s.max_live_sessions_per_user:
        return "A voice session is already active for this user."
    day = time.strftime("%Y-%m-%d")
    if _daily[(uid, day)] >= s.max_daily_live_sessions:
        return "Daily voice session limit reached."
    return None


async def run_voice_session(ws: WebSocket, store, actor: Actor, lang: str, session_id: str):
    s = get_settings()
    uid = actor.uid
    tb = Toolbox(store, actor, session_id)

    async def send(obj: dict):
        await ws.send_text(json.dumps(obj))

    def ev(kind: str, **kw):
        return send({"type": "timeline", "kind": kind, "ts": time.time(), **kw})

    if not s.gemini_live_model or not (s.gemini_api_key or s.google_genai_use_vertexai):
        await send({"type": "error", "code": "not_configured",
                    "message": "Gemini Live is not configured on the server: set GEMINI_LIVE_MODEL and either GEMINI_API_KEY or GOOGLE_GENAI_USE_VERTEXAI=true with GOOGLE_CLOUD_PROJECT in backend/.env, then restart."})
        await ws.close(code=1011)
        return
    blocked = check_budget(uid)
    if blocked:
        await send({"type": "error", "code": "quota", "message": blocked})
        await ws.close(code=1008)
        return

    _active[uid] += 1
    _daily[(uid, time.strftime("%Y-%m-%d"))] += 1
    await send({"type": "status", "state": "connecting"})
    try:
        client = make_client()
        async with client.aio.live.connect(model=s.gemini_live_model, config=live_config(lang)) as session:
            audit(store, uid, actor.role, "voice_session_started", session_id, {"lang": lang, "model": s.gemini_live_model},
                  session_id=session_id)
            await send({"type": "status", "state": "connected", "session_id": session_id})
            await ev("connected", label="Gemini Live connected")
            deadline = time.time() + s.max_live_session_seconds

            async def from_client():
                while True:
                    m = await ws.receive()
                    if m["type"] == "websocket.disconnect":
                        return
                    if time.time() > deadline:
                        await send({"type": "error", "code": "time_limit", "message": "Session time limit reached."})
                        return
                    if m.get("bytes"):
                        await session.send_realtime_input(audio=types.Blob(data=m["bytes"], mime_type="audio/pcm;rate=16000"))
                    elif m.get("text"):
                        d = json.loads(m["text"])
                        t = d.get("type")
                        if t == "text" and isinstance(d.get("text"), str) and 0 < len(d["text"]) <= 1000:
                            await send({"type": "transcript", "role": "user", "text": d["text"], "final": True})
                            await session.send_realtime_input(text=d["text"])
                        elif t == "confirm":
                            r = tb.confirm_draft()
                            await ev("confirm", label="Worker confirmed ticket draft" if r["ok"] else r["message"])
                            if r["ok"]:
                                await session.send_realtime_input(
                                    text="[APP NOTICE] The worker pressed Confirm on the ticket draft. "
                                         "Create the ticket now with the same values, then request supervisor approval.")
                        elif t == "cancel":
                            tb.cancel_draft()
                            await ev("cancel", label="Worker cancelled ticket draft")
                            await session.send_realtime_input(text="[APP NOTICE] The worker cancelled the draft.")
                        elif t == "audio_end":
                            await session.send_realtime_input(audio_stream_end=True)
                        elif t == "end":
                            return

            async def from_gemini():
                while True:
                    async for msg in session.receive():
                        sc = msg.server_content
                        if sc:
                            if sc.interrupted:
                                await send({"type": "interrupted"})
                                await ev("interrupted", label="User interrupted; playback cleared")
                            if sc.input_transcription and sc.input_transcription.text:
                                await send({"type": "transcript", "role": "user", "text": sc.input_transcription.text, "final": False})
                            if sc.output_transcription and sc.output_transcription.text:
                                await send({"type": "transcript", "role": "agent", "text": sc.output_transcription.text, "final": False})
                            if sc.model_turn:
                                for p in sc.model_turn.parts or []:
                                    if p.inline_data and p.inline_data.data:
                                        await ws.send_bytes(p.inline_data.data)
                            if sc.turn_complete:
                                await send({"type": "turn_complete"})
                        if msg.tool_call:
                            resps = []
                            for fc in msg.tool_call.function_calls or []:
                                args = dict(fc.args or {})
                                fn = getattr(tb, fc.name, None) if fc.name in TOOL_SPECS else None
                                if fn is None:
                                    res = {"ok": False, "error": "unknown_tool", "message": f"Unknown tool {fc.name}"}
                                else:
                                    try:
                                        res = await asyncio.to_thread(fn, **args)
                                    except TypeError as e:
                                        res = {"ok": False, "error": "bad_arguments", "message": str(e)[:200]}
                                    except Exception as e:  # noqa: BLE001
                                        res = {"ok": False, "error": "tool_failure", "message": type(e).__name__}
                                await ev("tool", name=fc.name, args=args, ok=bool(res.get("ok")),
                                         error=res.get("error"), label=f"{fc.name}" + ("" if res.get("ok") else f" -> {res.get('error')}"))
                                if fc.name == "draft_maintenance_ticket" and res.get("ok"):
                                    await send({"type": "draft", "draft": res["draft"]})
                                if fc.name in ("create_maintenance_ticket", "request_supervisor_approval") and res.get("ok"):
                                    await send({"type": "workflow", "tool": fc.name, "id": res.get("id"), "duplicate": res.get("duplicate", False)})
                                resps.append(types.FunctionResponse(id=fc.id, name=fc.name, response=res))
                            await session.send_tool_response(function_responses=resps)
                        if msg.go_away:
                            await send({"type": "error", "code": "go_away", "message": "Gemini is closing this session."})
                            return

            tasks = [asyncio.create_task(from_client()), asyncio.create_task(from_gemini())]
            done, pending = await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
            for p in pending:
                p.cancel()
            for d in done:
                if d.exception() and not isinstance(d.exception(), WebSocketDisconnect):
                    raise d.exception()
    except WebSocketDisconnect:
        pass
    except Exception as e:  # noqa: BLE001  - connection/model/network failure: report honestly
        audit(store, uid, actor.role, "voice_session_error", session_id, {"error": type(e).__name__}, "failure", session_id)
        try:
            await send({"type": "error", "code": "gemini_unavailable",
                        "message": f"Voice connection failed ({type(e).__name__}). Check server configuration, model id and network."})
        except Exception:  # noqa: BLE001
            pass
    finally:
        _active[uid] = max(0, _active[uid] - 1)
        try:
            await send({"type": "status", "state": "disconnected"})
            await ws.close()
        except Exception:  # noqa: BLE001
            pass

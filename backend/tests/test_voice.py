"""Voice bridge tests use a FAKE Gemini Live session (no network). They verify our bridge logic only;
they do NOT prove connectivity to the real Gemini Live API."""
import contextlib
import json

import pytest
from google.genai import types

from app import live
from app.config import get_settings

from .conftest import login


def recv_until(ws, pred, limit=30):
    seen = []
    for _ in range(limit):
        m = ws.receive()
        if m.get("text") is not None:
            d = json.loads(m["text"])
            seen.append(d)
            if pred(d):
                return seen
        elif m.get("bytes") is not None:
            seen.append({"type": "audio", "n": len(m["bytes"])})
    raise AssertionError(f"not found in {seen}")


class FakeSession:
    def __init__(self, script):
        self.script, self.inputs, self.tool_responses = script, [], []

    async def send_realtime_input(self, **kw):
        self.inputs.append(kw)

    async def send_tool_response(self, function_responses):
        self.tool_responses.extend(function_responses)

    async def receive(self):
        import asyncio
        for m in self.script:
            yield m
        await asyncio.sleep(30)


def fake_client(session=None, fail=None):
    class C:
        class aio:
            class live:
                @staticmethod
                @contextlib.asynccontextmanager
                async def connect(model, config):
                    if fail:
                        raise fail
                    yield session
    return C()


@pytest.fixture()
def configured(monkeypatch):
    s = get_settings()
    monkeypatch.setattr(s, "gemini_api_key", "fake")
    monkeypatch.setattr(s, "gemini_live_model", "fake-live-model")
    live._active.clear()
    live._daily.clear()


def token(client):
    return login(client, "worker1", "worker123")["Authorization"][7:]


def test_voice_requires_auth(client):
    with client.websocket_connect("/ws/voice?token=bad") as ws:
        assert ws.receive_json()["code"] == "unauthorized"


def test_voice_not_configured_never_fakes_connection(client):
    with client.websocket_connect(f"/ws/voice?token={token(client)}") as ws:
        msgs = recv_until(ws, lambda d: d["type"] == "error")
        assert msgs[-1]["code"] == "not_configured"
        assert not any(m.get("state") == "connected" for m in msgs)


def test_voice_network_failure_reported(client, configured, monkeypatch):
    monkeypatch.setattr(live, "make_client", lambda: fake_client(fail=ConnectionError("down")))
    with client.websocket_connect(f"/ws/voice?token={token(client)}") as ws:
        msgs = recv_until(ws, lambda d: d["type"] == "error")
        assert msgs[-1]["code"] == "gemini_unavailable"
        assert not any(m.get("state") == "connected" for m in msgs)


def test_voice_connect_tool_call_audio_and_interrupt(client, configured, monkeypatch):
    call = types.LiveServerToolCall(function_calls=[types.FunctionCall(id="1", name="get_machine", args={"machine_id": "M-102"}),
                                                    types.FunctionCall(id="2", name="get_machine", args={"machine_id": "M-999"})])
    script = [
        types.LiveServerMessage(tool_call=call),
        types.LiveServerMessage(server_content=types.LiveServerContent(
            model_turn=types.Content(parts=[types.Part(inline_data=types.Blob(data=b"\x00\x01" * 10, mime_type="audio/pcm;rate=24000"))]),
            output_transcription=types.Transcription(text="Machine found"))),
        types.LiveServerMessage(server_content=types.LiveServerContent(interrupted=True)),
    ]
    sess = FakeSession(script)
    monkeypatch.setattr(live, "make_client", lambda: fake_client(sess))
    with client.websocket_connect(f"/ws/voice?token={token(client)}&lang=hi") as ws:
        msgs = recv_until(ws, lambda d: d["type"] == "interrupted")
        types_seen = [m["type"] for m in msgs]
        assert {"status", "audio", "transcript", "interrupted"} <= set(types_seen)
        assert next(m for m in msgs if m["type"] == "status")["state"] == "connecting"
        assert any(m.get("state") == "connected" for m in msgs)
        tools = [m for m in msgs if m["type"] == "timeline" and m.get("kind") == "tool"]
        assert [t["ok"] for t in tools] == [True, False] and tools[1]["error"] == "unknown_machine"
        ws.send_bytes(b"\x00\x00" * 160)
        ws.send_text(json.dumps({"type": "text", "text": "hello"}))
        ws.send_text(json.dumps({"type": "end"}))
        recv_until(ws, lambda d: d.get("state") == "disconnected")
    assert [r.response["ok"] for r in sess.tool_responses] == [True, False]
    assert sess.inputs[0]["audio"].mime_type == "audio/pcm;rate=16000"
    assert any(i.get("text") == "hello" for i in sess.inputs)


def test_voice_confirmation_via_ui_enables_ticket(client, configured, monkeypatch, store):
    d = {"machine_id": "M-102", "description": "Pump M-102 overheating and noisy", "priority": "high"}
    script = [types.LiveServerMessage(tool_call=types.LiveServerToolCall(function_calls=[
        types.FunctionCall(id="1", name="draft_maintenance_ticket", args=d),
        types.FunctionCall(id="2", name="create_maintenance_ticket", args=d)]))]  # create BEFORE confirm
    sess = FakeSession(script)
    monkeypatch.setattr(live, "make_client", lambda: fake_client(sess))
    with client.websocket_connect(f"/ws/voice?token={token(client)}&session_id=voice-sess-0001") as ws:
        recv_until(ws, lambda d: d["type"] == "draft")
        recv_until(ws, lambda m: m.get("kind") == "tool" and m.get("name") == "create_maintenance_ticket")
        assert store.list("tickets") == []  # model cannot bypass confirmation
        ws.send_text(json.dumps({"type": "confirm"}))
        recv_until(ws, lambda m: m.get("kind") == "confirm")
        ws.send_text(json.dumps({"type": "end"}))
    assert store.get("agent_sessions", "voice-sess-0001")["confirmed"] is True
    assert sess.tool_responses[1].response["error"] == "confirmation_required"


def test_voice_daily_budget(client, configured, monkeypatch):
    monkeypatch.setattr(get_settings(), "max_daily_live_sessions", 0)
    with client.websocket_connect(f"/ws/voice?token={token(client)}") as ws:
        assert recv_until(ws, lambda d: d["type"] == "error")[-1]["code"] == "quota"


def test_adk_orchestrator_structure():
    from app.agents.orchestrator import build_orchestrator
    a = build_orchestrator("test-model-id")
    assert a.name == "fieldpilot_orchestrator"
    assert {t.name for t in a.tools} == {"knowledge_agent", "diagnostic_agent", "inventory_agent", "workflow_agent"}


def test_adk_tools_use_authenticated_state(store):
    from app.agents import tools

    class Ctx:
        class session: id = "abc"
        state = {"uid": "worker1", "role": "worker", "fp_session_id": "sess-adk-0001"}

    assert tools.get_machine("M-102", Ctx())["ok"]
    Ctx.state = {}
    with pytest.raises(PermissionError):
        tools.get_machine("M-102", Ctx())

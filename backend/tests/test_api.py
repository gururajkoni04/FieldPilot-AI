import json

from .conftest import DESC, login


def mk_ticket(client, h, sid="sess-api-0001"):
    from app.auth import Actor
    from app.deps import build_store
    from app.services import Toolbox
    tb = Toolbox(build_store(), Actor("worker1", "worker"), sid)
    tb.draft_maintenance_ticket("M-102", DESC, "high", "x")
    assert client.post(f"/api/sessions/{sid}/confirm", headers=h).status_code == 200
    tid = tb.create_maintenance_ticket("M-102", DESC, "high")["id"]
    tb.request_supervisor_approval(tid)
    return tid


def test_unauthenticated_access_rejected(client):
    for p in ("/api/dashboard", "/api/machines", "/api/inventory", "/api/tickets", "/api/approvals", "/api/audit"):
        assert client.get(p).status_code == 401, p
    assert client.get("/api/dashboard", headers={"Authorization": "Bearer junk"}).status_code == 401


def test_bad_login(client):
    assert client.post("/api/auth/login", json={"uid": "worker1", "password": "nope"}).status_code == 401
    assert client.post("/api/auth/login", json={"uid": "", "password": "x"}).status_code == 422


def test_dashboard_from_db(client, worker_h):
    d = client.get("/api/dashboard", headers=worker_h).json()
    assert d["registered_machines"] == 5 and d["operational_machines"] == 4
    assert d["open_tickets"] == 0 and d["pending_approvals"] == 0 and d["synthetic"] is True
    mk_ticket(client, worker_h)
    d = client.get("/api/dashboard", headers=worker_h).json()
    assert d["open_tickets"] == 1 and d["pending_approvals"] == 1


def test_machine_registry_and_unknown(client, worker_h):
    assert len(client.get("/api/machines", headers=worker_h).json()) == 5
    m = client.get("/api/machines/M-102", headers=worker_h).json()
    assert m["history"] and m["manuals"]
    assert client.get("/api/machines/M-999", headers=worker_h).status_code == 404


def test_worker_cannot_use_supervisor_endpoints(client, worker_h):
    assert client.get("/api/approvals", headers=worker_h).status_code == 403
    assert client.get("/api/audit", headers=worker_h).status_code == 403
    assert client.post("/api/approvals/A-5001/decision", headers=worker_h, json={"decision": "approve"}).status_code in (403,)


def test_supervisor_approves_and_ticket_updates(client, worker_h, sup_h):
    tid = mk_ticket(client, worker_h)
    pend = client.get("/api/approvals?status=pending", headers=sup_h).json()
    assert pend[0]["ticket_id"] == tid
    r = client.post(f"/api/approvals/{pend[0]['id']}/decision", headers=sup_h, json={"decision": "approve", "comment": "go"})
    assert r.status_code == 200
    t = client.get(f"/api/tickets/{tid}", headers=worker_h).json()
    assert t["status"] == "approved" and t["approvals"][0]["decided_by"] == "supervisor1"
    assert any(a["action"] == "approval_approved" for a in t["audit"])
    assert client.post(f"/api/approvals/{pend[0]['id']}/decision", headers=sup_h, json={"decision": "reject"}).status_code == 409


def test_supervisor_rejects(client, worker_h, sup_h):
    tid = mk_ticket(client, worker_h)
    aid = client.get("/api/approvals", headers=sup_h).json()[0]["id"]
    assert client.post(f"/api/approvals/{aid}/decision", headers=sup_h, json={"decision": "reject"}).status_code == 200
    assert client.get(f"/api/tickets/{tid}", headers=sup_h).json()["status"] == "rejected"


def test_invalid_decision_payload(client, sup_h):
    assert client.post("/api/approvals/A-1/decision", headers=sup_h, json={"decision": "maybe"}).status_code == 422


def test_ticket_filters(client, worker_h):
    mk_ticket(client, worker_h)
    assert len(client.get("/api/tickets?priority=high", headers=worker_h).json()) == 1
    assert client.get("/api/tickets?priority=low", headers=worker_h).json() == []
    assert client.get("/api/tickets/T-9999", headers=worker_h).status_code == 404


def test_cannot_confirm_someone_elses_session(client, worker_h):
    from app.auth import Actor
    from app.deps import build_store
    from app.services import Toolbox
    Toolbox(build_store(), Actor("worker2", "worker"), "sess-other-01").draft_maintenance_ticket("M-102", DESC, "low")
    assert client.post("/api/sessions/sess-other-01/confirm", headers=worker_h).status_code == 403


def test_confirm_without_draft(client, worker_h):
    assert client.post("/api/sessions/sess-empty-001/confirm", headers=worker_h).status_code == 409


def test_chat_not_configured_returns_503(client, worker_h):
    r = client.post("/api/agent/chat", headers=worker_h, json={"session_id": "sess-chat-001", "text": "hi"})
    assert r.status_code == 503


def test_integration_status_is_honest(client):
    s = client.get("/api/integration-status").json()
    assert s["gemini_enterprise_registration"]["status"] == "not_registered"
    assert s["gemini_live"]["configured"] is False


def test_rate_limit(client, monkeypatch):
    from app.config import get_settings
    monkeypatch.setattr(get_settings(), "rate_limit_per_minute", 3)
    from app import main
    main._hits.clear()
    codes = [client.get("/api/health").status_code for _ in range(6)]
    assert 429 in codes
    main._hits.clear()

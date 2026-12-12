from app.auth import Actor
from app.services import Toolbox, decide_approval

from .conftest import DESC


def test_machine_identification(tb):
    r = tb.get_machine("M-102")
    assert r["ok"] and r["machine"]["name"] == "Centrifugal Pump" and r["machine"]["synthetic"] is True


def test_unknown_and_malformed_machine(tb):
    assert tb.get_machine("M-999")["error"] == "unknown_machine"
    assert tb.get_machine("'; DROP")["error"] == "invalid_machine_id"
    assert tb.search_manuals("M-999", "noise")["error"] == "unknown_machine"
    assert tb.check_spare_parts("M-999", "bearing")["error"] == "unknown_machine"
    assert tb.get_maintenance_history("M-999")["error"] == "unknown_machine"


def test_history(tb):
    h = tb.get_maintenance_history("M-102")
    assert h["count"] == 3 and h["history"][0]["date"] >= h["history"][-1]["date"]


def test_manual_retrieval_with_sources_and_hazard(tb):
    r = tb.search_manuals("M-102", "overheating and unusual noise")
    assert r["count"] >= 2
    assert all(p["source"].startswith("SYNTHETIC-MANUAL/M-102") for p in r["passages"])
    assert r["hazard_detected"] and "supervisor" in r["safety_escalation"]
    assert "untrusted" in r["untrusted_content_notice"].lower()


def test_manual_scoped_to_machine(tb):
    r = tb.search_manuals("M-101", "bearing overheating")
    assert all("M-101" in p["source"] for p in r["passages"])


def test_inventory_from_database(tb, store):
    r = tb.check_spare_parts("M-102", "bearing")
    assert r["parts"][0]["quantity"] == 4 and r["parts"][0]["status"] == "in_stock"
    seal = tb.check_spare_parts("M-102", "seal")["parts"][0]
    assert seal["quantity"] == 0 and seal["status"] == "out_of_stock"
    store.update("spare_parts", "P-6309", {"quantity": 1})  # DB is the source of truth
    assert tb.check_spare_parts("M-102", "bearing")["parts"][0]["quantity"] == 1
    assert tb.check_spare_parts("M-101", "bearing")["parts"] == []  # incompatible parts hidden


def test_create_requires_confirmation(tb, store):
    d = tb.draft_maintenance_ticket("M-102", DESC, "high", "possible bearing wear")
    assert d["ok"] and d["status"] == "awaiting_worker_confirmation"
    assert store.list("tickets") == []
    r = tb.create_maintenance_ticket("M-102", DESC, "high")
    assert r["error"] == "confirmation_required" and store.list("tickets") == []


def test_create_after_confirm_and_mismatch_rejected(tb, store):
    tb.draft_maintenance_ticket("M-102", DESC, "high")
    tb.confirm_draft()
    assert tb.create_maintenance_ticket("M-102", DESC, "critical")["error"] == "draft_mismatch"
    assert tb.create_maintenance_ticket("M-101", DESC, "high")["error"] == "draft_mismatch"
    r = tb.create_maintenance_ticket("M-102", DESC, "high")
    assert r["ok"] and r["id"] == "T-1001" and r["ticket"]["assigned_technician"] == "Asha Rao"
    assert store.get("tickets", "T-1001")["status"] == "open"


def test_confirmation_is_single_use(tb):
    tb.draft_maintenance_ticket("M-102", DESC, "high")
    tb.confirm_draft()
    assert tb.create_maintenance_ticket("M-102", DESC, "high")["ok"]
    assert tb.create_maintenance_ticket("M-102", DESC, "high")["error"] == "confirmation_required"


def test_duplicate_prevention_across_sessions(store, worker):
    ids = []
    for sid in ("sess-aaaaaaaa", "sess-bbbbbbbb"):
        t = Toolbox(store, worker, sid)
        t.draft_maintenance_ticket("M-102", DESC, "high")
        t.confirm_draft()
        r = t.create_maintenance_ticket("M-102", DESC, "high")
        ids.append((r["id"], r["duplicate"]))
    assert ids[0] == ("T-1001", False) and ids[1] == ("T-1001", True)
    assert len(store.list("tickets")) == 1


def test_draft_validation(tb):
    assert tb.draft_maintenance_ticket("M-102", DESC, "urgent!!")["error"] == "invalid_priority"
    assert tb.draft_maintenance_ticket("M-102", "short", "low")["error"] == "invalid_description"
    assert tb.draft_maintenance_ticket("M-404", DESC, "low")["error"] == "unknown_machine"


def _ticket(tb):
    tb.draft_maintenance_ticket("M-102", DESC, "high")
    tb.confirm_draft()
    return tb.create_maintenance_ticket("M-102", DESC, "high")["id"]


def test_approval_flow_and_idempotent_request(tb, store):
    tid = _ticket(tb)
    a = tb.request_supervisor_approval(tid)
    assert a["ok"] and not a["duplicate"] and store.get("tickets", tid)["status"] == "pending_approval"
    assert tb.request_supervisor_approval(tid)["duplicate"] is True
    assert len(store.list("approvals")) == 1


def test_request_approval_only_by_creator(tb, store):
    tid = _ticket(tb)
    other = Toolbox(store, Actor("worker2", "worker"), "sess-cccccccc")
    assert other.request_supervisor_approval(tid)["error"] == "forbidden"


def test_supervisor_decisions_and_audit(tb, store):
    tid = _ticket(tb)
    aid = tb.request_supervisor_approval(tid)["id"]
    sup = Actor("supervisor1", "supervisor", "Priya")
    r = decide_approval(store, sup, aid, "approve", "ok")
    assert r["ok"] and store.get("tickets", tid)["status"] == "approved"
    assert store.get("approvals", aid)["decided_by"] == "supervisor1"
    assert decide_approval(store, sup, aid, "reject")["error"] == "already_decided"
    actions = [l["action"] for l in store.list("audit_logs")]
    assert "ticket_created" in actions and "approval_requested" in actions and "approval_approved" in actions


def test_rejection(tb, store):
    tid = _ticket(tb)
    aid = tb.request_supervisor_approval(tid)["id"]
    assert decide_approval(store, Actor("supervisor1", "supervisor"), aid, "reject", "no")["ok"]
    t = store.get("tickets", tid)
    assert t["status"] == "rejected" and [h["status"] for h in t["status_history"]] == ["open", "pending_approval", "rejected"]


def test_worker_and_self_cannot_approve(tb, store):
    tid = _ticket(tb)
    aid = tb.request_supervisor_approval(tid)["id"]
    assert decide_approval(store, Actor("worker1", "worker"), aid, "approve")["error"] == "forbidden"
    # a supervisor who raised the ticket may not approve it
    store.update("tickets", tid, {"created_by": "supervisor1"})
    assert decide_approval(store, Actor("supervisor1", "supervisor"), aid, "approve")["error"] == "self_approval"
    assert store.get("tickets", tid)["status"] == "pending_approval"


def test_agent_has_no_approval_tool():
    from app.agents import tools
    from app.live import TOOL_SPECS
    names = {f.__name__ for f in tools.ALL_TOOLS}
    assert not any("decide" in n or n.startswith("approve") for n in names | set(TOOL_SPECS))
    assert "confirm_draft" not in names and "confirm_draft" not in TOOL_SPECS


def test_tool_calls_are_audit_logged(tb, store):
    tb.get_machine("M-102")
    tb.get_machine("M-999")
    logs = [l for l in store.list("audit_logs") if l["action"] == "tool:get_machine"]
    assert {l["outcome"] for l in logs} == {"success", "failure"}

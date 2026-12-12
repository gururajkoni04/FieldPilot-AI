"""The 10-step demo scenario, driven through the real tool layer and REST API in the order the agent
is instructed to use. The LLM is NOT involved: this verifies the backend workflow, not model behaviour."""
from app.auth import Actor
from app.services import Toolbox

from .conftest import login


def test_demo_scenario_m102_end_to_end(client, store):
    wh, sh = login(client, "worker1", "worker123"), login(client, "supervisor1", "super123")
    tb = Toolbox(store, Actor("worker1", "worker", "Ravi"), "demo-session-001")

    assert tb.get_machine("M-102")["machine"]["specs"]["max_bearing_temp_c"] == 85          # 1-2
    assert tb.get_maintenance_history("M-102")["count"] == 3                                  # 3
    docs = tb.search_manuals("M-102", "overheating unusual noise")                             # 4-5
    assert docs["hazard_detected"] and docs["passages"]
    parts = {p["name"]: p["quantity"] for p in tb.check_spare_parts("M-102", "")["parts"]}   # 6
    assert parts["Mechanical Seal Kit MS-75"] == 0 and parts["Bearing 6309-2RS"] == 4
    d = tb.draft_maintenance_ticket("M-102", "M-102 overheating with unusual noise; possible bearing wear",  # 7-8
                                    "high", "Possible bearing wear or restricted flow; unconfirmed")
    assert d["ok"] and store.list("tickets") == []
    assert client.post("/api/sessions/demo-session-001/confirm", headers=wh).status_code == 200  # worker confirms
    t = tb.create_maintenance_ticket("M-102", d["draft"]["description"], "high")              # 9
    assert t["ok"] and t["ticket"]["status"] == "open"
    ap = tb.request_supervisor_approval(t["id"])                                               # 10
    assert ap["ok"]
    assert client.get("/api/dashboard", headers=wh).json()["pending_approvals"] == 1

    r = client.post(f"/api/approvals/{ap['id']}/decision", headers=sh, json={"decision": "approve", "comment": "Proceed"})
    assert r.status_code == 200
    got = client.get(f"/api/tickets/{t['id']}", headers=wh).json()
    assert got["status"] == "approved"
    acts = [a["action"] for a in got["audit"]]
    assert acts == ["draft_confirmed", "ticket_created", "approval_requested", "approval_approved"] or \
        {"ticket_created", "approval_requested", "approval_approved"} <= set(acts)
    tool_names = {l["action"] for l in store.list("audit_logs") if l["action"].startswith("tool:")}
    assert {"tool:get_machine", "tool:search_manuals", "tool:check_spare_parts", "tool:create_maintenance_ticket"} <= tool_names

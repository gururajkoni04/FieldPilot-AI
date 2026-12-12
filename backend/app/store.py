"""Persistence adapters. Collections: users, machines, maintenance_history, manuals,
spare_parts, technicians, tickets, approvals, audit_logs, agent_sessions (+ counters, idempotency_keys)."""
import copy
import json
import threading
from typing import Any, Protocol

COLLECTIONS = ["users", "machines", "maintenance_history", "manuals", "spare_parts", "technicians",
               "tickets", "approvals", "audit_logs", "agent_sessions"]


class Store(Protocol):
    def get(self, col: str, id: str) -> dict | None: ...
    def put(self, col: str, id: str, doc: dict) -> None: ...
    def create(self, col: str, id: str, doc: dict) -> bool: ...  # atomic create-if-absent
    def update(self, col: str, id: str, fields: dict) -> dict | None: ...
    def list(self, col: str, **eq: Any) -> list[dict]: ...
    def next_id(self, prefix: str, start: int) -> str: ...
    def clear(self) -> None: ...


class MemoryStore:
    """Clearly-labelled development adapter. NOT for production (process-local)."""

    def __init__(self, snapshot: str = ""):
        self._d: dict[str, dict[str, dict]] = {}
        self._lock = threading.RLock()
        self._snapshot = snapshot

    def _flush(self):
        if self._snapshot:
            with open(self._snapshot, "w", encoding="utf-8") as f:
                json.dump(self._d, f)

    def get(self, col, id):
        with self._lock:
            v = self._d.get(col, {}).get(id)
            return copy.deepcopy(v) if v is not None else None

    def put(self, col, id, doc):
        with self._lock:
            self._d.setdefault(col, {})[id] = copy.deepcopy(doc)
            self._flush()

    def create(self, col, id, doc):
        with self._lock:
            c = self._d.setdefault(col, {})
            if id in c:
                return False
            c[id] = copy.deepcopy(doc)
            self._flush()
            return True

    def update(self, col, id, fields):
        with self._lock:
            c = self._d.get(col, {})
            if id not in c:
                return None
            c[id].update(copy.deepcopy(fields))
            self._flush()
            return copy.deepcopy(c[id])

    def list(self, col, **eq):
        with self._lock:
            return [copy.deepcopy(v) for v in self._d.get(col, {}).values()
                    if all(v.get(k) == val for k, val in eq.items())]

    def next_id(self, prefix, start):
        with self._lock:
            c = self._d.setdefault("counters", {})
            n = c.get(prefix, {"n": start - 1})["n"] + 1
            c[prefix] = {"n": n}
            return f"{prefix}-{n}"

    def clear(self):
        with self._lock:
            self._d = {}


class FirestoreStore:
    def __init__(self, project: str, database: str = "(default)"):
        from google.cloud import firestore
        self._fs = firestore
        self.db = firestore.Client(project=project or None, database=database)

    def get(self, col, id):
        s = self.db.collection(col).document(id).get()
        return s.to_dict() if s.exists else None

    def put(self, col, id, doc):
        self.db.collection(col).document(id).set(doc)

    def create(self, col, id, doc):
        from google.api_core.exceptions import AlreadyExists
        try:
            self.db.collection(col).document(id).create(doc)
            return True
        except AlreadyExists:
            return False

    def update(self, col, id, fields):
        ref = self.db.collection(col).document(id)
        if not ref.get().exists:
            return None
        ref.update(fields)
        return ref.get().to_dict()

    def list(self, col, **eq):
        q = self.db.collection(col)
        for k, v in eq.items():
            q = q.where(k, "==", v)
        return [d.to_dict() for d in q.stream()]

    def next_id(self, prefix, start):
        fs = self._fs
        ref = self.db.collection("counters").document(prefix)

        @fs.transactional
        def txn(t):
            snap = ref.get(transaction=t)
            n = (snap.to_dict()["n"] if snap.exists else start - 1) + 1
            t.set(ref, {"n": n})
            return n

        return f"{prefix}-{txn(self.db.transaction())}"

    def clear(self):
        for c in COLLECTIONS + ["counters", "idempotency_keys"]:
            for d in self.db.collection(c).stream():
                d.reference.delete()

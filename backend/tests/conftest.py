import os

os.environ.update({"DATA_BACKEND": "memory", "AUTH_MODE": "dev", "DEV_DATA_FILE": "", "GEMINI_API_KEY": "",
                   "GEMINI_LIVE_MODEL": "", "GEMINI_AGENT_MODEL": "", "RATE_LIMIT_PER_MINUTE": "100000"})

import pytest
from fastapi.testclient import TestClient

from app.auth import Actor
from app.deps import build_store
from app.main import app
from app.seed import seed
from app.services import Toolbox


@pytest.fixture()
def store():
    s = build_store()
    seed(s, reset=True)
    return s


@pytest.fixture()
def client(store):
    with TestClient(app) as c:
        seed(store, reset=True)
        yield c


def login(client, uid, pw):
    r = client.post("/api/auth/login", json={"uid": uid, "password": pw})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['token']}"}


@pytest.fixture()
def worker_h(client):
    return login(client, "worker1", "worker123")


@pytest.fixture()
def sup_h(client):
    return login(client, "supervisor1", "super123")


@pytest.fixture()
def worker():
    return Actor("worker1", "worker", "Ravi")


@pytest.fixture()
def tb(store, worker):
    return Toolbox(store, worker, "sess-aaaaaaaa")


DESC = "M-102 overheating with unusual grinding noise at drive end"

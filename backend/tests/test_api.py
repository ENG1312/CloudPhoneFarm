"""End-to-end API tests against the real FastAPI app with an isolated SQLite DB."""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from app.main import app

ADMIN_EMAIL = "admin@test.local"
ADMIN_PASSWORD = "test-admin-password-123"


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as c:
        yield c


def _login(client: TestClient, email: str, password: str) -> dict:
    r = client.post("/api/v1/auth/login", json={"email": email, "password": password})
    assert r.status_code == 200, r.text
    return r.json()


@pytest.fixture(scope="module")
def admin_headers(client):
    data = _login(client, ADMIN_EMAIL, ADMIN_PASSWORD)
    assert data["user"]["role"] == "admin"
    return {"Authorization": "Bearer " + data["access_token"]}


def test_health_is_public(client):
    r = client.get("/api/v1/health")
    assert r.status_code == 200
    assert r.json()["status"] == "ok"


def test_protected_route_requires_token(client):
    assert client.get("/api/v1/devices").status_code == 401


def test_login_rejects_bad_password(client):
    r = client.post("/api/v1/auth/login", json={"email": ADMIN_EMAIL, "password": "wrong-password"})
    assert r.status_code == 401


def test_me_returns_current_user(client, admin_headers):
    r = client.get("/api/v1/auth/me", headers=admin_headers)
    assert r.status_code == 200
    assert r.json()["email"] == ADMIN_EMAIL


def test_devices_list_starts_empty(client, admin_headers):
    r = client.get("/api/v1/devices", headers=admin_headers)
    assert r.status_code == 200
    assert r.json() == []


def test_group_lifecycle(client, admin_headers):
    r = client.post("/api/v1/groups", headers=admin_headers,
                    json={"name": "Group 01 · Devices 1–10", "description": "test group", "device_ids": []})
    assert r.status_code == 201, r.text
    gid = r.json()["id"]
    assert r.json()["device_count"] == 0
    r = client.patch(f"/api/v1/groups/{gid}", headers=admin_headers, json={"description": "updated"})
    assert r.status_code == 200 and r.json()["description"] == "updated"
    assert client.delete(f"/api/v1/groups/{gid}", headers=admin_headers).status_code == 200


def test_workflow_validation_and_creation(client, admin_headers):
    bad = client.post("/api/v1/workflows", headers=admin_headers,
                      json={"name": "bad", "steps": [{"action": "tap", "params": {"x": 1}}]})
    assert bad.status_code == 422

    good = client.post("/api/v1/workflows", headers=admin_headers, json={
        "name": "Smoke", "description": "wait then screenshot",
        "steps": [{"action": "wait", "params": {"seconds": 1}}, {"action": "screenshot", "params": {}}],
        "schedule_cron": "0 3 * * *",
    })
    assert good.status_code == 201, good.text
    wf = good.json()
    assert wf["enabled"] is True and len(wf["steps"]) == 2

    # Running without a target is a validation error, not a silent no-op.
    r = client.post(f"/api/v1/workflows/{wf['id']}/run", headers=admin_headers, json={})
    assert r.status_code == 400

    runs = client.get("/api/v1/runs", headers=admin_headers)
    assert runs.status_code == 200 and runs.json() == []


def test_viewer_role_is_read_only(client, admin_headers):
    email = "viewer@test.local"
    r = client.post("/api/v1/users", headers=admin_headers,
                    json={"email": email, "password": "viewer-password-123", "role": "viewer"})
    assert r.status_code == 201, r.text
    headers = {"Authorization": "Bearer " + _login(client, email, "viewer-password-123")["access_token"]}
    assert client.get("/api/v1/devices", headers=headers).status_code == 200
    denied = client.post("/api/v1/groups", headers=headers, json={"name": "nope", "device_ids": []})
    assert denied.status_code == 403
    assert client.get("/api/v1/audit", headers=headers).status_code == 403


def test_audit_log_records_admin_actions(client, admin_headers):
    r = client.get("/api/v1/audit?limit=50", headers=admin_headers)
    assert r.status_code == 200
    actions = set(e["action"] for e in r.json())
    assert "group.create" in actions or "workflow.create" in actions

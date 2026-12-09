import shlex
import sys

import pytest
from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)


def _drain_tasks() -> None:
    while client.get("/tasks/next").json()["task"] is not None:
        pass


def test_health_reports_service_and_revision():
    response = client.get("/health")
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "ok"
    assert body["service"] == "matin_forge_cloud"
    assert "revision" in body
    assert body["telegram"] == "no_token"


def test_root_serves_health():
    assert client.get("/").json()["service"] == "matin_forge_cloud"


def test_task_queue_roundtrip():
    _drain_tasks()
    created = client.post("/tasks", json={"description": "forge-test-task"})
    assert created.status_code == 202
    assert created.json()["queued"] is True
    fetched = client.get("/tasks/next").json()
    assert fetched["task"] == "forge-test-task"
    assert client.get("/tasks/next").json()["task"] is None


def test_task_requires_description():
    assert client.post("/tasks", json={"description": ""}).status_code == 422


def test_plan_without_key_returns_503(monkeypatch):
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    response = client.post("/plan", json={"prompt": "hello"})
    assert response.status_code == 503
    assert "GROQ_API_KEY" in response.json()["detail"]


def test_command_is_disabled_without_api_key(monkeypatch):
    monkeypatch.delenv("FORGE_API_KEY", raising=False)
    response = client.post("/command", json={"command": "echo hi"})
    assert response.status_code == 403


def test_command_rejects_wrong_api_key(monkeypatch):
    monkeypatch.setenv("FORGE_API_KEY", "secret")
    response = client.post(
        "/command", json={"command": "echo hi"}, headers={"X-API-Key": "wrong"}
    )
    assert response.status_code == 401


def test_command_runs_with_api_key(monkeypatch):
    monkeypatch.setenv("FORGE_API_KEY", "secret")
    command = shlex.join([sys.executable, "-c", "print('hi')"])
    response = client.post(
        "/command", json={"command": command}, headers={"X-API-Key": "secret"}
    )
    assert response.status_code == 200
    assert response.json()["output"] == "hi"


def test_empty_prompt_rejected():
    assert client.post("/plan", json={"prompt": ""}).status_code == 422


@pytest.fixture(autouse=True)
def clean_queue():
    _drain_tasks()
    yield


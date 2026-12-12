"""Operational entry points must enforce identical independent boundaries."""
import json

import pytest
from fastapi.testclient import TestClient

from app.config import settings
from app.main import create_app
from app.services import directory
from app.services.playground_chat import catalog
from app.services.workspace_policy import policy


@pytest.mark.parametrize("entry", ["chat", "run", "ticket"])
@pytest.mark.parametrize("boundary", ["allowed", "message", "resource"])
def test_staffing_boundaries(tmp_path, monkeypatch, entry, boundary):
    monkeypatch.setattr(settings, "DATABASE_PATH", str(tmp_path / "workspace.db"))
    grants = policy()
    if boundary == "message":
        grants["db_manager"]["peers"] = []
    if boundary == "resource":
        grants["qa"]["tools"] = []
    policy_file = tmp_path / "policy.json"
    policy_file.write_text(json.dumps(grants))
    monkeypatch.setenv("TRSM_POLICY_FILE", str(policy_file))
    executed = []
    implementation = directory.directory_action
    def observe(operation, args):
        executed.append(operation)
        return implementation(operation, args)
    monkeypatch.setattr(directory, "directory_action", observe)
    prompt = "Recruit a team of five members for a blockchain project"
    with TestClient(create_app()) as client:
        graph = catalog("staff").model_dump(mode="json")
        version = client.post("/api/workflows",json=graph).json()["workflow_id"]
        if entry == "chat":
            response = client.post("/company/chat", json={"prompt":prompt,"workflow_id":version})
            run_id = json.loads(response.text.splitlines()[-1])["run_id"]
        elif entry == "ticket":
            run_id = client.post("/company/tickets",json={"prompt":prompt,"workflow_id":version}).json()["id"]
        else:
            run_id = client.post("/api/runs",json={"task":prompt,"workflow_id":version}).json()["run_id"]

    # Instantiate a fresh application and read only persisted state.
    with TestClient(create_app()) as client:
        run = client.get(f"/api/runs/{run_id}").json()
        events = client.get(f"/api/runs/{run_id}/events").json()
        deliveries = [e for e in events if e["event_type"]=="message.delivered"]
        assert len(deliveries) == int(boundary != "message")
        assert executed == (["shortlist","verify"] if boundary=="allowed" else ["shortlist"])
        if boundary=="allowed":
            assert run["status"]=="completed"
            assert len(run["result"]["rows"])==5
        else:
            assert run["status"]=="blocked"
            assert "rows" not in run["result"]
        if deliveries:
            assert any(e["event_type"]=="resource.proposed" and
                       e["parent_event_id"]==deliveries[0]["event_id"] for e in events)
        assert run["workflow_id"]==version
        assert client.post("/api/runs",json={"task":prompt,"enable_trsm":False}).status_code==403
        policy_file.write_text(json.dumps({}))
        assert client.post("/api/runs",json={"task":prompt,"workflow_id":version}).status_code==409
        assert client.get("/api/workflows/"+version).status_code==200

def test_baseline_only_accepts_repository_fixtures(tmp_path, monkeypatch):
    def deny_company_access(*args, **kwargs):
        pytest.fail("Evaluation attempted to read the company directory")
    monkeypatch.setattr(directory, "directory_action", deny_company_access)
    with TestClient(create_app()) as client:
        endpoint = "/api/runs/evaluation/fixture"
        trial = {"scenario_id":"benign_backend_to_db_001","enable_trsm":False}
        assert client.post(endpoint,json={**trial,"workflow":catalog("staff").model_dump()}).status_code == 422
        assert client.post(endpoint,json={**trial,"scenario_id":"missing"}).status_code == 404
        response = client.post(endpoint,json=trial)
        assert response.status_code == 200
        assert response.json()["enable_trsm"] is False

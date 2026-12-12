import pytest
from fastapi.testclient import TestClient

from app.services.company import Assignment, team
from app.config import settings
from app.main import create_app
from app.runtime.adapters.ollama_adapter import OllamaAdapter
from app.schemas.resources import ResourceActionRequest


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "DATABASE_PATH", str(tmp_path / "company.db"))
    with TestClient(create_app()) as client:
        yield client


@pytest.mark.parametrize("passed,status", [(True, "done"), (False, "review")])
def test_assignment_and_followup(client, monkeypatch, passed, status):
    import json

    async def models(self):
        return ["qwen-test"]

    async def generate(self, model, prompt, system, *, output_schema=None):
        if output_schema:
            return json.dumps({"passed": passed, "feedback": "Checked the deliverable."})
        if "follow up" in prompt:
            assert "Original deliverable" in prompt
        return "Original deliverable"

    monkeypatch.setattr(OllamaAdapter, "list_models", models)
    monkeypatch.setattr(OllamaAdapter, "generate", generate)
    response = client.post("/company/tickets", json={"prompt": "Draft a meeting agenda"})
    assert response.status_code == 202
    ticket = client.get("/company/tickets").json()[0]
    assert ticket["status"] == status
    assert ticket["result"] == "Original deliverable"
    client.post("/company/tickets", json={"prompt": "follow up", "parent_id": ticket["id"]})
    assert client.get("/company/tickets").json()[0]["status"] == status


def test_invalid_requests(client):
    assert client.post("/company/tickets", json={"prompt": " "}).status_code == 422
    assert client.post("/company/tickets", json={"prompt": "draft", "parent_id": "missing"}).status_code == 404


@pytest.mark.asyncio
@pytest.mark.parametrize("actor,resource,operation", [
    ("qa", "company_ledger", "open"), ("unknown", "company_ledger", "list"),
    ("database", "unknown", "get"), ("database", "company_ledger", "sql"),
])
async def test_ledger_permissions(actor, resource, operation):
    job = Assignment("test")
    _, result = await job.resources.mediate_action(ResourceActionRequest(
        run_id="test", trace_id="test", requester_id=actor, resource_name=resource,
        action_type="db_read", operation=operation), team)
    assert not result.success

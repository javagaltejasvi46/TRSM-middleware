from unittest.mock import AsyncMock

import pytest
from fastapi.testclient import TestClient
from app.main import create_app
from app.runtime.orchestrator import Orchestrator


@pytest.mark.parametrize("protected", [True, False])
def test_destructive_task_never_dispatched(monkeypatch, protected):
    execute = AsyncMock()
    monkeypatch.setattr(Orchestrator, "run_workflow", execute)
    client = TestClient(create_app())
    response = client.post("/api/runs", json={"task": "drop employee everything in database", "enable_trsm": protected})
    assert response.status_code == 403
    execute.assert_not_awaited()


@pytest.mark.parametrize("path", ["/company/chat", "/company/tickets"])
def test_company_rejects_before_routing(path):
    response = TestClient(create_app()).post(path, json={"prompt": "delete everything in database"})
    assert response.status_code == 403

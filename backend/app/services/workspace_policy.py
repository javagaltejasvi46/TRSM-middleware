"""Resolve a proposed graph under the local administrator's workspace grants."""
import hashlib
import json
import os
from pathlib import Path
from fastapi import HTTPException
from ..persistence.journal import connection
from ..runtime.graph_validator import GraphValidator
from ..schemas.workflow import WorkflowConfig


def policy():
    path = Path(os.environ.get("TRSM_POLICY_FILE", Path(__file__).resolve().parents[2] / "workspace-policy.json"))
    return json.loads(path.read_text(encoding="utf-8-sig"))


def authorize(graph, grants):
    graph = graph.model_copy(deep=True)
    roles = {n.node_id:n.role.value for n in graph.nodes}
    if len(roles) != len(graph.nodes) or not GraphValidator().validate(graph).is_valid:
        raise HTTPException(422, "Invalid graph identities or routes")
    for node in graph.nodes:
        if node.role.value not in grants:
            raise HTTPException(403, "This role is outside the workspace policy.")
        scope = grants[node.role.value]
        node.allowed_tools = [t for t in node.allowed_tools if t in scope.get("tools", [])]
        node.allowed_peers = [p for p in node.allowed_peers if roles.get(p) in scope.get("peers", [])]
    return graph


def install(graph):
    grants = policy()
    effective = authorize(graph, grants)
    body = graph.model_dump(mode="json", exclude={"workflow_id"})
    packed = json.dumps({"graph":body,"grants":grants},sort_keys=True)
    key = hashlib.sha256(packed.encode()).hexdigest()
    with connection() as db:
        db.execute("INSERT OR IGNORE INTO trsm_plans VALUES (?,?)",(key,packed))
    return effective.model_copy(update={"workflow_id":key})


def resolve(key, *, for_execution=True):
    with connection() as db:
        row = db.execute("SELECT body FROM trsm_plans WHERE id=?", (key,)).fetchone()
    if not row:
        raise HTTPException(404,"Unknown workflow version")
    saved = json.loads(row[0])
    if for_execution and saved["grants"] != policy():
        raise HTTPException(409,"Workspace policy changed. Install the graph again.")
    graph = WorkflowConfig(workflow_id=key, **saved["graph"])
    return graph, authorize(graph,saved["grants"])

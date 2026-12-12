"""Workflow configuration and validation API routes."""

from ...services.workspace_policy import install, resolve
from ...persistence.journal import connection
from typing import List
from fastapi import APIRouter, HTTPException, status

from ...schemas.workflow import WorkflowConfig, WorkflowValidationResult
from ...runtime.graph_validator import GraphValidator

router = APIRouter(prefix="/api/workflows", tags=["Workflows"])



@router.post("/validate", response_model=WorkflowValidationResult)
async def validate_workflow(workflow: WorkflowConfig):
    """Validate graph structure, node connections, and permission consistency."""
    validator = GraphValidator()
    return validator.validate(workflow)


@router.post("", response_model=WorkflowConfig, status_code=status.HTTP_201_CREATED)
async def create_workflow(workflow: WorkflowConfig):
    """Save a validated workflow configuration."""
    validator = GraphValidator()
    validation = validator.validate(workflow)
    if not validation.is_valid:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail={"message": "Invalid workflow configuration", "errors": validation.errors}
        )
    return install(workflow)


@router.get("", response_model=List[WorkflowConfig])
async def list_workflows():
    import json
    with connection() as db:
        return [WorkflowConfig(workflow_id=k, **json.loads(v)["graph"]) for k,v in db.execute("SELECT id,body FROM trsm_plans")]


@router.get("/{workflow_id}", response_model=WorkflowConfig)
async def get_workflow(workflow_id: str):
    return resolve(workflow_id, for_execution=False)[1]

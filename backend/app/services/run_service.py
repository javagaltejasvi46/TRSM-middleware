"""HTTP run adapter for the protected dispatcher."""
from fastapi import HTTPException
from ..schemas.company import ChatRequest
from .protected_runtime import execute, load
from .playground_chat import catalog


class RunService:
    async def start_run(self, request):
        if not request.enable_trsm:
            raise HTTPException(403, "Operational runs require TRSM. Use Evaluation for fixture trials.")
        graph = request.workflow
        if graph is None and not request.workflow_id:
            graph = catalog("customer")
        async for event in execute(ChatRequest(prompt=request.task,workflow=graph,workflow_id=request.workflow_id)):
            run_id = event["run_id"]
        return load(run_id)

    async def get_run(self, run_id):
        return load(run_id)

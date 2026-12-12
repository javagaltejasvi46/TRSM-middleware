"""Company workspace HTTP endpoints."""
import json
from fastapi.responses import StreamingResponse
from ...services.protected_runtime import execute
from ...services.workspace_policy import resolve
from ...schemas.company import ChatRequest
from ...trsm.task_admission import check_task_admission
from uuid import uuid4
from fastapi import APIRouter, BackgroundTasks, HTTPException

from ...schemas.company import CompanyRequest, Ticket
from ...services.company import Assignment

router = APIRouter(prefix="/company", tags=["company"])


@router.get("/tickets", response_model=list[Ticket])
async def tickets():
    return await Assignment(str(uuid4())).ledger("list")


@router.post("/tickets", status_code=202, response_model=Ticket)
async def submit(request: CompanyRequest, background: BackgroundTasks):
    check_task_admission(request.prompt)
    if request.workflow_id:
        resolve(request.workflow_id)
    job = Assignment(str(uuid4()))
    if request.parent_id and not await job.ledger("get", id=request.parent_id):
        raise HTTPException(404, "Previous ticket does not exist.")
    await job.ledger("open", id=job.id, **request.model_dump())
    background.add_task(job.run, request)
    return Ticket(id=job.id, status="queued", **request.model_dump())

@router.post("/chat")
async def chat(request: ChatRequest):
    check_task_admission(request.prompt)
    async def stream():
        try:
            async for event in execute(request):
                yield json.dumps(event) + "\n"
        except Exception as exc:
            yield json.dumps({"type":"error","text":str(exc) or type(exc).__name__}) + "\n"
    return StreamingResponse(stream(), media_type="application/x-ndjson")


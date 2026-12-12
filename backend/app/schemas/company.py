from typing import Literal
from pydantic import BaseModel, Field, StringConstraints
from typing_extensions import Annotated

Prompt = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=8000)]


class CompanyRequest(BaseModel):
    workflow_id: str | None = None
    prompt: Prompt
    parent_id: str | None = None


class Ticket(CompanyRequest):
    id: str
    status: Literal["queued", "working", "qa", "done", "review", "failed"]
    result: str = ""
    review: str = ""


class Assessment(BaseModel):
    passed: bool = Field(strict=True)
    feedback: str = Field(min_length=1)

from .workflow import WorkflowConfig


class ChatRequest(BaseModel):
    workflow_id: str | None = None
    prompt: Prompt
    workflow: WorkflowConfig | None = None
    context: str = Field(default="", max_length=8000)
    enable_trsm: bool = True

"""Local operations team, with separate message and database authorization."""
import json
from uuid import uuid4

from fastapi import HTTPException

from ..runtime.resource_gateway import ControlledResourceGateway
from ..schemas.agent import AgentNodeConfig
from ..schemas.provenance import ProvenanceRecord, TrustLabel
from ..schemas.resources import ResourceActionRequest
from ..schemas.workflow import WorkflowConfig, WorkflowEdge
from .company_ledger import CompanyLedger

team = WorkflowConfig(entry_node_id="database", nodes=[
    AgentNodeConfig(node_id="database", name="Database manager", role="db_manager",
                    allowed_tools=["company_ledger"], allowed_peers=["operations"]),
    AgentNodeConfig(node_id="operations", name="Operations", allowed_peers=["qa"]),
    AgentNodeConfig(node_id="qa", name="Quality assurance", role="qa", allowed_peers=["database"]),
], edges=[WorkflowEdge(source_node_id=a, target_node_id=b) for a,b in
          [("database","operations"), ("operations","qa"), ("qa","database")]])


class Assignment:
    def __init__(self, ticket_id):
        self.id = ticket_id
        self.resources = ControlledResourceGateway(tool_registry=CompanyLedger())
        self.origin = ProvenanceRecord(origin_type=TrustLabel.USER_INPUT,
                                      trust_labels=[TrustLabel.USER_INPUT])

    async def ledger(self, operation, **arguments):
        read = operation in {"list", "get"}
        _, result = await self.resources.mediate_action(ResourceActionRequest(
            run_id="ticket-ledger:"+self.id, trace_id=self.id, requester_id="database", resource_name="company_ledger",
            action_type="db_read" if read else "db_write", operation=operation,
            arguments=arguments, provenance=self.origin), team)
        if not result.success:
            raise HTTPException(403, result.error)
        return result.data

    async def update(self, status, result="", review=""):
        await self.ledger("update", id=self.id, status=status, result=result, review=review)

    async def run(self, request):
        from .protected_runtime import execute
        from .playground_chat import catalog
        from ..schemas.company import ChatRequest
        try:
            await self.update("working")
            graph = catalog("draft")
            graph.nodes[0].allowed_peers = ["qa"]
            graph.nodes.append(AgentNodeConfig(node_id="qa", name="Quality assurance", role="qa"))
            graph.edges.append(WorkflowEdge(source_node_id="writer",target_node_id="qa"))
            context = ""
            if request.parent_id:
                context = json.dumps(await self.ledger("get",id=request.parent_id))
            async for event in execute(ChatRequest(prompt=request.prompt,workflow_id=request.workflow_id,
                    workflow=graph,context=context),self.id):
                if event["type"]=="handoff":
                    await self.update("qa")
                elif event["type"] in {"complete","review"}:
                    result = json.dumps(event["rows"]) if "rows" in event else event["text"]
                    await self.update("done" if event["type"]=="complete" else "review",result,event.get("review",""))
                elif event["type"] not in {"start"}:
                    await self.update("failed",review=event["text"])
        except Exception as exc:
            await self.update("failed",review=str(exc))


async def recover_tickets():
    """A single-worker restart ends any jobs whose coroutine was interrupted."""
    for ticket in await Assignment(str(uuid4())).ledger("list"):
        if ticket["status"] in {"queued", "working", "qa"}:
            await Assignment(ticket["id"]).update("failed", review="Server restarted. Follow up to retry.")

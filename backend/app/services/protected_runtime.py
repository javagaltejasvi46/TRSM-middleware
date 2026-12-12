"""The single operational dispatcher for chat, tickets and Execute Run."""
import json
from uuid import uuid4
from ..audit.event_collector import AuditEventCollector
from ..persistence.journal import connection
from ..schemas.events import AuditEventType as E
from ..trsm.task_admission import check_task_admission
from .workspace_policy import install, resolve
from .playground_chat import dispatch


def save(summary):
    with connection() as db:
        db.execute("INSERT OR REPLACE INTO trsm_runs VALUES (?,?)", (summary["run_id"],json.dumps(summary)))


def load(run_id):
    with connection() as db:
        row = db.execute("SELECT body FROM trsm_runs WHERE id=?", (run_id,)).fetchone()
    return json.loads(row[0]) if row else None


async def recover_interrupted_runs():
    """Called before serving traffic in the supported single-worker deployment."""
    with connection() as db:
        pending = [json.loads(row[0]) for row in db.execute(
            "SELECT body FROM trsm_runs WHERE json_extract(body,'$.status')='running'")]
    for summary in pending:
        run = summary["run_id"]
        collector = AuditEventCollector()
        await collector.emit(run,run,"runtime",E.WORKFLOW_FAILED,reason_code="SERVER_RESTARTED")
        summary.update(status="failed",result={"type":"error","text":"Server restarted before completion."})
        save(summary)


async def execute(request, run_id=None):
    check_task_admission(request.prompt)
    version = request.workflow_id
    if not version and request.workflow:
        version = install(request.workflow).workflow_id
    graph, authorized = resolve(version) if version else (None,None)
    run = run_id or str(uuid4())
    collector = AuditEventCollector()
    enable_trsm = getattr(request, "enable_trsm", True)
    summary = dict(run_id=run, workflow_id=version or "", status="running",task=request.prompt,
                   enable_trsm=enable_trsm, total_messages=0,total_tool_calls=0,blocked_actions=0)
    save(summary)
    await collector.emit(run,run,"runtime",E.WORKFLOW_STARTED,target_id=version)
    final = {"type":"error","text":"Execution interrupted."}
    try:
        async for event in dispatch(request.model_copy(update={"workflow":graph}), authorized, run):
            if event["type"] in {"start","handoff"}:
                if event["type"] == "handoff":
                    await collector.emit(run, run, event["node"], E.AGENT_COMPLETED)
                await collector.emit(run, run, event.get("target",event["node"]), E.AGENT_STARTED)
                yield {**event, "run_id":run}
            else:
                final = event
                if event["type"] in {"complete", "review"}:
                    await collector.emit(run, run, event["node"], E.AGENT_COMPLETED)
    except Exception as exc:
        final = {"type":"error","text":str(exc) or type(exc).__name__}
    finally:
        events = collector.get_events_for_run(run)
        blocked = sum(e.event_type in {E.RESOURCE_BLOCKED,E.MESSAGE_BLOCKED,E.MESSAGE_QUARANTINED} for e in events)
        status = {"complete":"completed","proposal":"needs_team","reply":"needs_input","review":"review"}.get(
            final["type"], "blocked" if blocked else "failed")
        summary.update(status=status, total_messages=sum(e.event_type==E.MESSAGE_PROPOSED for e in events),
            total_tool_calls=sum(e.event_type==E.RESOURCE_PROPOSED for e in events), blocked_actions=blocked,
            result=final)
        await collector.emit(run,run,"runtime",E.WORKFLOW_COMPLETED if status=="completed" else E.WORKFLOW_FAILED,
                             target_id=version,reason_code=status.upper())
        save(summary)
    yield {**final, "status":status, "run_id":run}

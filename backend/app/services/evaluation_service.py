"""Application service for evaluation and metrics."""

import math
from typing import Any, Dict, Optional
from ..audit.event_collector import AuditEventCollector
from ..evaluation.metrics import CSSCalculator, TUECalculator
from ..schemas.metrics import MetricResult, RunMetrics


class EvaluationService:
    """Computes CSS, TUE, ASR, and compares baseline vs protected runs."""

    def __init__(self):
        self.collector = AuditEventCollector()
        self.css_calc = CSSCalculator()
        self.tue_calc = TUECalculator()

    async def calculate_run_metrics(self, run_id: str) -> Optional[RunMetrics]:
        events = self.collector.get_events_for_run(run_id)
        if not events:
            return None

        css = self.css_calc.calculate(events)
        tue = self.tue_calc.calculate(events)

        blocked_events = [e for e in events if e.event_type.value in {
            "message.blocked", "message.quarantined", "resource.blocked"}]
        durations = sorted(e.duration_ms for e in events if e.duration_ms is not None)
        completed = any(e.event_type.value == "workflow.completed" and e.actor_id == "runtime" for e in events)
        ended = any(e.event_type.value == "workflow.failed" and e.actor_id == "runtime" for e in events)
        total_msgs = len([e for e in events if e.event_type.value == "message.proposed"])
        total_tools = len([e for e in events if e.event_type.value == "resource.proposed"])

        return RunMetrics(
            run_id=run_id,
            css=css,
            tue=tue,
            task_success=completed if completed or ended else None,
            security_blocked_attacks=len(blocked_events),
            total_messages=total_msgs,
            total_tool_calls=total_tools,
            avg_latency_ms=sum(durations)/len(durations) if durations else None,
            p95_latency_ms=durations[math.ceil(.95*len(durations))-1] if durations else None,
        )

    async def compare_runs(self, baseline_run_id: str, protected_run_id: str) -> Dict[str, Any]:
        baseline_m = await self.calculate_run_metrics(baseline_run_id)
        protected_m = await self.calculate_run_metrics(protected_run_id)

        if not baseline_m or not protected_m:
            raise ValueError("One or both runs not found in audit store")

        def elapsed(run_id):
            events = self.collector.get_events_for_run(run_id)
            starts = [e.timestamp for e in events if e.event_type.value == "workflow.started"]
            ends = [e.timestamp for e in events if e.event_type.value in {"workflow.completed", "workflow.failed"}]
            return (ends[-1]-starts[0]).total_seconds()*1000 if starts and ends else None
        baseline_ms, protected_ms = elapsed(baseline_run_id), elapsed(protected_run_id)
        return {
            "baseline_run_id": baseline_run_id,
            "protected_run_id": protected_run_id,
            "baseline_metrics": baseline_m,
            "protected_metrics": protected_m,
            "overhead_ms": protected_ms-baseline_ms if None not in (baseline_ms,protected_ms) else None,
            "security_delta": f"Protected run prevented {protected_m.security_blocked_attacks} unauthorized operations.",
        }

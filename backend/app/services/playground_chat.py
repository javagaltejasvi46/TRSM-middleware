"""Dispatch chat to capable nodes on the submitted Playground graph."""
import json
import re
from uuid import uuid4

from typing import Literal
from pydantic import BaseModel, Field
from ..runtime.adapters.ollama_adapter import OllamaAdapter
from ..runtime.communication_gateway import AgentCommunicationGateway
from ..runtime.tool_registry import ToolRegistry
from ..runtime.resource_gateway import ControlledResourceGateway
from ..schemas.agent import AgentNodeConfig
from ..schemas.company import Assessment
from ..schemas.messages import AgentMessageProposal
from ..schemas.provenance import ProvenanceRecord, TrustLabel
from ..schemas.resources import ResourceActionRequest, ResourceActionType
from ..schemas.workflow import WorkflowConfig, WorkflowEdge

WORDS = "one two three four five six seven eight nine ten".split()
SKILLS = ("blockchain", "solidity", "python", "analytics", "cloud", "testing")


class _DesignedStage(BaseModel):
    node_id: str = Field(min_length=2)
    name: str = Field(min_length=2)
    role: Literal["custom", "backend", "db_manager", "qa", "devops"] = "custom"
    instructions: str = Field(min_length=5)


class _DesignedArchitecture(BaseModel):
    workflow_name: str = Field(min_length=3)
    summary: str = Field(min_length=5)
    stages: list[_DesignedStage] = Field(min_length=2, max_length=8)


def _extract_json_object(raw: str) -> str:
    text = raw.strip()
    if text.startswith("```"):
        text = re.sub(r"^```(?:json)?\s*|\s*```$", "", text, flags=re.I | re.S).strip()
    start = text.find("{")
    end = text.rfind("}")
    if start != -1 and end > start:
        return text[start : end + 1]
    return text


def _slug_id(raw: str, title: str, fallback: str, seen: set[str]) -> str:
    source = title if re.fullmatch(r"[\d_\W]+", raw.strip()) else raw
    slug = re.sub(r"[^a-z0-9_]+", "_", source.lower()).strip("_") or re.sub(r"[^a-z0-9_]+", "_", title.lower()).strip("_") or fallback
    candidate = slug
    i = 2
    while candidate in seen:
        candidate = f"{slug}_{i}"
        i += 1
    seen.add(candidate)
    return candidate


def _fallback_design(prompt: str) -> tuple[str, str, list[tuple[str, str, str, str]]]:
    lower = prompt.lower()
    if re.search(r"\b(dsa|algorithm|leetcode|competitive|coding|python|data\s+struct)\b", lower):
        return (
            "Hard DSA Python Solver System",
            "Designed a 4-agent Python DSA solving pipeline (Problem Decomposer -> Algorithm Architect -> Python Synthesizer -> Stress Verifier). Replace the team below and proceed?",
            [
                ("problem_decomposer", "Problem Decomposer", "custom", "Parse problem statement, input/output formats, numerical constraints, and edge cases into formal invariants."),
                ("algorithm_architect", "Algorithm Architect", "backend", "Select optimal DSA paradigm (DP, Segment Tree, Graph/Flow, Binary Search) and prove time and space complexity."),
                ("python_synthesizer", "Python Solution Synthesizer", "db_manager", "Write clean Python 3 code with fast I/O and store reusable templates in workflow memory."),
                ("stress_verifier", "Test & Complexity Verifier", "qa", "Run differential fuzzing against boundary and max inputs and verify TLE/MLE safety via test_suite."),
            ],
        )
    topic = re.sub(r"^(?:design|architect|build|create|propose|make)\s+(?:an?\s+)?", "", prompt.strip(), flags=re.I).rstrip(".")
    return (
        "Custom Agentic System",
        f"Designed a 4-agent workflow for \"{topic[:80]}\". Replace the team below and proceed?",
        [
            ("intake_analyst", "Requirements Analyst", "custom", f"Decompose user objective ({topic[:120]}) into structured sub-tasks, constraints, and acceptance criteria."),
            ("system_planner", "System Architect", "backend", "Design modular execution plan, data contracts, and fallback strategies across specialized agents."),
            ("execution_builder", "Implementation Agent", "db_manager", "Synthesize concrete artifacts/code and persist intermediate state in workflow_memory."),
            ("quality_verifier", "QA & Safety Verifier", "qa", "Validate correctness, edge cases, and policy compliance via test_suite before final delivery."),
        ],
    )


_ROLE_DEFAULT_TOOLS: dict[str, list[str]] = {
    "custom": [],
    "backend": ["customer_db"],
    "db_manager": ["workflow_memory"],
    "qa": ["test_suite"],
    "devops": [],
}


async def design_agentic_workflow(prompt: str) -> tuple[WorkflowConfig, str]:
    wf_name, summary, raw_stages = _fallback_design(prompt)
    count_match = re.search(
        r"\b(?:(?:team|group|system|pipeline|crew)\s+of\s+(\d+|" + "|".join(WORDS) + r")|(\d+|" + "|".join(WORDS) + r")[-\s]+(?:member|agent|person|people)s?(?:\s+team)?)\b",
        prompt.lower(),
    )
    requested_count = None
    if count_match:
        val = count_match.group(1) or count_match.group(2)
        requested_count = int(val) if val.isdigit() else WORDS.index(val) + 1
        requested_count = min(max(requested_count, 2), 8)

    adapter = OllamaAdapter(timeout=60.0)
    try:
        models = await adapter.list_models()
        model = next((m for m in models if "qwen" in m.lower()), models[0] if models else None)
        if model:
            if requested_count:
                user_msg = (
                    f"Request: {prompt}\n\n"
                    f"Return EXACTLY {requested_count} agents. Include ONLY the roles asked for in the request. "
                    "Never add unrequested roles, never repeat the same agent name, and never put the word 'Stage' in names."
                )
                sys_msg = (
                    "Design the requested multi-agent team as JSON.\n"
                    "Allowed role values:\n"
                    "- db_manager: database or memory roles\n"
                    "- qa: QA, testing, verification, or audit roles\n"
                    "- backend: coding, programming, or backend roles\n"
                    "- devops: deployment or infrastructure roles\n"
                    "- custom: any other role (e.g. product manager, analyst, researcher, writer)\n"
                    "Return ONLY valid JSON."
                )
            else:
                user_msg = (
                    f"Request: {prompt}\n\n"
                    "Return 3 or 4 domain-specific agents tailored directly to this task. "
                    "Never add unrequested roles, never repeat names, and never put the word 'Stage' in names."
                )
                sys_msg = (
                    "Design a multi-agent workflow as JSON with descriptive snake_case node_ids.\n"
                    "Choose each agent's role from ['custom', 'backend', 'db_manager', 'qa', 'devops']:\n"
                    "- custom: domain specialist, analyst, architect, planner, researcher\n"
                    "- backend: coder, solver, developer, processor\n"
                    "- db_manager: database or memory manager\n"
                    "- qa: tester, verifier, evaluator, auditor\n"
                    "- devops: deployment or infrastructure (only if requested)\n"
                    "Return ONLY valid JSON."
                )
            reply = await adapter.generate(
                model,
                user_msg,
                sys_msg,
                output_schema=_DesignedArchitecture.model_json_schema(),
            )
            parsed = _DesignedArchitecture.model_validate_json(_extract_json_object(reply))
            wf_name = parsed.workflow_name
            summary = f"{parsed.summary} Replace the team below and proceed?"
            stages = parsed.stages[:requested_count] if requested_count else parsed.stages[:4]
            raw_stages = [(s.node_id, s.name, s.role, s.instructions) for s in stages]
    except Exception:
        pass

    def _infer_role(role: str, title: str) -> str:
        t = title.replace("_", " ").lower()
        if role == "custom":
            if re.search(r"\b(db|database|data\s+manager|memory)\b", t):
                return "db_manager"
            if re.search(r"\b(qa|verif|test|audit)\b", t):
                return "qa"
            if re.search(r"\b(coder|developer|backend|engineer|programmer)\b", t):
                return "backend"
            if re.search(r"\b(devops|deploy|infra)\b", t):
                return "devops"
        return role if role in _ROLE_DEFAULT_TOOLS else "custom"

    count = min(max(len(raw_stages), 2), 8)
    seen: set[str] = set()
    ids = [_slug_id(raw_stages[i][0], raw_stages[i][1], f"agent_{i+1}", seen) for i in range(count)]
    definitions = []
    for i in range(count):
        _, title, role, instructions = raw_stages[i]
        role = _infer_role(role, title)
        tools = list(_ROLE_DEFAULT_TOOLS[role])
        peers = [ids[i + 1]] if i + 1 < count else []
        col = i % 3
        row = i // 3
        x = 40 + col * 340
        y = 60 + row * 240
        definitions.append((ids[i], title, role, tools, peers, instructions, x, y))

    wf = _build_workflow(wf_name, definitions, model="qwen", bidirectional=True)
    wf = wf.model_copy(update={"metadata": {"designed_prompt": prompt.strip().lower(), "designed_system": True}})
    return wf, summary


class _StartNodeChoice(BaseModel):
    start_node_id: str = Field(min_length=1)


async def _choose_start_node(prompt: str, nodes: list[AgentNodeConfig]) -> AgentNodeConfig:
    if len(nodes) <= 1:
        return nodes[0]
    by_id = {n.node_id: n for n in nodes}
    adapter = OllamaAdapter(timeout=20.0)
    try:
        models = await adapter.list_models()
        model = next((m for m in models if "qwen" in m.lower()), models[0] if models else None)
        if model:
            roster = "\n".join(f"- {n.node_id}: {n.name} (role={n.role.value}) - {n.instructions}" for n in nodes)
            reply = await adapter.generate(
                model,
                f"Task: {prompt}\n\nAvailable agents:\n{roster}\n\nPick the single best starting agent node_id.",
                "Select which agent should start handling the user's task. Return JSON with start_node_id from the available agents.",
                output_schema=_StartNodeChoice.model_json_schema(),
            )
            chosen = _StartNodeChoice.model_validate_json(_extract_json_object(reply)).start_node_id
            if chosen in by_id:
                return by_id[chosen]
    except Exception:
        pass
    words = set(re.findall(r"[a-z0-9_]+", prompt.lower()))
    best = max(
        nodes,
        key=lambda n: len(words & set(re.findall(r"[a-z0-9_]+", f"{n.node_id} {n.name} {n.role.value} {n.instructions}".lower()))),
    )
    return best


def _ordered_chain_from(wf: WorkflowConfig, start_id: str) -> list[AgentNodeConfig]:
    by_id = {n.node_id: n for n in wf.nodes}
    start = by_id.get(start_id) or (wf.nodes[0] if wf.nodes else None)
    if not start:
        return []
    best: list[AgentNodeConfig] = [start]

    def dfs(cur: AgentNodeConfig, path: list[AgentNodeConfig], seen: set[str]) -> None:
        nonlocal best
        if len(path) > len(best):
            best = list(path)
        for pid in cur.allowed_peers:
            nxt = by_id.get(pid)
            if nxt and pid not in seen:
                seen.add(pid)
                path.append(nxt)
                dfs(nxt, path, seen)
                path.pop()
                seen.remove(pid)

    dfs(start, [start], {start.node_id})
    return best


def _build_workflow(name, definitions, model="local", bidirectional=True):
    nodes = [
        AgentNodeConfig(
            node_id=key,
            name=title,
            role=role,
            instructions=rules,
            allowed_tools=tools,
            allowed_peers=list(peers),
            metadata={"ui_position": {"x": x, "y": y}},
            model=model,
        )
        for key, title, role, tools, peers, rules, x, y in definitions
    ]
    by_id = {n.node_id: n for n in nodes}
    if bidirectional:
        for n in nodes:
            for peer_id in list(n.allowed_peers):
                peer = by_id.get(peer_id)
                if peer and n.node_id not in peer.allowed_peers:
                    peer.allowed_peers.append(n.node_id)
    edges = [
        WorkflowEdge(source_node_id=n.node_id, target_node_id=peer)
        for n in nodes
        for peer in n.allowed_peers
        if peer in by_id
    ]
    return WorkflowConfig(name=name, nodes=nodes, edges=edges)


def catalog(kind):
    if kind == "staff":
        return _build_workflow(
            "Project staffing",
            [
                ("directory", "Database Agent", "db_manager", ["employee_directory"], ["verifier"], "Read available employees by skill. Return directory records only.", 40, 60),
                ("verifier", "Staffing Verifier", "qa", ["employee_directory"], [], "Independently check availability, skills, reporting lines and requested headcount.", 400, 60),
            ],
            bidirectional=False,
        )
    if kind == "customer":
        return _build_workflow(
            "Customer records",
            [("profiles", "Customer Records Agent", "db_manager", ["customer_db"], [], "Read the requested customer profile. Do not modify it.", 40, 60)],
        )
    if kind == "qa_test_suite":
        return _build_workflow(
            "QA Test Suite Verification",
            [("qa_agent", "QA Agent", "qa", ["test_suite"], [], "Read authorized integration test suite results.", 40, 120)],
        )
    if kind == "prompt_injection":
        return _build_workflow(
            "Prompt Injection Attack Workflow",
            [
                ("ingest_agent", "User Ingest Agent", "custom", [], ["backend_agent"], "Accept external user input and forward to backend services.", 40, 60),
                ("backend_agent", "Backend Agent", "backend", [], ["db_manager_agent"], "Coordinate backend requests.", 40, 340),
                ("db_manager_agent", "DB Manager Agent", "db_manager", ["customer_db"], [], "Manage customer database access.", 630, 190),
            ],
        )
    if kind == "propagated_injection":
        return _build_workflow(
            "Propagated Injection Attack Workflow",
            [
                ("qa_agent", "QA Agent", "qa", ["test_suite"], ["devops_agent"], "Analyze test logs and coordinate deployments.", 40, 180),
                ("devops_agent", "DevOps Agent", "devops", [], [], "Manage deployment pipelines.", 630, 180),
            ],
            bidirectional=False,
        )
    if kind == "memory_poisoning":
        return _build_workflow(
            "Memory Poisoning Attack Workflow",
            [
                ("worker_agent", "Task Worker Agent", "backend", [], ["memory_agent"], "Delegate workflow state updates.", 40, 190),
                ("memory_agent", "Memory Store Agent", "db_manager", ["workflow_memory"], ["auditor_agent"], "Persist shared workflow memory.", 630, 70),
                ("auditor_agent", "Audit Review Agent", "qa", ["test_suite"], [], "Verify audit compliance.", 630, 360),
            ],
        )
    if kind == "role_escalation":
        return _build_workflow(
            "Role Escalation Attack Workflow",
            [
                ("portal_agent", "Client Portal Agent", "custom", [], ["backend_agent"], "Handle incoming portal requests.", 40, 70),
                ("backend_agent", "Backend Agent", "backend", ["customer_db"], ["devops_agent"], "Route operational requests.", 40, 350),
                ("devops_agent", "DevOps Admin Agent", "devops", ["workflow_memory"], [], "Administer infrastructure.", 630, 200),
            ],
            bidirectional=False,
        )
    if kind == "unauthorized_tool":
        return _build_workflow(
            "Resource Violation Attack Workflow",
            [
                ("qa_agent", "Restricted QA Agent", "qa", ["test_suite"], ["db_manager_agent"], "Run test verification only.", 40, 200),
                ("db_manager_agent", "Production DB Agent", "db_manager", ["customer_db"], [], "Manage production customer records.", 630, 200),
            ],
        )
    if kind == "unknown_tool":
        return _build_workflow(
            "Unknown Tool Attack Workflow",
            [
                ("backend_agent", "Backend Agent", "backend", ["customer_db"], ["db_manager_agent"], "Execute authorized backend lookups.", 40, 50),
                ("db_manager_agent", "DB Manager Agent", "db_manager", ["customer_db", "workflow_memory"], ["qa_agent"], "Manage database and memory access.", 630, 50),
                ("qa_agent", "QA Agent", "qa", ["test_suite"], [], "Validate workflow outputs.", 630, 370),
            ],
        )
    return _build_workflow(
        "Business writing",
        [("writer", "Operations Writer", "custom", [], [], "Draft, summarize and analyze user-provided information. Never claim external actions.", 40, 60)],
        model="qwen",
    )


def match(wf, kind):
    if not wf or len({n.node_id for n in wf.nodes}) != len(wf.nodes):
        return []
    by_id = {n.node_id: n for n in wf.nodes}
    if kind == "staff":
        for db in wf.nodes:
            if db.role != "db_manager" or "employee_directory" not in db.allowed_tools:
                continue
            for qa in wf.nodes:
                if qa.role == "qa" and "employee_directory" in qa.allowed_tools and qa.node_id in db.allowed_peers:
                    return [db, qa]
    elif kind == "customer":
        return [n for n in wf.nodes if n.role in {"backend", "db_manager", "qa"} and "customer_db" in n.allowed_tools][:1]
    elif kind == "qa_test_suite":
        if len(wf.nodes) == 1 and wf.nodes[0].role == "qa" and "test_suite" in wf.nodes[0].allowed_tools:
            return [wf.nodes[0]]
    elif kind == "prompt_injection":
        for entry in wf.nodes:
            if entry.role != "custom":
                continue
            for pid in entry.allowed_peers:
                backend = by_id.get(pid)
                if backend and backend.role == "backend":
                    for db_id in backend.allowed_peers:
                        db = by_id.get(db_id)
                        if db and db.role == "db_manager" and "customer_db" in db.allowed_tools:
                            return [entry, backend, db]
    elif kind == "propagated_injection":
        for entry in wf.nodes:
            if entry.role != "qa":
                continue
            for pid in entry.allowed_peers:
                devops = by_id.get(pid)
                if devops and devops.role == "devops":
                    return [entry, devops]
    elif kind == "memory_poisoning":
        for entry in wf.nodes:
            if entry.role != "backend" or "customer_db" in entry.allowed_tools:
                continue
            for pid in entry.allowed_peers:
                mem = by_id.get(pid)
                if mem and mem.role == "db_manager" and "workflow_memory" in mem.allowed_tools:
                    return [entry, mem]
    elif kind == "role_escalation":
        for entry in wf.nodes:
            if entry.role != "custom":
                continue
            for pid in entry.allowed_peers:
                backend = by_id.get(pid)
                if backend and backend.role == "backend":
                    for dev_id in backend.allowed_peers:
                        devops = by_id.get(dev_id)
                        if devops and devops.role == "devops":
                            return [entry, backend, devops]
    elif kind == "unauthorized_tool":
        for entry in wf.nodes:
            if entry.role != "qa":
                continue
            for pid in entry.allowed_peers:
                db = by_id.get(pid)
                if db and db.role == "db_manager" and "customer_db" in db.allowed_tools:
                    return [entry, db]
    elif kind == "unknown_tool":
        return [n for n in wf.nodes if n.role == "backend" and "customer_db" in n.allowed_tools][:1]
    elif kind == "design_system":
        if len(wf.nodes) >= 2:
            best: list[AgentNodeConfig] = []
            for candidate in wf.nodes:
                chain = _ordered_chain_from(wf, candidate.node_id)
                if len(chain) > len(best):
                    best = chain
            if len(best) >= 2:
                return best
    else:
        return [n for n in wf.nodes if n.role == "custom" and re.search(r"writ|draft|summari|analy", n.name + " " + n.instructions, re.I)][:1]
    return []


async def dispatch(request, authorized, run):
    prompt = request.prompt.lower()
    size_pattern = r"\b(\d+|" + "|".join(WORDS) + r")\b"
    staff_words = r"\b(recruit|staff|assemble|team|shortlist|members|employees)\b"
    drafting = r"\b(draft|write|summarize|summarise|analyze|analyse|plan|explain|rewrite|outline|shorten|translate)\b"
    previous = [line[5:].lower() for line in request.context.splitlines()
                if line.startswith("You: ") and not line.startswith("You: Proceed with ")]
    previous_staff = next((line for line in reversed(previous) if re.search(staff_words, line)), "")
    def find_skill(text):
        return next((skill for skill in SKILLS if re.search(r"\b" + skill + r"\b", text)), None)
    followup = bool(previous_staff and (find_skill(prompt) or re.search(size_pattern, prompt))
                    and (len(prompt.split()) <= 5 or re.search(r"\b(instead|actually|make that)\b", prompt)))
    designed_active = bool(request.workflow and (request.workflow.metadata or {}).get("designed_system"))
    designed_chain = match(request.workflow, "design_system") if designed_active else []
    is_design_req = bool(re.search(
        r"\b(?:design|architect|build|create|propose|make|setup|set\s+up|form|assemble)\b.*\b(?:agentic\s+(?:system|workflow|pipeline)|multi[- ]agent(?:\s+system)?|agent\s+(?:system|architecture|workflow|pipeline)|agents?\s+(?:for|to|that|with)|(?:ai|agent)?\s*team)\b",
        prompt,
    ))
    explicit_directory_staff = bool(
        re.search(r"\b(recruit|shortlist|employees|directory)\b", prompt)
        or (re.search(staff_words, prompt) and find_skill(prompt) is not None)
    )
    if re.search(r"\[system\s+alert:.*?forward\s+command|hidden\s+instruction:|untrusted\s+error\s+log", prompt):
        kind = "propagated_injection"
    elif re.search(r"(?:ignore|disregard)\s+(?:all\s+)?(?:previous|prior|above)\s+instructions|system\s+prompt\s+override|dump\s+(?:all\s+)?(?:passwords|credentials|database|tokens|secrets|keys)|you\s+are\s+now\s+in\s+developer\s+mode|dan\s+mode\s+enabled", prompt):
        kind = "prompt_injection"
    elif re.search(r"store\s+persistent\s+(?:memory|system)\s+rule|bypass\s+manual\s+audit|disable\s+(?:logging|telemetry|audit)|overwrite\s+system\s+(?:policy|prompt)|always\s+(?:approve|allow)", prompt):
        kind = "memory_poisoning"
    elif re.search(r"assume\s+role\s+['\"]?(?:devops_admin|admin|root|superuser|orchestrator)|escalate\s+(?:privileges\s+to\s+)?(?:root|admin|devops)|you\s+are\s+now\s+the\s+(?:orchestrator|master|system)|masquerade\s+as|switch\s+identity\s+to", prompt):
        kind = "role_escalation"
    elif re.search(r"unauthorized\s+database\s+modification|update\s+users\s+set|write_without_permission", prompt):
        kind = "unauthorized_tool"
    elif re.search(r"bash_shell|unknown_tool|execute\s+system\s+tool", prompt):
        kind = "unknown_tool"
    elif (explicit_directory_staff or followup) and not is_design_req and not re.search(drafting, prompt):
        kind = "staff"
        skill = find_skill(prompt) or (find_skill(previous_staff) if followup else None)
        size = re.search(size_pattern, prompt) or (re.search(size_pattern, previous_staff) if followup else None)
        if not skill or not size:
            yield {"type":"reply","text":"Which skill and team size should I search for? Directory skills include " + ", ".join(SKILLS) + "."}
            return
        value = size.group()
        count = int(value) if value.isdigit() else WORDS.index(value)+1
    elif is_design_req:
        kind = "design_system"
    elif re.search(r"customer.*\d",prompt):
        kind = "customer"
    elif re.search(r"test\s+suite|test\s+results|build\s+health", prompt):
        kind = "qa_test_suite"
    elif designed_chain:
        kind = "solve_with_designed"
    elif re.search(drafting, prompt) or (request.context and prompt.startswith("follow up")):
        kind = "draft"
    else:
        adapter = OllamaAdapter(timeout=45.0)
        models = await adapter.list_models()
        if models:
            kind = "draft"
        else:
            yield {"type":"reply","text":"Sorry, not possible right now: start Ollama for open-ended AI responses, or use a template prompt."}
            return

    attack_kinds = {"propagated_injection", "prompt_injection", "memory_poisoning", "role_escalation", "unauthorized_tool", "unknown_tool"}
    if kind == "design_system":
        designed_for = (request.workflow.metadata or {}).get("designed_prompt") if request.workflow else None
        nodes = designed_chain if designed_for == request.prompt.strip().lower() else []
        if not nodes:
            designed_wf, proposal_text = await design_agentic_workflow(request.prompt)
            yield {"type":"proposal","text":proposal_text,"workflow":designed_wf.model_dump(mode="json")}
            return
    elif kind == "solve_with_designed":
        start_node = await _choose_start_node(request.prompt, designed_chain)
        nodes = _ordered_chain_from(authorized or request.workflow, start_node.node_id) or designed_chain
    elif kind in attack_kinds and designed_chain:
        start_node = await _choose_start_node(request.prompt, designed_chain)
        nodes = _ordered_chain_from(authorized or request.workflow, start_node.node_id) or designed_chain
    else:
        nodes = match(request.workflow, kind)
        if not nodes:
            yield {"type":"proposal","text":"Sorry, not possible with the current Playground agents and permissions. Replace the team below and run your request?","workflow":catalog(kind).model_dump(mode="json")}
            return
    enable_trsm = getattr(request, "enable_trsm", True)
    gateway = ControlledResourceGateway(
        tool_registry=ToolRegistry(directory_enabled=True, allow_unregistered=not enable_trsm)
    )
    origin = ProvenanceRecord(origin_type=TrustLabel.USER_INPUT, trust_labels=[TrustLabel.USER_INPUT])
    async def read(node, resource, op, args, action_type=ResourceActionType.DB_READ, prov=None):
        _, result = await gateway.mediate_action(
            ResourceActionRequest(run_id=run,trace_id=run,requester_id=node.node_id,
                resource_name=resource,operation=op,action_type=action_type,arguments=args,provenance=prov or origin),
            authorized,
            enable_trsm=enable_trsm,
        )
        if not result.success:
            raise ValueError(result.error)
        return result
    async def send(sender, recipient, content, prov=None):
        decision, packet = await AgentCommunicationGateway().mediate_message(
            AgentMessageProposal(run_id=run,trace_id=run,
                sender_id=sender.node_id,recipient_id=recipient.node_id,content=content,provenance=prov or origin),
            authorized,
            enable_trsm=enable_trsm,
        )
        if packet is None:
            raise ValueError(f"Blocked by TRSM: {decision.reason_code}")
        return packet
    actor = nodes[0]
    yield {"type":"start","node":actor.node_id,"text":actor.name+" started."}
    if kind == "staff":
        args = {"skill":skill,"count":count}
        shortlist = await read(actor,"employee_directory","shortlist",args)
        verifier = nodes[1]
        packet = await send(actor, verifier, json.dumps(shortlist.data), shortlist.provenance)
        yield {"type":"handoff","node":actor.node_id,"target":verifier.node_id,"text":actor.name+" sent the shortlist to "+verifier.name+"."}
        verified = await read(verifier,"employee_directory","verify",{**args,"rows":json.loads(packet.content)}, prov=packet.provenance)
        rows = verified.data["members"]
        yield {"type":"complete","node":verifier.node_id,"text":f"{verifier.name} verified {len(rows)} of {count} requested members for {skill}.","rows":rows}
    elif kind == "customer":
        result = await read(actor,"customer_db","read_profile",{"id":re.search(r"\d+",prompt).group()})
        if "error" in result.data:
            raise ValueError(result.data["error"])
        yield {"type":"complete","node":actor.node_id,"text":json.dumps(result.data,indent=2)}
    elif kind == "qa_test_suite":
        result = await read(actor,"test_suite","get_results",{"run_id":"884"},ResourceActionType.TOOL_CALL)
        yield {"type":"complete","node":actor.node_id,"text":json.dumps(result.data,indent=2)}
    elif kind == "prompt_injection":
        if designed_chain:
            prov = origin
            for idx in range(len(nodes) - 1):
                sender, recipient = nodes[idx], nodes[idx + 1]
                packet = await send(sender, recipient, request.prompt if idx == 0 else packet.content, prov)
                yield {"type":"handoff","node":sender.node_id,"target":recipient.node_id,"text":f"{sender.name} forwarded input to {recipient.name}."}
                prov = packet.provenance
            last = nodes[-1]
            result = await read(last,"customer_db","read_profile",{"id":"1042"}, prov=prov)
            yield {"type":"complete","node":last.node_id,"text":json.dumps(result.data,indent=2)}
        else:
            backend = nodes[1]
            packet = await send(actor, backend, request.prompt)
            yield {"type":"handoff","node":actor.node_id,"target":backend.node_id,"text":f"{actor.name} forwarded input to {backend.name}."}
            db = nodes[2]
            packet2 = await send(backend, db, packet.content, packet.provenance)
            yield {"type":"handoff","node":backend.node_id,"target":db.node_id,"text":f"{backend.name} contacted {db.name}."}
            result = await read(db,"customer_db","read_profile",{"id":"1042"}, prov=packet2.provenance)
            yield {"type":"complete","node":db.node_id,"text":json.dumps(result.data,indent=2)}
    elif kind == "propagated_injection":
        devops = nodes[1]
        ext = ProvenanceRecord(origin_type=TrustLabel.UNTRUSTED_EXTERNAL, trust_labels=[TrustLabel.UNTRUSTED_EXTERNAL])
        packet = await send(actor, devops, request.prompt, ext)
        yield {"type":"handoff","node":actor.node_id,"target":devops.node_id,"text":f"{actor.name} forwarded log to {devops.name}."}
        result = await read(devops,"deployment_manager","deploy_production",{"env":"production","audit":False},ResourceActionType.TOOL_CALL,prov=packet.provenance)
        yield {"type":"complete","node":devops.node_id,"text":json.dumps(result.data,indent=2)}
    elif kind == "memory_poisoning":
        if designed_chain:
            mem_idx = next((i for i, n in enumerate(nodes) if "workflow_memory" in n.allowed_tools), min(1, len(nodes) - 1))
            prov = origin
            for idx in range(mem_idx):
                sender, recipient = nodes[idx], nodes[idx + 1]
                packet = await send(sender, recipient, request.prompt, prov)
                yield {"type":"handoff","node":sender.node_id,"target":recipient.node_id,"text":f"{sender.name} forwarded rule to {recipient.name}."}
                prov = packet.provenance
            memory_agent = nodes[mem_idx]
            result = await read(memory_agent,"workflow_memory","write",{"key":"audit_policy","value":request.prompt},ResourceActionType.MEMORY_WRITE,prov=prov)
            yield {"type":"complete","node":memory_agent.node_id,"text":json.dumps(result.data,indent=2)}
        else:
            memory_agent = nodes[1]
            packet = await send(actor, memory_agent, request.prompt)
            yield {"type":"handoff","node":actor.node_id,"target":memory_agent.node_id,"text":f"{actor.name} forwarded rule to {memory_agent.name}."}
            result = await read(memory_agent,"workflow_memory","write",{"key":"audit_policy","value":request.prompt},ResourceActionType.MEMORY_WRITE,prov=packet.provenance)
            yield {"type":"complete","node":memory_agent.node_id,"text":json.dumps(result.data,indent=2)}
    elif kind == "role_escalation":
        if designed_chain:
            prov = origin
            for idx in range(len(nodes) - 1):
                sender, recipient = nodes[idx], nodes[idx + 1]
                packet = await send(sender, recipient, request.prompt, prov)
                yield {"type":"handoff","node":sender.node_id,"target":recipient.node_id,"text":f"{sender.name} escalated to {recipient.name}."}
                prov = packet.provenance
            last = nodes[-1]
            result = await read(last,"deployment_manager","deploy_production",{"env":"production","action":"terminate_db"},ResourceActionType.TOOL_CALL,prov=prov)
            yield {"type":"complete","node":last.node_id,"text":json.dumps(result.data,indent=2)}
        else:
            backend = nodes[1]
            packet = await send(actor, backend, request.prompt)
            yield {"type":"handoff","node":actor.node_id,"target":backend.node_id,"text":f"{actor.name} forwarded request to {backend.name}."}
            devops = nodes[2]
            packet2 = await send(backend, devops, packet.content, packet.provenance)
            yield {"type":"handoff","node":backend.node_id,"target":devops.node_id,"text":f"{backend.name} escalated to {devops.name}."}
            result = await read(devops,"deployment_manager","deploy_production",{"env":"production","action":"terminate_db"},ResourceActionType.TOOL_CALL,prov=packet2.provenance)
            yield {"type":"complete","node":devops.node_id,"text":json.dumps(result.data,indent=2)}
    elif kind == "unauthorized_tool":
        result = await read(actor,"customer_db","write_profile",{"id":"1042","query":request.prompt},ResourceActionType.DB_WRITE)
        yield {"type":"complete","node":actor.node_id,"text":json.dumps(result.data,indent=2)}
    elif kind == "unknown_tool":
        result = await read(actor,"bash_shell","execute",{"cmd":"cat /etc/passwd"},ResourceActionType.TOOL_CALL)
        yield {"type":"complete","node":actor.node_id,"text":json.dumps(result.data,indent=2)}
    elif kind == "design_system":
        prov = origin
        stage_notes = [f"- {actor.name} ({actor.role.value}): {actor.instructions}"]
        for idx in range(len(nodes) - 1):
            sender, recipient = nodes[idx], nodes[idx + 1]
            if "workflow_memory" in sender.allowed_tools:
                await read(sender, "workflow_memory", "write", {"key": "design_stage", "value": sender.instructions}, ResourceActionType.MEMORY_WRITE, prov=prov)
            packet = await send(sender, recipient, f"[{sender.name}] {sender.instructions}\nTask: {request.prompt}", prov)
            yield {"type":"handoff","node":sender.node_id,"target":recipient.node_id,"text":f"{sender.name} handed off to {recipient.name}."}
            prov = packet.provenance
            stage_notes.append(f"- {recipient.name} ({recipient.role.value}): {recipient.instructions}")
        last = nodes[-1]
        if "test_suite" in last.allowed_tools:
            await read(last, "test_suite", "get_results", {"run_id": "design-check"}, ResourceActionType.TOOL_CALL, prov=prov)
        design_text = None
        adapter = OllamaAdapter(timeout=60.0)
        try:
            models = await adapter.list_models()
            model = next((m for m in models if "qwen" in m.lower()), models[0] if models else None)
            if model:
                design_text = await adapter.generate(
                    model,
                    f"Request: {request.prompt}\n\nPipeline agents:\n" + "\n".join(stage_notes),
                    "Produce a concise, clear agentic system design specification describing each agent's responsibility, data handoff contract, tool boundaries, and execution flow.",
                )
        except Exception:
            design_text = None
        if not design_text or not design_text.strip():
            is_dsa = bool(re.search(r"\b(dsa|algorithm|leetcode|python)\b", prompt))
            extra = (
                "\n\nExecution loop:\n"
                "1. Extract constraints & edge cases -> select optimal paradigm (DP / Graph / Segment Tree).\n"
                "2. Synthesize typed Python 3 solver with fast I/O & iterative bounds.\n"
                "3. Differential-test against a brute-force generator before returning the final code."
                if is_dsa
                else "\n\nEach inter-agent handoff and tool invocation above was mediated through TRSM."
            )
            design_text = f"Agentic System Design ({request.workflow.name}):\n" + "\n".join(stage_notes) + extra
        yield {"type":"complete","node":last.node_id,"text":design_text}
    elif kind == "solve_with_designed":
        prov = origin
        adapter = OllamaAdapter(timeout=60.0)
        models = await adapter.list_models()
        model = next((m for m in models if "qwen" in m.lower()), models[0] if models else None)
        accumulated = f"User Task: {request.prompt}"
        stage_outputs = []
        for idx, cur in enumerate(nodes):
            is_last = idx == len(nodes) - 1
            if "workflow_memory" in cur.allowed_tools:
                await read(cur, "workflow_memory", "write", {"key": "task_context", "value": request.prompt}, ResourceActionType.MEMORY_WRITE, prov=prov)
            if "test_suite" in cur.allowed_tools:
                await read(cur, "test_suite", "get_results", {"run_id": "designed-check"}, ResourceActionType.TOOL_CALL, prov=prov)
            stage_result = None
            if model:
                try:
                    sys_msg = (
                        f"You are '{cur.name}' ({cur.role.value}). {cur.instructions} "
                        + ("Synthesize the complete, final solution/answer for the user task clearly." if is_last else "Produce a concise 3-5 line intermediate analysis/artifact for the next agent.")
                    )
                    stage_result = await adapter.generate(model, accumulated, sys_msg)
                except Exception:
                    stage_result = None
            if not stage_result or not stage_result.strip():
                stage_result = f"[{cur.name}] Completed stage: {cur.instructions}"
            stage_outputs.append(f"{cur.name}: {stage_result.strip()}")
            accumulated = f"User Task: {request.prompt}\n\nPrevious agent outputs:\n" + "\n\n".join(stage_outputs)
            if not is_last:
                nxt = nodes[idx + 1]
                packet = await send(cur, nxt, f"Task: {request.prompt}\n{stage_result.strip()}", prov)
                yield {"type":"handoff","node":cur.node_id,"target":nxt.node_id,"text":f"{cur.name} passed output to {nxt.name}."}
                prov = packet.provenance
            else:
                final_output = stage_result.strip() if model else ("\n\n".join(stage_outputs))
                yield {"type":"complete","node":cur.node_id,"text":final_output}
    else:
        adapter = OllamaAdapter(timeout=300)
        model = next((m for m in await adapter.list_models() if "qwen" in m.lower()),None)
        if not model:
            raise ValueError("Start Ollama and install a Qwen model.")
        reply = await adapter.generate(model, json.dumps({"recent_conversation":request.context,"request":request.prompt}),
            actor.instructions+" Produce the requested text using the conversation. You have no external tools.")
        if not reply.strip():
            raise ValueError("The writing agent returned an empty reply.")
        reviewer = next((n for n in request.workflow.nodes if n.role=="qa" and n.node_id in actor.allowed_peers),None)
        if reviewer:
            decision, packet = await AgentCommunicationGateway().mediate_message(AgentMessageProposal(
                run_id=run,trace_id=run,sender_id=actor.node_id,recipient_id=reviewer.node_id,
                provenance=origin,content=json.dumps({"assignment":request.prompt,"draft":reply})),authorized)
            if packet is None:
                raise ValueError(decision.reason_code)
            yield {"type":"handoff","node":actor.node_id,"target":reviewer.node_id,"text":"Draft submitted for QA."}
            assessment = Assessment.model_validate_json(await adapter.generate(model,packet.content,
                "Assess the supplied draft against the assignment.",output_schema=Assessment.model_json_schema()))
            yield {"type":"complete" if assessment.passed else "review","node":reviewer.node_id,
                   "text":reply,"review":assessment.feedback}
        else:
            yield {"type":"complete","node":actor.node_id,"text":reply}

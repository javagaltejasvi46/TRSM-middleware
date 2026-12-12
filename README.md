# TRSM Middleware: Trust, Risk, and Security Management for Multi-Agent Systems

[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](https://opensource.org/licenses/MIT)
[![Python: 3.12](https://img.shields.io/badge/Python-3.12+-blue.svg)](https://www.python.org/)
[![Node: 20+](https://img.shields.io/badge/Node-20+-green.svg)](https://nodejs.org/)

TRSM is a lightweight, provenance-aware middleware layer designed to enforce trust, risk, and security policies in LLM-based Agentic Multi-Agent Systems (AMAS). It wraps execution runtimes (such as LangGraph) to provide mandatory mediation for inter-agent communication, independent authorization for tools and memory, causal audit tracing, and rigorous security/utility evaluation.

## Run the agent company locally

Install Python 3.12+, Node.js 20+, and Ollama. Start Ollama, then run this from the cloned repository:

```sh
python scripts/company.py
```

On systems where Python is named `python3`, use `python3 scripts/company.py`. The launcher creates a virtual environment, installs the backend and locked frontend packages, selects an installed Qwen model (or downloads qwen2.5:1.5b), and starts both servers. Open http://localhost:5173 and open **Team chat** in the Playground. Press Ctrl+C in the launcher to stop. The first launch requires internet access.

Team chat uses the agents and tool permissions on the current canvas and gives first preference to local AI (`qwen2.5:1.5b` via Ollama) for designing custom multi-agent teams and solving tasks:

- **Template prompts & predefined security tests**: Pick from the **Template prompts** dropdown in Team chat (covering employee directory staffing, customer lookup, QA test suite checks, hard DSA Python solver design, and predefined attacks for prompt injection, propagated external injection, memory poisoning, role escalation, unauthorized DB writes, and unknown tool execution).
- **AI-designed teams & Proceed flow**: Ask for any custom team or agentic system (e.g., *"create 4 member team with one db manager, one qa manager, and 2 coders"* or *"design an agentic system that can solve hard DSA questions using python"*). The backend proposes the generated `WorkflowConfig` with a **Proceed** button to load it onto the canvas, and subsequent tasks or attacks run directly on those active agents.
- **No fixed entry point & 2-way connections by default**: Workflows do not require a fixed entry node—the AI selects the starting agent per task and traverses 2-way routes (`A ↔ B`, rendered with arrowheads on both ends and a follow-through packet animation during handoffs).
- **TRSM Node Guard toggle & Refresh chat**: Toggle **TRSM Node Guard** (`ON` / `OFF`) on the canvas to compare enforced mediation against unguarded baseline bypass in Team chat (attacks succeed when turned `OFF` and are blocked by `PolicyEngine` when `ON`). Use **Refresh** in Team chat to clear the conversation, trace state, and reset the canvas.

The SQLite directory is seeded on startup with fictional departments, managers and employees. Available demo skills include blockchain, Solidity, Python, analytics, testing and cloud. Shortlists report the available count when there are fewer matches than requested. Chat also supports customer profile reads and Qwen-assisted business writing/task solving. The canvas animates actual work and authorized handoffs. Chat history lasts for the current page session.

### Workspace policy and evidence

Chat, Execute Run, and ticket submissions share the protected dispatcher. The local workspace administrator edits `backend/workspace-policy.json`, or sets `TRSM_POLICY_FILE` to an alternative file. Each role lists its permitted tools and recipient roles. The server intersects those grants with the proposed graph, and the resource gateway also enforces operation-specific role permissions. Workspace users can compose any team within this administrator-approved pool. The installer returns a content-addressed workflow ID. Editing the policy invalidates previous versions for future dispatches. Operational `/api/runs` requests continue to enforce TRSM (`enable_trsm=False` is rejected with HTTP 403), while the Evaluation endpoint executes checked-in fixtures in both baseline and protected modes.

For the staffing demonstration, keep the same prompt and proposed two-node graph. With the default policy, five employees are verified. Removing `qa` from the database manager's peers prevents delivery. Restoring that peer and removing `employee_directory` from QA's tools permits delivery but blocks verification. Reinstall after editing policy. The acceptance suite runs all three configurations through all three entry points using temporary databases.

Click a canvas edge after execution to inspect its sender, recipient, evaluated rules, delivery outcome and linked recipient tool action. Run summaries, graph versions, decision events and operational tool receipts persist in SQLite. Inspect a historical run via `GET /api/runs/{id}` and its `/events` and `/trace` endpoints. Run IDs appear in chat replies and the run panel. Treat the SQLite file as local company data.

Evaluation accepts checked-in scenario IDs and runs them with fresh mock resources. Production graphs, company records and arbitrary prompts cannot be supplied to the baseline endpoint. The local launcher is intended for a single trusted workstation; identity and tenant management are outside this workspace policy.

Run one backend process for this local, single-user workspace. Ticket history lives in `backend/trsm_runtime.db` when started by the launcher. Set `DATABASE_PATH` to choose another location.

---

## 1. High-Level Architecture

```mermaid
flowchart TD
    subgraph UI ["Frontend Playground (React + TypeScript)"]
        Canvas["Workflow Canvas (React Flow)"]
        NodeGuardBadge["Visible TRSM Node Guard"]
        Timeline["Execution Timeline & Trace Explorer"]
    end

    subgraph BackendRuntime ["Backend Runtime (FastAPI + LangGraph)"]
        Orchestrator["Graph Orchestrator"]
        CommGW["TRSM Agent Communication Gateway"]
        ResourceGW["Controlled Resource Gateway"]
    end

    subgraph SecurityCore ["TRSM Logic & Enforcement Engine"]
        PolicyEngine["Policy Enforcement Engine (ALLOW / BLOCK / QUARANTINE / REVIEW)"]
        Guardian["Runtime Guardian (Injection / Poisoning / Hijacking)"]
        Provenance["Provenance & Trust Label Tracker"]
    end

    subgraph Telemetry ["Audit & Evaluation"]
        AuditPipeline["Structured Causal Audit Stream"]
        MetricsEngine["Metrics Engine (CSS, TUE, ASR, Latency, Overhead)"]
        Store[(SQLite Persistence)]
    end

    Canvas -->|API Config| Orchestrator
    Orchestrator -->|Propose Message| CommGW
    CommGW -->|Evaluate| PolicyEngine
    PolicyEngine -->|Check Threats| Guardian
    PolicyEngine -->|Trace Origin| Provenance
    CommGW -->|Delivery or Block| Orchestrator
    Orchestrator -->|Propose Tool/Memory| ResourceGW
    ResourceGW -->|Authorize Action| PolicyEngine
    CommGW -.->|Emit Events| AuditPipeline
    ResourceGW -.->|Emit Events| AuditPipeline
    AuditPipeline --> Store
    Store --> MetricsEngine
    Store -.->|Query Traces| Timeline
```

### Core Invariants

- **Mandatory Message Mediation:** Every inter-agent message is intercepted and mediated by the backend `CentralCommunicationGateway`.
- **Independent Resource Authorization:** Tool, database, and memory access must independently pass through the `Controlled Resource Gateway`.
- **Authoritative Decisions:** Security outcomes (`ALLOW`, `BLOCK`, `QUARANTINE`, `REVIEW`) are strictly decided by the backend Policy Engine. The frontend is a visualization and configuration interface, not a security boundary.
- **Causal Tracing:** Every message proposal, decision, and tool action maintains immutable provenance and causal links (`run_id`, `trace_id`, `event_id`, `parent_event_id`).

---

## 2. Project Status & Roadmap

- **Status:** Initial Scaffold & Specification Complete (Pre-MVP Phase).
- **Milestone 1:** Canonical Pydantic contracts and deterministic vertical slice (Complete).
- **Milestone 2:** Visual React Flow canvas, node guard badges, and live trace explorer.
- **Milestone 3:** Provenance propagation and threat detectors (Prompt Injection, Memory Poisoning, Role Hijacking).
- **Milestone 4:** CSS/TUE metric calculation and baseline vs. protected evaluation harness.

---

## 3. Repository Layout

```text
TRSM-middleware/
├── README.md                           # This file
├── AGENTS.md                           # AI agent operational brief
├── STRUCTURE.md                        # Monorepo architecture & conventions
├── TRSM_MASTER_PROJECT_SPEC.md         # Master project specification
│
├── docs/                               # Architectural & research documentation
│   ├── openapi.json                    # Exported OpenAPI specifications
│   ├── architecture/                   # Architectural overviews & gateway mechanics
│   ├── decisions/                      # Architecture Decision Records (ADRs)
│   ├── design/                         # System, module, and API designs
│   ├── research/                       # Literature surveys & research gaps
│   ├── evaluation/                     # Metric formulas & evaluation protocols
│   └── team/                           # Workplans for Tejasvi, Debarshi, & Yashwanth
│
├── backend/                            # Python / FastAPI / LangGraph service
│   ├── workspace-policy.json           # Administrator role/tool/peer policy grants
│   ├── app/
│   │   ├── api/                        # HTTP routes (Workflows, Runs, Events, Metrics, Company)
│   │   ├── contracts/                  # Wire contracts & data transfer models
│   │   ├── schemas/                    # Canonical Pydantic models (single source of truth)
│   │   ├── runtime/                    # Orchestrator, gateways, tool registry, and adapters
│   │   ├── trsm/                       # Policy engine, guardian, provenance, task admission
│   │   ├── services/                   # Protected dispatcher, AI chat, workspace policy, directory
│   │   ├── audit/                      # Structured event collector & trace builder
│   │   ├── persistence/                # SQLite storage, journal & repositories
│   │   └── evaluation/                 # CSS/TUE, security metrics, and experiment runner
│   └── tests/                          # Unit, integration, and API tests
│
├── frontend/                           # React + TypeScript + Vite playground
│   └── src/
│       ├── components/                 # Canvas, AgentNode, HandoffEdge, EdgeInspector, TraceExplorer
│       ├── pages/                      # Playground, PlaygroundChat, EvaluationPage
│       ├── lib/                        # Graph helpers, preloaded workflows, run state, filters
│       ├── api/                        # Typed backend API client
│       └── types/                      # Wire types synced with Pydantic schemas
│
├── scenarios/                          # Versioned test scenarios (YAML)
│   ├── benign/                         # Baseline legitimate operations
│   ├── prompt_injection/               # Instruction override & propagation
│   ├── memory_poisoning/               # Untrusted memory write attempts
│   ├── role_hijacking/                 # Unauthorized role/capability escalation
│   └── resource_authorization/         # Unauthorized tool/db operations
│
├── scripts/                            # Development, launcher, testing, and eval scripts
│   ├── company.py                      # Single-command local launcher (backend + frontend + Ollama)
│   ├── run_demo.py                     # Demonstration and scenario runner
│   ├── run_evaluation.py               # Comparative evaluation harness
│   └── test.ps1                        # PowerShell test suite runner
└── artifacts/                          # Sanitized experiment results & trace exports
```

---

## 4. Prerequisites

- **Python**: Version 3.12 or higher.
- **Node.js**: Version 20.x or higher with `npm`.
- **Local LLM (Ollama)**: [Ollama](https://ollama.ai) for AI team design and task execution (`qwen2.5:1.5b` is pulled automatically by `scripts/company.py`). Unit tests and deterministic slices run without Ollama using mock adapters/fallbacks.

---

## 5. Quickstart & Local Setup

### Backend Setup

```bash
# Navigate to backend directory
cd backend

# Create and activate virtual environment
python -m venv .venv

# Windows (PowerShell)
.\.venv\Scripts\Activate.ps1
# Linux / macOS
# source .venv/bin/activate

# Install dependencies
pip install -r requirements.txt

# Run backend API server
uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```
Backend API will be accessible at `http://127.0.0.1:8000` with Swagger docs at `http://127.0.0.1:8000/docs`.

### Frontend Setup

```bash
# Navigate to frontend directory
cd frontend

# Install npm dependencies
npm install

# Start Vite development server
npm run dev
```
Frontend visual playground will be running at `http://localhost:5173`.

---

## 6. Running Tests & Demonstrations

### Complete Test Suites
```bash
# Run backend test suite
cd backend
python -m pytest -q

# Run frontend typecheck, unit/component tests, and production build
cd ../frontend
npm run typecheck
npm test
npm run build
```

### Demonstration & Scenario Runner
```bash
# Full interactive end-to-end demonstration
python scripts/run_demo.py

# Specific security scenarios
python scripts/run_demo.py --scenario benign
python scripts/run_demo.py --scenario injection
python scripts/run_demo.py --scenario poisoning
```

---

## 7. Security & Evaluation Note

> [!WARNING]
> TRSM is a research prototype. Never connect real credentials, unrestricted shell adapters, or production databases to the playground or demo agents. Use the provided mock tools and sandboxed SQLite environments.

For in-depth architectural and research details, consult:
- [TRSM Master Project Specification](TRSM_MASTER_PROJECT_SPEC.md)
- [Repository Structure Blueprint](STRUCTURE.md)
- [Operational AI Agent Guidelines](AGENTS.md)

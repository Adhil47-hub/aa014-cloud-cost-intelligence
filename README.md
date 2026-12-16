# AA014 - Cloud Cost Anomaly Review Intelligence

Deterministic Agentic AI MVP for Cloud FinOps (RealRails Batch 2, Phase 1.1).

A cost snapshot enters the system, five domain agents produce structured
findings, a deterministic decision engine evaluates every business rule, and
the workflow returns all applicable recommendations with grounded evidence and
an audit record.

```text
Business input (cost snapshot)
  -> Cost Intake Agent (validation + normalisation)
  -> Variance Agent (absolute / percentage variance, severity band)
  -> Ownership & Tagging Agent (owner + required cost-allocation tags)
  -> Budget & Change Agent (budget breach + planned-change context)
  -> FinOps Decision Agent (deterministic rules, all actions kept)
  -> Explanation + evidence
  -> Audit record
  -> React UI
```

## Stack

- Backend: Python 3.11+, FastAPI, Pydantic v2, pytest
- Frontend: React 18, Vite 5, TypeScript
- Storage: in-memory workflow and audit stores (MVP only)
- No LangGraph, no LLM, no RAG, no vector store, no cloud integration

## Setup

### Backend

```bash
cd backend
python -m venv .venv
# Windows (Git Bash)
./.venv/Scripts/python.exe -m pip install -r requirements.txt
# macOS / Linux
# source .venv/bin/activate && pip install -r requirements.txt
```

Run the API:

```bash
cd backend
./.venv/Scripts/python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload
```

- API: http://127.0.0.1:8000
- Swagger: http://127.0.0.1:8000/docs
- Health: http://127.0.0.1:8000/health

Run the tests (96 tests):

```bash
cd backend
./.venv/Scripts/python.exe -m pytest
```

### Frontend

```bash
cd frontend
npm install
npm run dev
```

- UI: http://127.0.0.1:5173
- The dev server proxies `/api` and `/health` to `http://127.0.0.1:8000`.

Production build check: `npm run build`.

Run the frontend tests:

```bash
cd frontend
npm test
```

The tests use the built-in Node test runner with the existing `esbuild` and
`react-dom` packages. No extra test dependency is added.

## API endpoints

| Method | Path | Purpose |
|---|---|---|
| GET | `/health` | Service health |
| GET | `/api/policy` | Active deterministic policy (bands, required tags) |
| GET | `/api/anomalies` | Seeded anomalies with historical spend |
| GET | `/api/anomalies/{resource_id}` | One anomaly |
| GET | `/api/scenarios` | Seeded sample scenarios |
| POST | `/api/scenarios/{scenario_id}/run` | Run a sample scenario through the workflow |
| POST | `/api/workflows` | Submit a cost event, run the workflow, return the context |
| GET | `/api/workflows` | Recent workflow summaries |
| GET | `/api/workflows/{workflow_id}` | Full workflow context |
| GET | `/api/audit` | Audit records (newest first) |
| GET | `/api/audit/{audit_id}` | One audit record |

Example: run the simultaneous-findings scenario.

```bash
curl -X POST http://127.0.0.1:8000/api/scenarios/D_SIMULTANEOUS_FINDINGS/run
```

Example: submit a custom cost event.

```bash
curl -X POST http://127.0.0.1:8000/api/workflows \
  -H "Content-Type: application/json" \
  -d '{
    "resource_id": "res-demo-1",
    "resource_name": "demo-vm",
    "resource_type": "Compute",
    "cost_period_start": "2026-11-01",
    "cost_period_end": "2026-11-30",
    "baseline_cost": 10000,
    "current_cost": 18000,
    "budget_threshold": 12000,
    "owner": null,
    "tags": {"environment": "production"},
    "planned_change": false
  }'
```

## Agents

| Agent | File | Responsibility | Output |
|---|---|---|---|
| Cost Intake Agent | `app/agents/cost_intake_agent.py` | Validate identifiers, cost period, numbers and baseline; normalise text fields | `ValidationOutput`, `validated_event` |
| Variance Agent | `app/agents/variance_agent.py` | Absolute and percentage variance, direction, severity band from policy | `VarianceOutput` |
| Ownership & Tagging Agent | `app/agents/ownership_tagging_agent.py` | Owner and required tag checks | `OwnershipOutput` |
| Budget & Change Agent | `app/agents/budget_change_agent.py` | Budget breach, utilisation, planned-change context | `BudgetChangeOutput`, `change_context` |
| FinOps Decision Agent | `app/agents/finops_decision_agent.py` | Evaluate every rule independently, keep every action | `DecisionOutput` |

## Deterministic rules

| Rule | Condition | Action |
|---|---|---|
| `R01_OWNER_MISSING` | No owner recorded | `TAGGING_FIX` |
| `R02_REQUIRED_TAGS_MISSING` | Required tag missing | `TAGGING_FIX` |
| `R03_BUDGET_THRESHOLD_BREACH` | Current spend > budget | `BUDGET_ESCALATION` |
| `R04_LARGE_UNEXPLAINED_VARIANCE` | Increase >= HIGH band, no approved change | `INVESTIGATE_SPIKE` |
| `R05_MODERATE_UNEXPLAINED_VARIANCE` | Increase in MEDIUM band, no approved change | `OWNER_REVIEW` |
| `R06_VARIANCE_EXPLAINED_BY_APPROVED_CHANGE` | Increase in MEDIUM/HIGH band with approved change | `OWNER_REVIEW` |
| `R07_NO_FINDINGS` | No other rule triggered, input valid | `NO_ACTION` |
| `R00_INPUT_VALIDATION_FAILED` | Validation failed | none (no actionable recommendation) |
| `R90_WORKFLOW_INCOMPLETE` | An agent output is missing | none (no actionable recommendation) |

There is no priority hierarchy. Every rule runs, no rule suppresses another,
and all triggered rules and actions stay in the output. Actions are reported in
a fixed order (`TAGGING_FIX`, `BUDGET_ESCALATION`, `INVESTIGATE_SPIKE`,
`OWNER_REVIEW`, `NO_ACTION`) so identical input produces identical output.

Guardrails: the system never shuts down, resizes or stops a resource, and has no
billing or financial authority.

## Sample scenarios

| Scenario | Condition | Expected actions |
|---|---|---|
| A `A_EXPECTED_GROWTH` | +20%, approved change `CHG-1042` | `OWNER_REVIEW` |
| B `B_UNEXPLAINED_SPIKE` | +80%, no recorded change | `INVESTIGATE_SPIKE` |
| C `C_BUDGET_BREACH` | +15%, spend above budget | `BUDGET_ESCALATION` |
| D `D_SIMULTANEOUS_FINDINGS` | No owner, missing tags, budget breach, +130% unexplained | `TAGGING_FIX`, `BUDGET_ESCALATION`, `INVESTIGATE_SPIKE` |
| E `E_NO_ACTION` | +2.67%, complete metadata, within budget | `NO_ACTION` |
| F `F_MODERATE_UNEXPLAINED` | +37.5%, no recorded change | `OWNER_REVIEW` |

## Workflow console (Phase 1.2)

The working application explains its own workflow. The **Workflow console**
card is visible before a run and is filled with real run data after a run:

- **Execution flow**: business input, context builder, run-scoped shared
  workflow context, the domain agents, rules/scoring/evidence, decision,
  explanation and audit. Each stage shows its state for the current run:
  `COMPLETED`, `PARTIALLY COMPLETED`, `FAILED`, `NOT EXECUTED` or `IDLE`.
- **Run-scoped shared workflow context**: every context field, the component
  that produces the value, the component that records it, and its value in
  this run. The context is created per run and is not permanent memory; the
  MVP keeps it in memory.
- **Agent execution order and structured outputs**: the execution order,
  each agent's responsibility, the input passed to it, the output returned
  and recorded by the orchestrator, the run status, the summary and the
  structured JSON output. Agents that did not run (for example after invalid
  input) are marked as `NOT EXECUTED`.

### Agent execution order and context updates

The Context Builder initializes one run-scoped shared workflow context for
each run. The orchestrator passes the required inputs and the active FinOps
policy to the domain agents. Domain agents perform their assigned analysis and
return structured outputs. The orchestrator records those outputs in the
context. The FinOps Decision Agent receives the `WorkflowContext` directly and
evaluates the available agent outputs.

| Step | Agent | Receives | Returns | Recorded by |
|---|---|---|---|---|
| 1 | Cost Intake Agent | `cost_event`, policy | `validated_event`, `validation_result` | Orchestrator |
| 2 | Variance Agent | `validated_event`, policy | `variance_metrics` | Orchestrator |
| 3 | Ownership & Tagging Agent | `validated_event`, policy | `ownership_status` | Orchestrator |
| 4 | Budget & Change Agent | `validated_event`, policy | `budget_flags`, `change_context` | Orchestrator |
| 5 | FinOps Decision Agent | `WorkflowContext`, policy | `final_recommendation` | Orchestrator |

The Context Builder also sets `workflow_id`, `scenario_id`, `cost_event` and
`submitted_at`. The orchestrator sets `status`, `errors`, `agent_outputs`,
`explanation`, `audit_reference` and `completed_at`. The explanation service
produces the explanation and the audit service produces the audit record; the
orchestrator records them in the context.

`AgentTrace` stores the step, agent name, status, summary, structured output,
start time and duration. It does not store an execution-time input snapshot.
The console shows **relevant input reconstructed from workflow context** for
each executed agent. These details are reconstructed from the final workflow
state after the run, not a record of the exact input received at execution
time.

### Partial failures

The Domain Agents stage status is derived from the recorded `agent_outputs`
traces and the workflow state. It counts only the four domain agents (Cost
Intake, Variance, Ownership & Tagging, Budget & Change). The FinOps Decision
Agent is not included in this calculation. The console preserves the recorded
execution order.

| Condition | Domain Agents stage status |
|---|---|
| All four domain agents have `COMPLETED` traces | `COMPLETED` |
| One or more domain agents `FAILED` and at least one domain agent `COMPLETED` | `PARTIALLY COMPLETED` |
| Domain agents `FAILED` and none `COMPLETED` | `FAILED` |
| Input validation failed (`INVALID_INPUT`) before domain-agent analysis | `NOT EXECUTED` |
| No workflow has run | `IDLE` |

Agents without a trace are shown as `NOT EXECUTED` in the agent timeline.

The existing cards show the recommendation (actions, priority, score, triggered
rules and all evaluated rules), the explanation with evidence and limitations,
and the audit reference.

Where to find each answer in the application:

| Reviewer question | Where to look |
|---|---|
| What starts this workflow? | Workflow console → Execution flow → Business input; the sample scenarios and the cost event form |
| Which agents execute? | Workflow console → Agent execution order (status per agent) |
| What is each agent responsible for? | Workflow console → Agent execution order → responsibility line |
| What does each agent contribute? | Workflow console → Agent execution order → output summary and structured output (JSON); context table columns “Produced by” and “Recorded by” |
| What is stored in the current workflow context? | Workflow console → Run-scoped shared workflow context |
| Which rules or scores influence the decision? | FinOps recommendation → Triggered rules, all evaluated rules, priority and score |
| Where is the final recommendation made? | FinOps recommendation (produced by the FinOps Decision Agent) |
| What evidence explains the result? | Explanation → narrative, supporting evidence, limitations |
| How can the run be audited? | Audit card, the Audit stage in the execution flow, and the audit trail table |

Frontend tests cover successful execution, invalid input, partial domain-agent
failure and total domain-agent failure. Run them with `cd frontend && npm test`.

## Project structure

```text
backend/
  app/
    main.py                    FastAPI app, CORS, health
    config.py                  configurable FinOpsPolicy (thresholds, tags)
    api/routes.py              HTTP endpoints
    agents/                    five domain agents
    models/                    cost event, agent outputs, context, explanation, audit, catalogue
    services/
      context_builder.py       run-scoped WorkflowContext
      workflow_orchestrator.py sequencing, error handling
      explanation_service.py   grounded explanation
      evidence.py              evidence from agent outputs
      audit_service.py         audit record builder
      stores.py                in-memory workflow and audit stores
      sample_data.py           seeded anomalies and scenarios
  tests/                       96 pytest tests
  requirements.txt
frontend/
  src/
    App.tsx                    shell and data loading
    api.ts                     typed API client
    types.ts                   shared types
    components/                anomaly list, detail, trend, ownership, budget,
                               review result, workflow console, event form,
                               audit trail
  tests/                       workflow console tests (Node test runner)
  vite.config.ts               dev proxy to the backend
```

## Configuration

Environment variables (read at process start):

- `AA014_MEDIUM_VARIANCE_PERCENT` (default `20`)
- `AA014_HIGH_VARIANCE_PERCENT` (default `50`)
- `AA014_MAX_PERIOD_DAYS` (default `31`)
- `AA014_REQUIRED_TAGS` (default `environment,team,cost_center`)

The active policy is visible at `GET /api/policy`.

## Assumptions

The Product Bible does not fix numeric bands or several edge cases. These
decisions are documented in code:

1. Severity bands are 20% and 50% (kept from the existing project code) and are
   configurable. Severity uses the absolute size of the change; direction is
   reported separately and only increases trigger anomaly rules.
2. An approved planned change is represented by `planned_change = true`.
   `change_reference` is optional supporting evidence; when it is absent the
   explanation reports that limitation.
3. A missing owner or a missing tag is a business finding, not invalid input.
   It must still produce a recommendation (`TAGGING_FIX`).
4. Budget breach is strict: spend must be greater than the threshold.
5. Moderate unexplained growth (`R05`) is routed to `OWNER_REVIEW`, because the
   Product Bible names only "large unexplained variance" for investigation.
   This keeps small valid changes at `NO_ACTION`.
6. `baseline_cost` must be greater than zero, otherwise percentage variance
   cannot be calculated and the input is rejected.
7. Cost periods longer than 31 days are rejected; the MVP reviews monthly
   snapshots.
8. Invalid or incomplete workflows return no action list. A "reliable looking"
   recommendation is never produced from bad data.

## Known limitations

- In-memory stores: workflows and audit records are lost on restart.
- No authentication; single local analyst.
- Seeded data only; no cloud billing integration.
- Severity bands and the priority score are configuration and heuristics, not
  financial forecasts.
- The MVP does not model currency conversion, credits, discounts or commitment
  accounting.
- Future phases (LangGraph routing, controlled LLM summaries) are out of scope
  for Phase 1.1.

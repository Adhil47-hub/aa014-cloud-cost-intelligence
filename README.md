# AA014 - Cloud Cost Anomaly Review Intelligence

AA014 is a deterministic FinOps review product for cloud cost snapshots.
Five specialized agents validate a cost snapshot, measure variance, check
ownership and tags, check budget and planned changes, and apply a fixed rule
set. A deterministic decision engine returns every applicable recommendation
with grounded evidence and an audit record. An optional, controlled Google
Gemini layer rewrites the deterministic findings in clearer language. It
cannot change decisions, rules, scores, priorities, routes or evidence.

## 1. Project overview and business problem

Cloud cost changes have different causes: expected growth, missing owners or
tags, a budget breach, or an unexplained spike. Manual review can treat the
same cost snapshot differently from one analyst to the next, or can stop at
the first finding and miss others.

AA014 applies the same configured rules to every cost snapshot. It returns
all applicable recommendations, their evidence, and an audit trail, so the
review is repeatable and easy to explain.

## 2. Intended users and product features

Intended users:

- FinOps analysts who review cloud cost changes.
- Cloud operations leads who need a clear next step for an anomaly.
- Application owners who must confirm or investigate a cost change.

Product features:

- Seeded anomalies and six reproducible sample scenarios.
- Custom cost snapshot submission.
- Deterministic review of variance, ownership, tags, budget and planned
  changes.
- All applicable recommendations kept together, never reduced to one finding.
- Plain-language recommendation, next steps, evidence, limitations and
  guardrails.
- Business-first UI with five views: Overview, New Cost Review, Review
  Results, Recent Reviews, and Advanced Explainability & Audit.
- Workflow console with the execution flow, run-scoped context and five-agent
  trace.
- In-memory review history and audit trail with route and LLM metadata.
- Optional Gemini explanation enhancement with strict validation and
  deterministic fallback.

## 3. Five specialized agents

| Agent | File | Responsibility | Output |
|---|---|---|---|
| Cost Intake Agent | `backend/app/agents/cost_intake_agent.py` | Validate identifiers, cost period, numbers and baseline; normalise text fields | `ValidationOutput`, `validated_event` |
| Variance Agent | `backend/app/agents/variance_agent.py` | Absolute and percentage variance, direction, severity band from policy | `VarianceOutput` |
| Ownership & Tagging Agent | `backend/app/agents/ownership_tagging_agent.py` | Owner and required tag checks | `OwnershipOutput` |
| Budget & Change Agent | `backend/app/agents/budget_change_agent.py` | Budget breach, utilisation, planned-change context | `BudgetChangeOutput`, `change_context` |
| FinOps Decision Agent | `backend/app/agents/finops_decision_agent.py` | Evaluate every rule independently, keep every action | `DecisionOutput` |

## 4. Deterministic decision engine

The FinOps Decision Agent evaluates every rule. No rule suppresses another.
All triggered rules and actions stay in the output. Actions are reported in a
fixed order (`TAGGING_FIX`, `BUDGET_ESCALATION`, `INVESTIGATE_SPIKE`,
`OWNER_REVIEW`, `NO_ACTION`) so identical input and policy give identical
output. This order is for reporting only; it is not a priority hierarchy.

| Rule | Condition | Action |
|---|---|---|
| `R00_INPUT_VALIDATION_FAILED` | Validation failed | none (no actionable recommendation) |
| `R01_OWNER_MISSING` | No owner recorded | `TAGGING_FIX` |
| `R02_REQUIRED_TAGS_MISSING` | Required tag missing | `TAGGING_FIX` |
| `R03_BUDGET_THRESHOLD_BREACH` | Current spend > budget | `BUDGET_ESCALATION` |
| `R04_LARGE_UNEXPLAINED_VARIANCE` | Increase >= HIGH band, no approved change | `INVESTIGATE_SPIKE` |
| `R05_MODERATE_UNEXPLAINED_VARIANCE` | Increase in MEDIUM band, no approved change | `OWNER_REVIEW` |
| `R06_VARIANCE_EXPLAINED_BY_APPROVED_CHANGE` | Increase in MEDIUM/HIGH band with approved change | `OWNER_REVIEW` |
| `R07_NO_FINDINGS` | No other rule triggered, input valid | `NO_ACTION` |
| `R90_WORKFLOW_INCOMPLETE` | An agent output is missing | none (no actionable recommendation) |

Severity uses the absolute size of the change. Direction is reported
separately, and only increases trigger anomaly rules. Priority is HIGH when
`BUDGET_ESCALATION` or `INVESTIGATE_SPIKE` is present, MEDIUM when
`TAGGING_FIX` or `OWNER_REVIEW` is present, and LOW otherwise. Score starts
from the variance severity base (`LOW` 15, `MEDIUM` 45, `HIGH` 75), adds 10
for each extra action beyond the first, and is capped at 100.

Default policy: MEDIUM band from 20%, HIGH band from 50%, longest cost period
31 days, required tags `environment,team,cost_center`. The policy is
configurable and visible at `GET /api/policy`.

Guardrails: the system never shuts down, resizes or stops a resource, and has
no billing or financial authority.

## 5. LangGraph architecture and conditional routing

One compiled LangGraph `StateGraph` in
`backend/app/services/workflow_graph.py` runs the workflow. Nodes reuse the
existing agents and services and return explicit state updates. Graph state
is the run-scoped shared workflow context for one execution. It is not
persistent memory.

```text
START
  -> context
  -> cost_intake
  -> variance
  -> ownership_tagging
  -> budget_change
  -> finops_decision
  -> route_after_decision (conditional edge)
       -> route_input_rejected       -> llm_explanation -> explanation_audit -> END
       -> route_workflow_incomplete  -> llm_explanation -> explanation_audit -> END
       -> route_tagging              -> llm_explanation -> explanation_audit -> END
       -> route_escalation           -> llm_explanation -> explanation_audit -> END
       -> route_investigation        -> llm_explanation -> explanation_audit -> END
       -> route_multi_finding        -> llm_explanation -> explanation_audit -> END
       -> route_normal_review        -> llm_explanation -> explanation_audit -> END
```

Routing runs after the FinOps Decision Agent has evaluated every rule. It
consumes the deterministic result and never replaces a rule, suppresses a
finding or skips required evaluation. `evaluate_route()` selects the route
from state; `route_after_decision()` is the conditional-edge router.

| Route | Condition | Destination node |
|---|---|---|
| `input_rejected` | `decision_status == "INVALID_INPUT"` | `route_input_rejected` |
| `workflow_incomplete` | decision is missing or `decision_status == "INCOMPLETE"` | `route_workflow_incomplete` |
| `tagging_path` | action set is exactly `{TAGGING_FIX}` | `route_tagging` |
| `escalation_path` | action set is exactly `{BUDGET_ESCALATION}` | `route_escalation` |
| `investigation_path` | action set is exactly `{INVESTIGATE_SPIKE}` | `route_investigation` |
| `multi_finding_path` | two or more distinct actions | `route_multi_finding` |
| `normal_review_path` | action set is `{OWNER_REVIEW}` or `{NO_ACTION}` | `route_normal_review` |

Each route node prepares a structured `route_context` follow-up from existing
deterministic outputs only. Routing uses the action set, not a priority
order. For scenario D, `multi_finding_path` prepares three follow-ups and the
decision still returns `TAGGING_FIX`, `BUDGET_ESCALATION` and
`INVESTIGATE_SPIKE`.

Each node appends one `graph_trace` entry with the node name, timestamps,
status (`COMPLETED`, `SKIPPED` or `FAILED`), short summary and duration. The
selected route is stored in the in-memory audit record as an optional `route`
field (`condition`, `route`, `destination`, `reason`). Graph trace and route
context are internal to graph state and logs.

Failure behavior:

- Invalid input: domain nodes return a `SKIPPED` trace entry and no output.
  The decision returns `INVALID_INPUT`. The route, explanation and audit
  still complete.
- Domain-agent failure: later nodes and the decision still run. The decision
  returns `INCOMPLETE`. Explanation, audit and storage complete.
- Decision-agent failure: no recommendation is stored, `status = FAILED`, and
  the audit record has `fallback_status = AGENT_FAILURE`. Explanation, audit
  and storage still complete.

## 6. Controlled Gemini explanation enhancement and fallback

The optional LLM is an explanation layer only. The adapter in
`backend/app/services/llm_service.py` is the only place that knows the
provider contract. It uses the official `google-genai` Python SDK with the
model `gemini-3.5-flash-lite`.

Allowed: summarise deterministic findings, explain the selected route,
explain existing recommendations and evidence, and summarise existing
investigation follow-ups.

Not allowed: recalculate values, change rules, actions, priority, score or
routing, invent evidence, replace the FinOps Decision Agent, or execute cloud
or financial operations.

Execution sequence:

```text
Deterministic agents
  -> LangGraph conditional route
  -> llm_explanation node
       -> bounded evidence payload (deterministic facts only)
       -> Gemini generate_content request (google-genai, JSON output schema)
       -> response parsing + strict Pydantic validation
       -> validated content OR explicit fallback metadata
  -> explanation_audit node
  -> API response / React UI / audit record
```

The node always builds the deterministic explanation first. It skips the
provider call with status `SKIPPED` when no valid recommendation exists
(rejected input, incomplete or failed workflow). Valid `NO_ACTION` still
calls the provider.

The validated LLM result is stored only in the additive `explanation.llm`
field. It never overwrites the deterministic `headline`, `narrative`,
`rule_reasons`, `evidence`, `limitations` or `guardrails`.

Configuration (backend process environment; the backend does not read `.env`
files itself):

| Variable | Default | Meaning |
|---|---|---|
| `LLM_ENABLED` | `false` | `true`, `1`, `yes` or `on` enables the call. Any other value disables it and makes no provider call. |
| `LLM_PROVIDER` | `gemini` | Only `gemini` is supported. |
| `LLM_MODEL` | `gemini-3.5-flash-lite` | Exact Gemini model ID. |
| `LLM_API_KEY` | empty | Gemini API key. Required only when the LLM is enabled. |
| `LLM_TIMEOUT` | `30` | Request timeout in seconds, above `0` and at most `120`; invalid values use `30`. |

`.env.example` contains placeholders only. `.gitignore` excludes `.env` and
other `.env.*` files. The API key stays in the backend process environment.
It is never hardcoded, logged, returned in an API response, sent to the
frontend or stored in audit records.

Structured output validation in `backend/app/models/llm.py`:

- Required fields: `summary`, `reasons`, `investigation_summary`.
- `summary` and `investigation_summary`: 1 to 1200 characters after trimming.
- `reasons`: 1 to 6 items, each 1 to 500 characters after trimming.
- Extra fields are forbidden (`extra="forbid"`).
- Model output is treated as untrusted data.

Metadata fields: `llm_used`, `provider`, `model`, `status`, `fallback_used`,
`validation_status`, `duration_ms` and `error_category`. Metadata appears in
`explanation.llm`, the graph trace summary and logs, and the additive
metadata-only audit field `audit.llm`. Error categories are fixed safe labels
(such as `TIMEOUT`, `PROVIDER_UNAVAILABLE`, `AUTH_ERROR`, `RATE_LIMITED`,
`PROVIDER_ERROR`, `MISSING_API_KEY`, `UNSUPPORTED_PROVIDER`, `MISSING_MODEL`,
`EMPTY_RESPONSE`, `MALFORMED_JSON`, `INVALID_STRUCTURE`,
`UNEXPECTED_ERROR`). Raw exceptions, API keys, headers, prompts and raw
provider responses are never stored.

| Status | Meaning | `llm_used` | `fallback_used` | `validation_status` |
|---|---|---|---|---|
| `SUCCESS` | Provider returned valid structured output. | `true` | `false` | `PASSED` |
| `DISABLED` | LLM is disabled by configuration. No provider call is made. | `false` | `false` | `NOT_RUN` |
| `SKIPPED` | No valid recommendation exists to explain. No provider call is made. | `false` | `false` | `NOT_RUN` |
| `UNAVAILABLE` | Timeout, connection error or provider HTTP 5xx. | `false` | `true` | `NOT_RUN` |
| `FAILED` | Missing key/model, unsupported provider, authentication or permission error, rate limit or quota exhaustion, model not found or another provider error. | `false` | `true` | `NOT_RUN` |
| `INVALID_OUTPUT` | Empty response, malformed JSON, missing fields, wrong types, extra fields or length/count limit failure. | `false` | `true` | `FAILED` |

Every LLM failure keeps the deterministic explanation. The workflow never
fails because the LLM is unavailable. The deterministic audit
`fallback_status` (`NONE`, `INPUT_REJECTED` or `AGENT_FAILURE`) keeps its
meaning; LLM fallback is recorded in `llm.status`, `llm.fallback_used`,
`llm.validation_status` and `llm.error_category`.

Phase 3.2 live execution evidence (provider calls in automated tests are
mocked):

| Field | Result |
|---|---|
| Provider | Gemini |
| Model | `gemini-3.5-flash-lite` |
| Status | `SUCCESS` |
| Fallback used | `false` |
| Validation | `PASSED` |

## 7. Explanation and audit capabilities

- **Deterministic explanation** is always built from workflow context and
  agent outputs only. It contains a headline, narrative lines, rule reasons,
  evidence, limitations and guardrails.
- **Plain-language summary** (from Gemini) appears above the deterministic
  explanation only when valid content exists. The deterministic explanation
  is always shown. When enhancement text is unavailable, the UI shows a
  business message instead of a technical status.
- **Workflow console** shows the execution flow, including the "LLM
  explanation enhancement" stage, the run-scoped context table, the five
  agents in order, structured outputs, raw rule evaluations and the score.
- **Audit record** stores the input reference and hash, policy, agent
  sequence, agent outputs, triggered rules, final actions, explanation
  summary, errors, status, fallback status, and the optional `route` and
  metadata-only `llm` fields. The Advanced Explainability & Audit view shows
  the audit trail and detail. Audit records do not store LLM text, prompts,
  raw responses or the API key.
- **Recent Reviews** lists completed, invalid and incomplete workflows from
  the current server session, newest first.

## 8. Architecture diagram

```text
Browser
  |
  |  React 18 + Vite 5 + TypeScript (static bundle)
  v
Frontend UI (Overview, New Cost Review, Review Results,
             Recent Reviews, Advanced Explainability & Audit)
  |
  |  HTTP /api and /health (JSON)
  v
FastAPI backend (Python, Pydantic v2, uvicorn)
  |
  v
LangGraph StateGraph (backend/app/services/workflow_graph.py)
  context -> cost_intake -> variance -> ownership_tagging
          -> budget_change -> finops_decision
          -> conditional route (7 route nodes)
          -> llm_explanation (optional, bounded, validated)
          -> explanation_audit
  |
  +--> Deterministic agents and services
  +--> Gemini adapter (google-genai) -- optional, only when LLM_ENABLED=true
  |        |  any failure -> deterministic explanation (no error to the user)
  |        v
  |    Google Gemini API (gemini-3.5-flash-lite)
  |
  +--> In-memory stores: workflow contexts and audit records (not persisted)
```

No database, queue, cache, RAG, vector store, MCP or observability platform
is used.

## 9. Technology stack

| Area | Technology |
|---|---|
| Backend | Python, FastAPI, Pydantic v2, uvicorn, httpx, pytest |
| Orchestration | LangGraph `StateGraph` (`langgraph>=1.0,<2.0`) with one conditional edge |
| Controlled LLM | Google Gemini through `google-genai>=3.12,<4.0`; optional, disabled by default |
| Frontend | React 18, Vite 5, TypeScript 5.6 |
| Frontend tests | Node built-in test runner (`node --test`) with `esbuild` and `react-dom` from the existing install |
| Storage | In-memory workflow and audit stores |
| Local containers | Docker Compose: `python:3.12-slim` backend, `node:22-alpine` build + `nginx:1.27-alpine` frontend |
| Cloud demo | Render (backend, Free plan) and Vercel (static frontend) |

Version notes: the backend code requires Python 3.11 or later (it imports
`typing.Self`). The Docker image uses `python:3.12-slim`; local validation
used Python 3.14.8. The frontend Docker image uses `node:22-alpine`; local
validation used Node 22.23.5. Other versions were not verified.

## 10. Local setup and run instructions

### Backend

Create a virtual environment and activate it. Choose the command for your
system:

```bash
cd backend
python -m venv .venv
```

- Windows (PowerShell): `. .venv\Scripts\Activate.ps1`
- Windows (Git Bash): `source .venv/Scripts/activate`
- macOS / Linux: `source .venv/bin/activate`

Install the dependencies. The same `python -m ...` commands work on Windows,
macOS and Linux after activation:

```bash
python -m pip install -r requirements.txt
```

Run the API from the `backend` folder with the virtual environment active:

```bash
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload
```

- API: http://127.0.0.1:8000
- Swagger: http://127.0.0.1:8000/docs
- Health: http://127.0.0.1:8000/health

Run the backend tests (228 tests; all Gemini calls are mocked, so no API key
or internet access is needed). Use the same command on Windows, macOS and
Linux with the virtual environment active:

```bash
cd backend
python -m pytest
```

Alternatively, call the virtual environment Python directly without
activating it:

- Windows: `.\.venv\Scripts\python.exe -m pytest`
- macOS / Linux: `.venv/bin/python -m pytest`

Enable the optional Gemini enhancement in the backend process environment:

```bash
export LLM_ENABLED=true
export LLM_PROVIDER=gemini
export LLM_MODEL=gemini-3.5-flash-lite
export LLM_API_KEY="your-gemini-api-key"
export LLM_TIMEOUT=30
```

In PowerShell, set the same variables with `$env:LLM_ENABLED = "true"` and
the same pattern for the other variables.

If `LLM_ENABLED` is not `true`, or the provider fails, the deterministic
explanation is returned.

### Frontend

```bash
cd frontend
npm install
npm run dev
```

- UI: http://127.0.0.1:5173
- The dev server proxies `/api` and `/health` to `http://127.0.0.1:8000`
  (override with `AA014_API_TARGET`).

Production build and frontend tests:

```bash
cd frontend
npm run build
npm test
```

`npm run build` runs `tsc --noEmit` and `vite build`.

### Docker Compose

```bash
docker compose up -d --build
docker compose ps
docker compose logs -f
```

| Service | URL |
|---|---|
| Frontend | http://127.0.0.1:5173 |
| Backend | http://127.0.0.1:8000 |
| Backend docs | http://127.0.0.1:8000/docs |
| Backend health | http://127.0.0.1:8000/health |
| Health through the frontend proxy | http://127.0.0.1:5173/health |

The frontend image serves the static bundle with nginx and proxies `/api` and
`/health` to the `backend` service, so browser requests are same-origin. The
backend and frontend publish ports on `127.0.0.1` only. Each image has a
health check, and the frontend waits for the backend health check.

`docker-compose.yml` passes these backend variables with defaults:

| Variable | Default |
|---|---|
| `AA014_MEDIUM_VARIANCE_PERCENT` | `20` |
| `AA014_HIGH_VARIANCE_PERCENT` | `50` |
| `AA014_MAX_PERIOD_DAYS` | `31` |
| `AA014_REQUIRED_TAGS` | `environment,team,cost_center` |
| `LLM_ENABLED` | `false` |
| `LLM_PROVIDER` | `gemini` |
| `LLM_MODEL` | `gemini-3.5-flash-lite` |
| `LLM_API_KEY` | empty |
| `LLM_TIMEOUT` | `30` |

Override them in a local `.env` file next to `docker-compose.yml` (ignored by
Git) or in the shell before `docker compose up -d`. Stop with
`docker compose down`. No volumes are used, so workflow and audit data are
lost when the backend container restarts.

### Backend environment variables

- `PORT` (default `8000`): listening port; Render sets this variable.
- `AA014_CORS_ORIGINS` (default empty): comma-separated extra browser origins
  allowed to call the API. Wildcards are ignored; entries must be plain
  `http` or `https` origins. Local origins for ports `5173` and `4173` are
  always allowed.
- `AA014_MEDIUM_VARIANCE_PERCENT`, `AA014_HIGH_VARIANCE_PERCENT`,
  `AA014_MAX_PERIOD_DAYS`, `AA014_REQUIRED_TAGS`: deterministic policy.
- `LLM_ENABLED`, `LLM_PROVIDER`, `LLM_MODEL`, `LLM_API_KEY`, `LLM_TIMEOUT`:
  controlled LLM configuration.

Frontend build-time variables: `VITE_API_BASE_URL` (default empty; use the
backend origin only, no `/api` suffix) and `AA014_API_TARGET` (Vite dev proxy
target only).

### API endpoints

| Method | Path | Purpose |
|---|---|---|
| GET | `/health` | Service health |
| GET | `/api/policy` | Active deterministic policy |
| GET | `/api/anomalies` | Seeded anomalies with historical spend |
| GET | `/api/anomalies/{resource_id}` | One anomaly |
| GET | `/api/scenarios` | Seeded sample scenarios |
| POST | `/api/scenarios/{scenario_id}/run` | Run a sample scenario through the workflow |
| POST | `/api/workflows` | Submit a cost event and run the workflow |
| GET | `/api/workflows` | Recent workflow summaries |
| GET | `/api/workflows/{workflow_id}` | Full workflow context |
| GET | `/api/audit` | Audit records (newest first) |
| GET | `/api/audit/{audit_id}` | One audit record |

## 11. Cloud demo deployment

These are cloud demo deployments, not a production-ready service:

| Item | URL |
|---|---|
| Frontend (Vercel) | https://aa014-cloud-cost-intelligence.vercel.app/ |
| Backend (Render) | https://aa014-cloud-cost-intelligence-api.onrender.com/ |
| Health check (Render) | https://aa014-cloud-cost-intelligence-api.onrender.com/health |
| API docs (Render) | https://aa014-cloud-cost-intelligence-api.onrender.com/docs |

Health response:

```json
{"status":"healthy","service":"aa014","version":"1.2.0"}
```

Deployment settings:

- Render backend: `render.yaml` blueprint, Free plan, root directory
  `backend`, build `pip install -r requirements.txt`, start
  `uvicorn app.main:app --host 0.0.0.0 --port $PORT`, health check `/health`.
  Set `AA014_CORS_ORIGINS` to the Vercel origin. To enable Gemini on Render,
  add the five `LLM_*` variables there; keep `LLM_API_KEY` out of Vercel and
  code.
- Vercel frontend: root directory `frontend`, framework preset Vite, build
  `npm run build`, output `dist`, and `VITE_API_BASE_URL` set to
  `https://aa014-cloud-cost-intelligence-api.onrender.com` at build time.

Render Free plan instances can spin down and restart, which clears the
in-memory stores. Workflow and audit data are not persisted.

## 12. Three reproducible demo scenarios

Run any scenario in the UI (New Cost Review), or with:

```bash
curl -X POST http://127.0.0.1:8000/api/scenarios/{scenario_id}/run
```

| Demo | Scenario | Expected action(s) | Route | What it shows |
|---|---|---|---|---|
| Normal review | `A_EXPECTED_GROWTH` | `OWNER_REVIEW` | `normal_review_path` | +20% increase covered by approved change `CHG-1042`; rule `R06`, priority MEDIUM, score 45. The owner confirms the result. |
| Conditional / exception | `D_SIMULTANEOUS_FINDINGS` | `TAGGING_FIX`, `BUDGET_ESCALATION`, `INVESTIGATE_SPIKE` | `multi_finding_path` | No owner, missing tags, budget breach and +130% unexplained. Rules `R01` to `R04`, priority HIGH, score 95. One route prepares three follow-ups and keeps every action. |
| LLM / fallback | `B_UNEXPLAINED_SPIKE` | `INVESTIGATE_SPIKE` | `investigation_path` | +80% increase with no approved change; rule `R04`, priority HIGH, score 75. With `LLM_ENABLED=true`, Gemini adds a validated plain-language summary. If the provider is disabled or fails, the same deterministic explanation is returned and the fallback is recorded in metadata. |

The other seeded scenarios are `C_BUDGET_BREACH` (`BUDGET_ESCALATION`),
`E_NO_ACTION` (`NO_ACTION`) and `F_MODERATE_UNEXPLAINED` (`OWNER_REVIEW`).

## 13. Verified tests

| Check | Command | Result |
|---|---|---|
| Backend tests | `cd backend && python -m pytest` (virtual environment active) | 228 passed |
| Frontend tests | `cd frontend && npm test` | 27 passed |
| Frontend build | `cd frontend && npm run build` | Successful (`tsc --noEmit` and `vite build`) |

Backend tests include policy and agent tests, API and CORS tests, LangGraph
orchestration and routing tests, explanation and audit tests, and mocked
Gemini tests. Frontend tests cover the workflow console states, LLM
presentation and fallback messages, review results, recent reviews and audit
detail. All Gemini calls in automated tests are mocked. The Phase 3.2 live
Gemini execution result is listed in section 6.

## 14. Limitations and non-goals

Limitations:

- Workflow contexts and audit records are stored in process memory only.
  They are lost on restarts, redeploys or spin-down, and are not shared
  between instances.
- The data is synthetic sample data. The scenarios and anomalies are for
  demonstration.
- There is no live cloud billing integration.
- There is no enterprise authentication or tenant isolation. The API is
  open; everyone who uses a server sees the same review history. Do not use
  real sensitive cost data on a public deployment.
- The optional LLM adds a dependency on Gemini. It is disabled by default,
  and every failure keeps the deterministic explanation.
- LLM validation checks structure, types, required fields and limits. It does
  not prove that every sentence matches the evidence semantically; the
  deterministic fields stay authoritative.
- Only Google Gemini with the `gemini-3.5-flash-lite` model is supported.
- Graph trace, route context, LLM text and metadata are in memory only.
  Audit records keep safe LLM metadata, not prompts, raw provider responses
  or LLM text.
- Severity bands and the priority score are configuration and heuristics, not
  financial forecasts.
- The system does not model currency conversion, credits, discounts or
  commitment accounting.

Non-goals:

- The system does not shut down, resize, stop or change any cloud resource
  or budget.
- It does not make billing or financial decisions.
- It is not a production FinOps platform.
- It does not use RAG, a vector store, MCP, persistent memory, fine-tuning or
  multiple LLM providers.

## 15. Technical evolution

1. **Deterministic sequential workflow (Phase 1.1):** five agents ran in a
   fixed order with deterministic rules, evidence, explanation and in-memory
   audit. Phase 1.2 added the workflow console; Phase 1.3 added Docker
   Compose; Phase 1.4 added the cloud demo deployment.
2. **LangGraph orchestration (Phase 2.1):** the sequential workflow moved into
   one compiled `StateGraph`. Agents, rules, API contracts and UI stayed the
   same.
3. **Conditional routing (Phase 2.2):** one deterministic conditional edge
   after the FinOps Decision Agent selects one of seven routes. Each route
   builds a structured follow-up from existing outputs. All routes converge
   on the shared explanation and audit nodes. Simultaneous findings are
   preserved.
4. **Controlled Gemini explanation enhancement (Phase 2.3):** one shared,
   bounded `llm_explanation` node adds validated plain-language text above
   the deterministic explanation. Output is strictly validated, fallback is
   explicit, and all decisions stay deterministic.
5. **Business-first product UI (Phase 3.1):** the interface presents review
   outcomes in plain language, with five views, a recent reviews list, and an
   advanced explainability and audit view. Technical metadata moved behind
   that advanced view. Phase 3.2 validated the full product, live Gemini
   execution, deployment and documentation.

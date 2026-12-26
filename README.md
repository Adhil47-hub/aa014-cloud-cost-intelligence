# AA014 - Cloud Cost Anomaly Review Intelligence

Deterministic Agentic AI MVP for Cloud FinOps (RealRails Batch 2).
Phase 1 is complete. The project went through four phases: Phase 1.1
(deterministic MVP), Phase 1.2 (workflow console), Phase 1.3 (Docker packaging
and local validation) and Phase 1.4 (cloud deployment on Render and Vercel).
Phase 1.4 passed with documented limitations.

Phase 2.1 is complete: the sequential workflow orchestration now runs as a
LangGraph `StateGraph`. Phase 2.2 is complete: after the FinOps Decision Agent
the graph selects one deterministic route from the decision action set. One
action uses its single route; two or more actions use the shared
`multi_finding_path`. Each route node prepares a structured `route_context`
follow-up from existing deterministic outputs, and every route converges on
the shared explanation and audit node. The agents, deterministic rules, API
contracts and frontend stay unchanged.

Phase 2.3 adds one controlled, bounded LLM explanation enhancement through
Google Gemini with the `google-genai` Python SDK and the model
`gemini-3.5-flash-lite`. The
LLM only rewrites deterministic findings in clear language. It cannot change
rules, actions, priority, score, routing, evidence or recommendations. Its
output passes strict validation, and any failure keeps the existing
deterministic explanation.

A cost snapshot enters the system, five domain agents produce structured
findings, a deterministic decision engine evaluates every business rule, and
the workflow returns all applicable recommendations with grounded evidence and
an audit record.

```text
Business input (cost snapshot)
  -> Context node (run-scoped shared workflow context)
  -> Cost Intake Agent (validation + normalisation)
  -> Variance Agent (absolute / percentage variance, severity band)
  -> Ownership & Tagging Agent (owner + required cost-allocation tags)
  -> Budget & Change Agent (budget breach + planned-change context)
  -> FinOps Decision Agent (deterministic rules, all actions kept)
  -> Deterministic route (Phase 2.2: input rejected, incomplete, tagging,
     escalation, investigation, multi-finding or normal review)
  -> Controlled LLM explanation enhancement (Phase 2.3: bounded evidence,
     strict output validation, explicit deterministic fallback)
  -> Explanation + Audit node (shared by every route)
  -> React UI
```

In Phases 2.1, 2.2 and 2.3 these steps are LangGraph nodes in one compiled
graph. See "LangGraph orchestration (Phase 2.1)", "Conditional routing
(Phase 2.2)" and "Controlled LLM explanation enhancement (Phase 2.3)".

## Stack

- Backend: Python 3.11+, FastAPI, Pydantic v2, pytest, LangGraph (`langgraph>=1.0,<2.0`), httpx
- Frontend: React 18, Vite 5, TypeScript
- Storage: in-memory workflow and audit stores (MVP only)
- Orchestration: LangGraph `StateGraph` with deterministic conditional routing and one shared fallback-safe LLM explanation node
- Controlled LLM explanation enhancement only: Google Gemini (`google-genai` SDK), optional, disabled by default
- No RAG, no vector store, no MCP, no persistent memory, no fine-tuning, no cloud billing integration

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

Run the tests (224 tests, including mocked LLM tests; no real API key or
internet access is needed):

```bash
cd backend
./.venv/Scripts/python.exe -m pytest
```

Controlled LLM configuration (optional; disabled by default). The backend
reads these variables from the process environment. It does not read `.env`
files itself, so export them in your shell, or set them on the hosting
service:

```bash
# Git Bash
export LLM_ENABLED=true
export LLM_PROVIDER=gemini
export LLM_MODEL=gemini-3.5-flash-lite
export LLM_API_KEY="your-gemini-api-key"
export LLM_TIMEOUT=30
```

`.env.example` shows placeholders only. `.gitignore` excludes `.env` and
other `.env.*` files. The API key stays in the backend and is never sent to
the frontend, stored in audit records or written to logs. If no key is set, or
the provider fails, the workflow still returns the deterministic explanation.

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

## Docker (Phase 1.3)

Run the same application with Docker Compose. The backend and frontend run as
separate services on a private Compose network.

### Prerequisites

- Docker Desktop (Windows/macOS) or Docker Engine with the Compose plugin (Linux).
- Ports `8000` and `5173` free on `127.0.0.1`.
- Internet access on the first build to pull base images and packages.

### Files

| File | Purpose |
|---|---|
| `backend/Dockerfile` | Python 3.12 slim image, installs `requirements.txt`, starts `uvicorn app.main:app` on `0.0.0.0:8000` |
| `backend/.dockerignore` | Excludes `.venv`, caches, tests, `.env` files, logs |
| `frontend/Dockerfile` | Multi-stage build: Node 22 builds the React app, nginx serves the static bundle |
| `frontend/nginx.conf` | Serves the app and proxies `/api` and `/health` to the `backend` service |
| `frontend/.dockerignore` | Excludes `node_modules`, `dist`, tests, `.env` files, logs |
| `docker-compose.yml` | Defines the `backend` and `frontend` services, ports, environment and restart policy |

### Build and run

```bash
docker compose build
docker compose up -d
```

Or build and start in one step:

```bash
docker compose up -d --build
```

Check status and logs:

```bash
docker compose ps
docker compose logs -f
```

### URLs

| Service | URL |
|---|---|
| Frontend | http://127.0.0.1:5173 |
| Backend | http://127.0.0.1:8000 |
| Backend docs | http://127.0.0.1:8000/docs |
| Backend health | http://127.0.0.1:8000/health |
| Health through the frontend proxy | http://127.0.0.1:5173/health |

Health response:

```json
{"status":"healthy","service":"aa014","version":"1.2.0"}
```

### How the services communicate

JavaScript in the browser cannot resolve Docker service names. The frontend
image therefore serves the React production build with nginx and uses nginx as
a reverse proxy:

- Browser → `http://127.0.0.1:5173/api/...` → nginx → `http://backend:8000/api/...`
- Browser → `http://127.0.0.1:5173/health` → nginx → `http://backend:8000/health`

The Docker frontend build leaves `VITE_API_BASE_URL` empty, so the frontend
keeps its existing relative `/api` base URL and needs no build-time API URL.
Browser requests to the API are same-origin, so no CORS entry is needed for
the Docker frontend. The backend CORS list keeps the local development origins
for non-Docker `npm run dev` use. The containers keep the existing API
contracts.

Docker Compose creates a default bridge network for the project. Inside this
network the frontend reaches the backend by its service name (`backend`, port
`8000`). The containers do not publish ports to other hosts: Compose maps
`8000` and `5173` to `127.0.0.1` only. The frontend service waits for the
backend health check (`depends_on: condition: service_healthy`), and both
services use `restart: unless-stopped`.

Each image defines a Docker health check:

- Backend: `GET http://127.0.0.1:8000/health` every 10 seconds.
- Frontend: `GET http://127.0.0.1/` on port 80 every 10 seconds.

### Stop

```bash
docker compose down
```

This stops and removes the containers and the Compose network. No volumes are
used.

### Environment configuration

`docker-compose.yml` passes the existing deterministic policy variables to the
backend with these defaults:

| Variable | Default |
|---|---|
| `AA014_MEDIUM_VARIANCE_PERCENT` | `20` |
| `AA014_HIGH_VARIANCE_PERCENT` | `50` |
| `AA014_MAX_PERIOD_DAYS` | `31` |
| `AA014_REQUIRED_TAGS` | `environment,team,cost_center` |

Override them in the shell before `docker compose up -d`, or put them in a
local `.env` file next to `docker-compose.yml` (ignored by Git):

```bash
# Git Bash
AA014_HIGH_VARIANCE_PERCENT=60 docker compose up -d
```

```powershell
# PowerShell
$env:AA014_HIGH_VARIANCE_PERCENT = "60"; docker compose up -d
```

The active policy is visible at `GET /api/policy`.

### In-memory storage in Docker

Workflow contexts and audit records stay in the memory of the backend
container process. They are not written to disk. They are lost when the
backend process restarts, for example after `docker compose restart backend`,
`docker compose down` or a container crash. There is no persistent storage.

### Troubleshooting

| Problem | Check |
|---|---|
| `docker` command not found (Windows) | Start Docker Desktop. If the CLI is still not on PATH, add `<DockerDesktop>\resources\bin` to PATH or open a new terminal. |
| Docker daemon not running | Start Docker Desktop and wait until it is ready (`docker info`). |
| Port already in use | Stop the local process on `8000` or `5173`, or change the host port in `docker-compose.yml` (left side of `ports`). |
| Frontend cannot reach backend | Run `docker compose ps`; both services must be `healthy`. Check `docker compose logs backend` and `curl http://127.0.0.1:8000/health`. |
| CORS error | Add the browser origin to `AA014_CORS_ORIGINS` on the backend. In Docker use the frontend URL `http://127.0.0.1:5173` and call the API through nginx, not directly on port `8000` from another origin. |
| Incorrect API URL | By default the frontend calls the relative path `/api`. Set `VITE_API_BASE_URL` to the backend origin (for example on Vercel), or set `AA014_API_TARGET` to change the Vite dev proxy target. |
| Container exits immediately | Read `docker compose logs <service>` for the error. |
| Health check fails | Check `/health` on port `8000` and the frontend root on port `5173`; increase the start period only if the host is slow. |
| Code or dependency changes not visible | Rebuild: `docker compose up -d --build`. |

## Phase 1.3 validation

Validation was done on this Docker Compose stack. The table separates automated
tests, Docker checks and browser-based validation.

| Check | Type | Result |
|---|---|---|
| Backend tests (`cd backend && ./.venv/Scripts/python.exe -m pytest`) | Automated tests | 96 passed |
| Frontend tests (`cd frontend && npm test`) | Automated tests | 7 passed |
| Frontend production build (`cd frontend && npm run build`) | Build | Successful |
| `docker compose build` | Image build | Backend and frontend images built |
| `docker compose ps` | Container status | Both containers running and healthy |
| `GET http://127.0.0.1:8000/health` | Docker health endpoint | HTTP 200, body `{"status":"healthy","service":"aa014","version":"1.2.0"}` |
| `GET http://127.0.0.1:5173/health` | Health endpoint through the nginx proxy | HTTP 200, same body |
| Scenarios A, B, C, D (`POST /api/scenarios/{scenario_id}/run` through `http://127.0.0.1:5173`) | Scenario validation | Results match the expected recommendations in "Sample scenarios" |
| Scenarios B and D in the browser | Browser-based workflow validation | Recommendation, explanation, evidence, agent trace and audit reference shown; API requests returned 200 or 201 |
| `docker compose restart` | Restart validation | Both containers healthy again; `GET /api/policy` and `GET /health` through the proxy returned 200 |

The scenario validation confirmed these details for each of the four scenarios:

- The expected actions, priority band and score.
- The expected rule evaluations from `R01` to `R06`.
- Five completed agent traces in the defined execution order.
- Nine evidence items.
- An audit reference and a matching audit record.

The browser validation used Chromium. The page showed "API connected", and the
browser console and network log showed no errors.

The backend test count was 96 at Phase 1.3. It was 102 after the six CORS
origin tests were added in Phase 1.4. It was 150 after the ten Phase 2.1
LangGraph orchestration tests and the 38 Phase 2.2 routing tests were added.
It is 224 after the Phase 2.3 controlled LLM tests and the corrective review
tests were added.

Not covered by this validation: custom cost event form submission through the
browser, other browsers, concurrent requests, and overriding the policy
environment variables. The `POST /api/workflows` endpoint is covered by the
backend test suite.

## Cloud deployment (Phase 1.4): Render + Vercel

Phase 1.4 deployed the same AA014 application to two managed services:

- Render runs the FastAPI backend on the Free plan.
- Vercel serves the React/Vite frontend as a static site.

No business logic, agent order, deterministic rules, scores, priorities,
explanations, evidence or audit records change. The frontend calls the same
`/api` paths.

### How the frontend communicates with the backend

- The browser loads the frontend from Vercel over HTTPS.
- When `VITE_API_BASE_URL` is set at frontend build time, every API request
  goes to `<VITE_API_BASE_URL>/api/...` on the public Render backend. The value
  is the backend origin only (no `/api` suffix). Trailing slashes are removed.
- When `VITE_API_BASE_URL` is empty, every API request uses the relative path
  `/api/...`. This is the default for local `npm run dev` (Vite proxy) and for
  Docker (nginx proxy).
- Calls from the Vercel frontend to the Render backend are cross-origin. Add
  the Vercel frontend origin to `AA014_CORS_ORIGINS` on Render. The local
  development origins stay allowed, and wildcard (`*`) entries are ignored.
- The backend health-check URL is `GET /health` on the Render service.

### Production deployment

| Item | Value |
|---|---|
| Frontend (Vercel) | https://aa014-cloud-cost-intelligence.vercel.app/ |
| Backend (Render) | https://aa014-cloud-cost-intelligence-api.onrender.com/ |
| Health check (Render) | https://aa014-cloud-cost-intelligence-api.onrender.com/health |
| Reviewed deployment commit | `13f5a2caddf091c4ce6b8cfff4e0612118e0fe9a` |

The reviewed deployment commit is `13f5a2caddf091c4ce6b8cfff4e0612118e0fe9a`
("Use Render free compute plan"). It adds `plan: free` to `render.yaml` on top
of the Phase 1.4 deployment preparation commit `7151295`.

The settings and steps below document the deployed configuration. You can use
them to recreate or redeploy the services.

### Render backend

The repository contains `render.yaml` with the Render settings. You can also
enter the same values in the Render Dashboard.

| Setting | Value |
|---|---|
| Service type | Web service |
| Plan | Free (`plan: free` in `render.yaml`) |
| Runtime | Python |
| Root directory | `backend` |
| Build command | `pip install -r requirements.txt` |
| Start command | `uvicorn app.main:app --host 0.0.0.0 --port $PORT` |
| Health check path | `/health` |

Render sets `PORT` for the web service. The backend binds to `0.0.0.0` and
reads `PORT` (default `8000` when it is not set).

Environment variables on Render:

| Variable | Required | Purpose |
|---|---|---|
| `AA014_CORS_ORIGINS` | Yes for the Vercel frontend | Comma-separated browser origins allowed to call the API. The production value is `https://aa014-cloud-cost-intelligence.vercel.app`. Separate multiple origins with commas. |
| `AA014_MEDIUM_VARIANCE_PERCENT` | No (default `20`) | Lower bound of the MEDIUM variance band. |
| `AA014_HIGH_VARIANCE_PERCENT` | No (default `50`) | Lower bound of the HIGH variance band. |
| `AA014_MAX_PERIOD_DAYS` | No (default `31`) | Longest accepted cost period. |
| `AA014_REQUIRED_TAGS` | No (default `environment,team,cost_center`) | Comma-separated required cost-allocation tags. |
| `LLM_ENABLED` | No (default `false`) | Set to `true` to enable the controlled LLM explanation enhancement. When it is not `true`, the deterministic explanation is used and no provider call is made. |
| `LLM_PROVIDER` | No (default `gemini`) | Only `gemini` is supported. |
| `LLM_MODEL` | No (default `gemini-3.5-flash-lite`) | Exact Gemini model ID. |
| `LLM_API_KEY` | Only when `LLM_ENABLED=true` | Secret Gemini API key. Set it only on the Render backend, never in Vercel or any frontend variable. |
| `LLM_TIMEOUT` | No (default `30`) | Request timeout in seconds. Invalid or out-of-range values (must be above `0` and at most `120`) use the default. |

`PORT` is provided by Render. Do not set `AA014_CORS_ORIGINS` to `*`; the
backend ignores wildcard entries and never allows every origin.

Deployment steps:

1. In Render, create a Blueprint from the repository (it reads `render.yaml`),
   or create a web service and enter the settings in the table above.
2. When Render prompts for `AA014_CORS_ORIGINS`, you can enter the Vercel
   origin after the frontend is created. Save the value and let the service
   restart.
3. Check the health endpoint on the Render service:

```text
https://aa014-cloud-cost-intelligence-api.onrender.com/health
```

The response is the existing health payload:

```json
{"status":"healthy","service":"aa014","version":"1.2.0"}
```

### Vercel frontend

Import the repository into Vercel and use these project settings:

| Setting | Value |
|---|---|
| Root directory | `frontend` |
| Framework preset | Vite |
| Build command | `npm run build` |
| Output directory | `dist` |

The Vercel project needs one environment variable:

| Variable | Value | Purpose |
|---|---|---|
| `VITE_API_BASE_URL` | `https://aa014-cloud-cost-intelligence-api.onrender.com` | Public Render backend origin used by all API requests. Do not add `/api`; trailing slashes are removed. |

Vite reads `VITE_API_BASE_URL` at build time. Do not add any `LLM_*`
variable to Vercel: the frontend only receives the safe LLM metadata in the
workflow and audit responses. If `LLM_ENABLED` is not `true` on Render, or
the key is missing or the provider fails, the deployed API keeps its existing
deterministic behavior and explanation. No deployment was made in Phase 2.3. Set it before the first deploy,
and redeploy after changing it. No `vercel.json` is needed; the Vite preset and
project settings are sufficient. The application is a single page with no
client-side routes, so no rewrite rules are needed.

Suggested order:

1. Deploy the Render backend and copy its service URL.
2. Deploy the Vercel frontend with `VITE_API_BASE_URL` set to that Render
   origin.
3. Copy the Vercel production origin and set `AA014_CORS_ORIGINS` on Render.
   Add other origins (for example Vercel preview origins) with commas.
4. Open the Vercel URL and confirm that the status shows "API connected".

### Phase 1.4 deployment validation

The Phase 1.4 deployment review was accepted. The review reported these
results:

| Area | Result |
|---|---|
| Frontend deployment | Deployed on Vercel |
| Backend deployment | Deployed on Render (Free plan) |
| Health check | Passed: `/health` returned HTTP 200 |
| Frontend/backend connectivity | Passed: the Vercel frontend reached the Render API |
| Five-agent workflow execution | Passed in production |
| Recommendation generation | Passed in production |
| Explanation and evidence | Passed in production |
| Audit capability | Passed in production |

Production workflow testing was completed successfully. The review did not
record exact scenario counts, evidence counts or error counts.

During the Phase 1 final documentation closure, these URLs were checked again:
`GET https://aa014-cloud-cost-intelligence-api.onrender.com/health` returned
HTTP 200 with `{"status":"healthy","service":"aa014","version":"1.2.0"}`,
and the Vercel frontend root returned HTTP 200. The production workflow tests
were not repeated during the documentation closure.

### In-memory storage in the cloud

Workflow contexts and audit records stay in the memory of the Render backend
instance. They are not written to a database or disk. They are lost when the
instance restarts, redeploys or spins down, and they are not shared between
instances. The Vercel frontend is static and has no data storage.

The local development setup and the Docker Compose setup above stay unchanged.

## Phase 1 final validation results

This table separates automated local tests, Docker validation, cloud
deployment validation and manual production workflow testing.

| Check | Category | Result |
|---|---|---|
| Backend tests before CORS tests (`cd backend && ./.venv/Scripts/python.exe -m pytest`) | Automated local tests | 96 passed (Phase 1.3) |
| Backend tests after CORS tests (`cd backend && ./.venv/Scripts/python.exe -m pytest`) | Automated local tests | 102 passed (re-run during documentation closure) |
| Frontend tests (`cd frontend && npm test`) | Automated local tests | 7 passed (re-run during documentation closure) |
| Frontend production build (`cd frontend && npm run build`) | Build | Successful (re-run during documentation closure) |
| `docker compose config --quiet` | Docker configuration check | Passed (Phase 1.4) |
| Docker Compose runtime regression | Docker runtime validation | Not executed in Phase 1.4: the Docker daemon was unavailable |
| Docker Compose runtime validation of the local stack | Docker runtime validation | Passed in Phase 1.3 (see "Phase 1.3 validation") |
| Render backend and Vercel frontend deployment | Cloud deployment validation | Deployed; see "Production deployment" |
| Production workflow testing | Manual production workflow testing | Completed successfully in the Phase 1.4 review: connectivity, five-agent workflow, recommendation, explanation and evidence, audit |

Scenario outcomes with reliable evidence:

- Local Docker validation in Phase 1.3 confirmed scenarios A, B, C and D
  through the frontend proxy, and scenarios B and D in the browser.
- The Phase 1.4 review confirmed production workflow testing, but the
  repository holds no per-scenario production counts or logs.

## LangGraph orchestration (Phase 2.1)

Phase 2.1 replaces only the sequencing mechanism. `run_workflow()` and
`run_scenario()` invoke one compiled LangGraph `StateGraph` through the same
adapters. The existing agents and services are reused, and their business
logic is unchanged.

### Component mapping

| Existing component | LangGraph representation |
|---|---|
| `build_context()` | `context` node: initialises the run-scoped shared workflow context |
| `WorkflowContext` fields | `WorkflowState` graph state |
| Cost Intake Agent (`run_cost_intake`) | `cost_intake` node |
| Variance Agent (`run_variance_analysis`) | `variance` node |
| Ownership & Tagging Agent (`run_ownership_check`) | `ownership_tagging` node |
| Budget & Change Agent (`run_budget_change_check`, `build_change_context`) | `budget_change` node |
| FinOps Decision Agent (`run_finops_decision`) | `finops_decision` node |
| Controlled LLM adapter (`enhance_explanation`) | `llm_explanation` node: bounded evidence, output validation and deterministic fallback |
| `build_explanation()`, `record_audit()`, workflow store save | `explanation_audit` node: stores and audits the explanation built by `llm_explanation` |
| `run_workflow()` | Invocation of the compiled graph |

### Graph

Phase 2.1 used this fixed linear path:

```text
START
  -> context
  -> cost_intake
  -> variance
  -> ownership_tagging
  -> budget_change
  -> finops_decision
  -> explanation_audit
  -> END
```

Phase 2.2 adds one conditional edge after `finops_decision`. Phase 2.3 adds
one shared `llm_explanation` node between every route node and
`explanation_audit`. The current graph is shown under "Updated graph" in
"Conditional routing (Phase 2.2)" and in "Controlled LLM explanation
enhancement (Phase 2.3)". The graph uses explicit `add_node()` calls, fixed
`add_edge()` calls and one `add_conditional_edges()` call. There is no RAG,
vector database, MCP or persistence.

### Graph state

The typed `WorkflowState` in `backend/app/services/workflow_graph.py` holds
the run-scoped shared workflow context fields: `workflow_id`, `scenario_id`,
`cost_event`, `validated_event`, `validation_result`, `variance_metrics`,
`ownership_status`, `budget_flags`, `change_context`, `agent_outputs`,
`final_recommendation`, `explanation`, `audit_reference`, `errors`, `status`,
`submitted_at` and `completed_at`. It adds internal `graph_trace`,
`route_selection` and `route_context` fields for graph bookkeeping and
route-specific follow-ups. The validated LLM text and metadata are stored in
the additive `explanation.llm` field, not in a separate state field. The state
is not persistent memory.

`agent_outputs`, `errors` and `graph_trace` use additive reducers, so a node
update appends to earlier entries and never discards an earlier trace or
error. Each node returns explicit state updates and reuses the existing domain
logic.

### Node guards and failure behavior

- Invalid input: the `cost_intake` node sets `status = INVALID_INPUT`. The
  `variance`, `ownership_tagging` and `budget_change` nodes return a `SKIPPED`
  trace entry and no output. The `finops_decision` node still runs and returns
  the existing `INVALID_INPUT` result. The `explanation_audit` node still runs.
- Domain-agent failure: the failed node records the agent error and a `FAILED`
  trace entry. Later domain nodes and the `finops_decision` node still run.
  The decision returns the existing `INCOMPLETE` result, and explanation,
  audit and workflow storage complete with the existing fallback status.
- Decision-agent failure: the `finops_decision` node records the agent error
  and a `FAILED` trace entry, keeps no final recommendation, and sets
  `status = FAILED`. The `workflow_incomplete` route still runs, and
  explanation, audit and workflow storage still complete. The audit record
  has `status = FAILED` and `fallback_status = AGENT_FAILURE`.
- LLM execution scope: the `llm_explanation` node always builds the
  deterministic explanation first. It skips the provider call with status
  `SKIPPED` for rejected input and incomplete or failed workflows. A disabled
  LLM, missing key, timeout, provider error, rate limit, empty response,
  malformed JSON or invalid structure becomes explicit fallback metadata in
  `explanation.llm`; the deterministic explanation is kept and the workflow
  still completes with the same status. No LLM failure fails the workflow.
- Node guards are unchanged by Phase 2.2 and 2.3; a route node prepares its
  structured `route_context` follow-up from existing outputs, records the
  selected route and appends the route trace. The shared `llm_explanation`
  node then appends its own trace entry before `explanation_audit` runs.

### Traceability

Each node appends one `graph_trace` entry to graph state with a stable node
identifier (`context`, `cost_intake`, `variance`, `ownership_tagging`,
`budget_change`, `finops_decision`, the selected route node,
`llm_explanation` and `explanation_audit`), entry timestamp, completion
timestamp, status (`COMPLETED`, `SKIPPED` or `FAILED`), short summary and
duration in milliseconds. Each node also logs `node_enter` and `node_exit`
lines through the `app.services.workflow_graph` logger. Route nodes also log
`route_context_prepared` with the route and follow-up actions. The
`llm_explanation` trace summary and logs report the actual LLM status,
provider, model, fallback flag, validation status, error category and
duration. They never contain the API key, request headers, prompt or raw
provider response.

The `graph_trace`, `route_selection` and `route_context` are internal graph
bookkeeping and route follow-up data. They are not added to `WorkflowContext`,
`AgentTrace` or API responses, so the Workflow Console keeps the same
five-agent execution sequence and internal nodes are not shown as business
agents. The selected route is also stored in the additive optional `route`
field of the in-memory audit record. Phase 2.3 adds the LLM node status to the
Workflow Console execution flow, the additive `explanation.llm` field in the
workflow response, and the additive `audit.llm` metadata field in audit
records.

### Compatibility

- `POST /api/workflows` and `POST /api/scenarios/{scenario_id}/run` call the
  compiled graph through `run_workflow()` and `run_scenario()`.
- All API paths, response models, HTTP status codes, stores, rules, scores,
  priorities, evidence and deterministic explanations are unchanged.
- Audit records keep every existing field and value. They add one optional
  nested `route` field (`condition`, `route`, `destination`, `reason`).
  Existing callers of `build_audit_record()` and `record_audit()` keep the same
  behavior; the field defaults to `None` when no route is supplied.
- Phase 2.3 adds the optional `explanation.llm` field to the workflow
  explanation and the optional `llm` metadata field to audit records. The
  deterministic explanation fields and every business field keep their
  previous values. The frontend now shows the LLM enhancement source and
  status, and still shows the five-agent sequence.

## Conditional routing (Phase 2.2)

Phase 2.2 adds meaningful deterministic conditional routing. The Product Bible
section 20 names the future routing opportunity (TAG_GAP, BUDGET_BREACH,
LARGE_UNEXPLAINED, EXPLAINED), and existing outcomes add invalid input and an
incomplete workflow. The graph routes only after the FinOps Decision Agent has
evaluated every rule, so routing consumes the existing deterministic result.
It never replaces a rule, never suppresses a finding and never skips required
business evaluation. All routes converge on the shared `explanation_audit`
node.

### Route table

| Route name | Product Bible condition | State fields inspected | Deterministic test | Destination node | Expected outcome |
|---|---|---|---|---|---|
| `input_rejected` | Invalid input (validation failure; R00_INPUT_VALIDATION_FAILED) | `final_recommendation.decision_status`, `validation_result.errors` | `decision_status == "INVALID_INPUT"` | `route_input_rejected` | Input rejected; decision stays `INVALID_INPUT`; explanation and audit still run |
| `workflow_incomplete` | Incomplete workflow or agent failure (R90_WORKFLOW_INCOMPLETE) | `final_recommendation` (`None` or status), `validated_event`, `variance_metrics`, `ownership_status`, `budget_flags` | decision is `None` or `decision_status == "INCOMPLETE"` | `route_workflow_incomplete` | No recommendation from incomplete output; explanation and audit still run |
| `tagging_path` | TAG_GAP (section 20; missing owner/tag gives TAGGING_FIX, section 12) | `final_recommendation.actions` | `decision_status == "RECOMMENDED"` and the action set is exactly `{TAGGING_FIX}` | `route_tagging` | One tagging follow-up; all triggered actions stay in the decision |
| `escalation_path` | BUDGET_BREACH (section 20; budget threshold breach gives BUDGET_ESCALATION) | `final_recommendation.actions` | `decision_status == "RECOMMENDED"` and the action set is exactly `{BUDGET_ESCALATION}` | `route_escalation` | One escalation follow-up; all triggered actions stay in the decision |
| `investigation_path` | LARGE_UNEXPLAINED (section 20; large unexplained variance gives INVESTIGATE_SPIKE) | `final_recommendation.actions` | `decision_status == "RECOMMENDED"` and the action set is exactly `{INVESTIGATE_SPIKE}` | `route_investigation` | One investigation follow-up; all triggered actions stay in the decision |
| `multi_finding_path` | Two or more simultaneous findings; preserves every triggered action | `final_recommendation.actions` | `decision_status == "RECOMMENDED"` and the action set has two or more distinct actions | `route_multi_finding` | One structured follow-up for every action; no priority order is applied |
| `normal_review_path` | EXPLAINED to normal review (section 20), plus moderate OWNER_REVIEW and NO_ACTION | `final_recommendation.actions`, `budget_flags.planned_change` | `decision_status == "RECOMMENDED"` and the action set is `{OWNER_REVIEW}` or `{NO_ACTION}` | `route_normal_review` | One normal-review follow-up; owner review or no action |

### No invented priority

Product Bible section 13 says: "Apply metadata and budget hard rules first,
then classify anomaly severity using configured variance bands." It does not
order tagging against budget breach, and it does not define a routing priority
for simultaneous findings. `ACTION_ORDER` is a reporting order only. Routing
uses the action set, not a priority order: one action selects its single path,
and two or more actions select `multi_finding_path`. That handler prepares a
follow-up for every action in `decision.actions`, including combinations such
as `TAGGING_FIX` plus `OWNER_REVIEW`. No rule, action or recommendation is
discarded.

For scenario D the selected route is `multi_finding_path`. The decision still
returns `[TAGGING_FIX, BUDGET_ESCALATION, INVESTIGATE_SPIKE]` with rules R01 to
R04, priority `HIGH` and score `95`. The route context has three follow-ups.

### Distinct route handlers and route context

Each route node has its own handler. The handler reads `route_selection` from
`evaluate_route()` and builds a `route_context` (`route`, `condition`,
`follow_ups`). Each follow-up has `action`, `condition`, triggered `rules` and
structured `facts` copied from existing agent outputs only. The handler does
not re-evaluate thresholds, add rules, change scores, or change decision,
explanation or audit values.

- `route_input_rejected`: validation errors and error count from
  `validation_result`, plus the decision rules.
- `route_workflow_incomplete`: missing outputs, agent errors and decision
  availability.
- `route_tagging`: owner/tag gaps and missing tags from `ownership_status`.
- `route_escalation`: threshold, current cost, excess and utilisation from
  `budget_flags`.
- `route_investigation`: baseline, current, variance and severity from
  `variance_metrics`.
- `route_normal_review`: planned-change and variance facts for `OWNER_REVIEW`,
  or the decision status for `NO_ACTION`.
- `route_multi_finding`: one follow-up for every action in `decision.actions`.

### Updated graph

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

The `llm_explanation` node was added in Phase 2.3; see "Controlled LLM
explanation enhancement (Phase 2.3)".

### Implementation and traceability

- `evaluate_route(state)` in `backend/app/services/workflow_graph.py` is the
  separately testable deterministic routing test. It returns the condition,
  route, destination node and a short grounded reason.
- `route_after_decision(state)` is the conditional-edge router. It calls
  `evaluate_route()` and logs `route_evaluated` and `route_selected` through
  the `app.services.workflow_graph` logger.
- `build_workflow_graph()` registers the seven route nodes through
  `ROUTE_NODE_HANDLERS` and one
  `add_conditional_edges(finops_decision, route_after_decision, ...)` call.
  Each route node has one fixed edge to `explanation_audit`.
- The selected route is stored in graph state as `route_selection`
  (`condition`, `route`, `destination`, `reason`). The route handler stores
  `route_context` and logs `route_context_prepared`. The node adds one
  `graph_trace` entry whose summary states the route, condition, reason and
  prepared follow-ups. The trace also shows entry/completion time, status and
  duration.
- Route context is internal graph state. It is not added to `WorkflowContext`,
  the API response or the frontend.
- The selected route is also stored in the existing in-memory audit record as
  an optional nested `route` field (`condition`, `route`, `destination`,
  `reason`). This is additive and backward compatible: all old fields stay the
  same, and direct audit callers without a route get `route = None`. It is not
  persistent storage.
- Route nodes are not business agents. `agent_outputs` keeps the same
  five-agent sequence and steps 1 to 5.

### Scenarios validated

| Scenario | Route | Follow-ups | Result |
|---|---|---|---|
| A_EXPECTED_GROWTH | `normal_review_path` | OWNER_REVIEW | OWNER_REVIEW (R06), priority MEDIUM, score 45 |
| B_UNEXPLAINED_SPIKE | `investigation_path` | INVESTIGATE_SPIKE | INVESTIGATE_SPIKE (R04), priority HIGH, score 75 |
| C_BUDGET_BREACH | `escalation_path` | BUDGET_ESCALATION | BUDGET_ESCALATION (R03), priority HIGH, score 15 |
| D_SIMULTANEOUS_FINDINGS | `multi_finding_path` | TAGGING_FIX, BUDGET_ESCALATION, INVESTIGATE_SPIKE | TAGGING_FIX, BUDGET_ESCALATION, INVESTIGATE_SPIKE (R01 to R04), priority HIGH, score 95 |
| E_NO_ACTION | `normal_review_path` | NO_ACTION | NO_ACTION (R07) |
| F_MODERATE_UNEXPLAINED | `normal_review_path` | OWNER_REVIEW | OWNER_REVIEW (R05) |
| Invalid input | `input_rejected` | INPUT_REJECTED | INVALID_INPUT, no actions |
| Agent or decision failure | `workflow_incomplete` | WORKFLOW_INCOMPLETE | INCOMPLETE or no recommendation, no actions |

A custom event with a missing owner and moderate unexplained variance uses
`multi_finding_path` with `TAGGING_FIX` and `OWNER_REVIEW` follow-ups
(`R01` and `R05`).

The Phase 2.2 tests check all five single-action routes, the rule-valid
multi-action combinations, scenario D with all three recommendations, missing
owner plus moderate variance, invalid input, incomplete workflow, agent and
decision failures, distinct route-context facts, optional audit route data,
old audit caller compatibility, unchanged API responses, route logs,
boundaries and store isolation. The deterministic outputs for all seeded
scenarios, invalid input and agent failure were compared with the Phase 2.1
output and stayed identical, apart from the new additive audit `route` field.

### Limitations

- Routing happens after the full deterministic evaluation. The graph does not
  short-circuit early, because that could drop simultaneous findings.
- The route context is in graph state and structured logs, and the selected
  route is in the in-memory audit record. Neither is shown in the browser UI,
  because the existing frontend contract is unchanged.
- The route does not execute an external action. It prepares a deterministic
  follow-up view from existing outputs; the decision output stays the same.
- Routing and route data are in memory only. No route data is persisted beyond
  the in-memory stores.

## Controlled LLM explanation enhancement (Phase 2.3)

Phase 2.3 adds one bounded, controlled and fallback-safe LLM enhancement. It
explains deterministic workflow findings in clearer language. It does not
replace any agent, rule, score, priority, route or decision.

### Role and boundary

The LLM is allowed to:

1. Summarise deterministic findings.
2. Explain the selected workflow route in understandable language.
3. Explain existing recommendations and their supporting evidence.
4. Summarise investigation findings and human follow-up actions already
   established by the deterministic workflow.

The LLM must never:

- recalculate variance or budget values;
- apply or modify business rules;
- change recommendations or actions;
- change priority or score;
- change conditional routing;
- invent evidence, facts or findings;
- replace the FinOps Decision Agent;
- execute cloud or financial operations.

The deterministic workflow remains the sole authority for all business
decisions. The Product Bible section 21 names this role: optional
summarisation and explanation generation while variance and budget decisions
stay deterministic.

### Architecture and execution sequence

```text
Deterministic agents
  -> LangGraph conditional route
  -> deterministic FinOps Decision output (already complete)
  -> llm_explanation node (backend/app/services/llm_service.py)
       -> bounded evidence payload (structured deterministic facts only)
       -> Gemini generate_content request (google-genai SDK)
       -> response parsing + strict Pydantic validation
       -> validated content OR explicit fallback metadata
  -> explanation_audit node (shows deterministic explanation + additive LLM text)
  -> API response / React UI / audit record
```

All seven routes converge on the shared `llm_explanation` node and then on the
shared `explanation_audit` node. The node always builds the existing
deterministic explanation first. It skips the provider call with status
`SKIPPED` when the route is rejected or incomplete, or when no valid
recommendation exists, except a valid `NO_ACTION` decision. The validated LLM
result is stored only in the additive `explanation.llm` field. It never
overwrites the deterministic
`headline`, `narrative`, `rule_reasons`, `evidence`, `limitations` or
`guardrails`, and it never touches the decision, route, score, priority,
rules or stored agent outputs.

### Configuration

| Variable | Default | Meaning |
|---|---|---|
| `LLM_ENABLED` | `false` | `true`, `1`, `yes` or `on` enables the call. Any other value disables it and makes no provider call. |
| `LLM_PROVIDER` | `gemini` | Only `gemini` is supported. |
| `LLM_MODEL` | `gemini-3.5-flash-lite` | Exact Gemini model ID. Do not add a suffix. |
| `LLM_API_KEY` | empty | Gemini API key. Required only when the LLM is enabled. Read only from the backend process environment. |
| `LLM_TIMEOUT` | `30` | Request timeout in seconds. Values must be above `0` and at most `120`; invalid values use `30`. |

`.env.example` contains placeholders only. `.gitignore` protects `.env` and
other local `.env.*` files. The backend reads process environment variables
(for example Render environment variables, Docker environment values or shell
`export`); it does not read `.env` files itself. The API key is never hardcoded,
logged, returned in an API response, sent to the frontend or stored in audit
records. Repomix contains no secret values.

### Gemini request and response contract

The adapter in `backend/app/services/llm_service.py` uses the official
`google-genai` Python SDK. Provider-specific logic is isolated in this one
service.

- SDK client: `genai.Client(api_key=LLM_API_KEY, http_options=...)`. The
  canonical `LLM_API_KEY` environment variable maps directly to the SDK API
  key. No other secret variable is required.
- Model: exact model ID `gemini-3.5-flash-lite`.
- Call: `client.models.generate_content(...)` with a fixed system prompt, one
  bounded JSON evidence message, `temperature: 0.2` and
  `max_output_tokens: 900`.
- Structured output: `response_mime_type="application/json"` and
  `response_json_schema` set to the JSON Schema generated from
  `LLMExplanationContent`. The raw JSON Schema dictionary is passed because
  the SDK `response_schema` model conversion rejects `additionalProperties`
  on this model. The response is still parsed and validated with Pydantic.
- Timeout: `LLM_TIMEOUT` seconds converted to SDK milliseconds. Retries are
  disabled (`attempts=1`) so one call stays bounded.
- Response parsing: the adapter reads the response text, accepts one optional
  markdown code fence around the JSON object, parses the JSON and validates it
  with strict Pydantic models.

The bounded evidence payload has only these top-level groups: `resource`,
`route`, `decision`, `findings`, `follow_ups`, `limitations` and `errors`. It
contains the selected route, existing triggered rule IDs and reasons,
actions, priority, score, supporting evidence, validation/variance/ownership/
budget facts, existing follow-ups and known limitations. It does not send the
full graph state, internal graph trace, route metadata or the complete cost
event.

### Structured output validation

`backend/app/models/llm.py` defines the strict output model:

```json
{
  "summary": "Human-readable summary",
  "reasons": ["Explanation of an existing finding"],
  "investigation_summary": "Explanation of existing investigation findings"
}
```

Validation rules:

- required fields: `summary`, `reasons`, `investigation_summary`;
- correct types: strings and a list of strings;
- `summary` and `investigation_summary`: 1 to 1200 characters after trimming;
- `reasons`: 1 to 6 items, each 1 to 500 characters after trimming;
- no unexpected fields (`extra="forbid"`);
- empty, whitespace-only, malformed or structurally invalid output is rejected.

Model output is treated as untrusted data. Validation does not depend on the
prompt alone.

### Status, fallback and metadata

Every run records safe LLM metadata. It appears in `explanation.llm` (with
`content` only on success), in the graph trace summary and logs, and in the
additive audit field `audit.llm` (metadata only, no content). Fields are
`llm_used`, `provider`, `model`, `status`, `fallback_used`,
`validation_status`, `duration_ms` and `error_category`.

| Status | Meaning | `llm_used` | `fallback_used` | `validation_status` |
|---|---|---|---|---|
| `SUCCESS` | Provider returned valid structured output. | `true` | `false` | `PASSED` |
| `DISABLED` | LLM is disabled by configuration. No provider call is made. | `false` | `false` | `NOT_RUN` |
| `SKIPPED` | No valid recommendation exists to explain (rejected input, incomplete or failed workflow). No provider call is made. | `false` | `false` | `NOT_RUN` |
| `UNAVAILABLE` | Timeout, connection error or provider HTTP 5xx. | `false` | `true` | `NOT_RUN` |
| `FAILED` | Missing key/model, unsupported provider, authentication or permission error, rate limit or quota exhaustion, model not found or another provider error. | `false` | `true` | `NOT_RUN` |
| `INVALID_OUTPUT` | Empty response, malformed JSON, missing fields, wrong types, extra fields or length/count limit failure. | `false` | `true` | `FAILED` |

Error categories are safe labels only: `TIMEOUT`, `PROVIDER_UNAVAILABLE`,
`AUTH_ERROR`, `RATE_LIMITED`, `PROVIDER_ERROR`, `MISSING_API_KEY`,
`UNSUPPORTED_PROVIDER`, `MISSING_MODEL`,
`EMPTY_RESPONSE`, `MALFORMED_JSON`, `INVALID_STRUCTURE` and
`UNEXPECTED_ERROR`. `error_category` is a fixed type, not free text. No raw
exception text, API key, authorization header, prompt or full provider
response is stored in metadata, audit, logs or API responses.

Pydantic validators in `backend/app/models/llm.py` enforce metadata and
content consistency: `SUCCESS` requires `llm_used=true`, `fallback_used=false`,
`validation_status=PASSED` and validated content; `DISABLED` and `SKIPPED`
require `llm_used=false`, `fallback_used=false`, `validation_status=NOT_RUN`
and no content; provider failures require `llm_used=false`,
`fallback_used=true`, a safe error category and no content. Unexpected
exception logging records only the exception class name.

Every LLM failure keeps the existing deterministic explanation. The workflow
never fails because the LLM is unavailable. The deterministic audit
`fallback_status` (`NONE`, `INPUT_REJECTED` or `AGENT_FAILURE`) keeps its
existing meaning; LLM fallback is recorded separately in `llm.status`,
`llm.fallback_used`, `llm.validation_status` and `llm.error_category`. Audit
records clearly distinguish successful LLM execution, disabled LLM, skipped
LLM, unavailable LLM, failed LLM and invalid LLM output.

### Frontend presentation

The existing interface now shows the enhancement source:

- **Explanation card**: a status badge for `LLM-enhanced`, `Deterministic
  fallback`, `LLM disabled`, `LLM skipped` (or `Deterministic explanation` when
  no metadata exists). On success it shows the LLM summary, reasons and
  investigation summary above the deterministic explanation. The badge shows
  `LLM-enhanced` only when valid content exists; inconsistent success metadata
  shows the deterministic explanation. The deterministic explanation is always
  shown. Fallback, disabled and skipped states show no LLM text.
- **Workflow console**: a new execution-flow stage, "LLM explanation
  enhancement", shows `COMPLETED` on success, `NOT EXECUTED` when disabled or
  skipped, and `FAILED` with the fallback status and error category on
  provider failure. Inconsistent success metadata without valid content shows
  a failed enhancement with the deterministic explanation preserved.
- **Audit trail**: a new `LLM` column shows the recorded LLM status.

The UI states that the LLM only rewrites the deterministic findings and does
not claim that it made decisions or performed operations.

### Tests and evaluation

All provider calls in the automated tests are mocked. Normal tests do not need
a real API key or internet access, and the autouse test fixture forces
`LLM_ENABLED=false` unless a test overrides it.

New backend tests in `backend/tests/test_llm_explanation.py` cover:

1. Valid LLM explanation with unchanged deterministic fields, route, rules,
   priority, score and evidence.
2. Scenario D with simultaneous recommendations and all three actions kept.
3. Skipped LLM execution for rejected input, domain-agent failure and Decision
   Agent failure. The provider is not called. Valid `NO_ACTION` still calls
   the provider.
4. Provider unavailable, timeout, authentication, permission, rate limit,
   quota exhaustion, model not found and unexpected provider errors.
5. Invalid or malformed model output: empty response, malformed JSON, missing
   fields, extra fields, wrong types, empty reasons, too many reasons and
   overlong text.
6. Disabled LLM, missing key, unsupported provider and missing model
   configuration.
7. Audit metadata, graph trace, workflow store, backward compatibility and
   checks that the API key never leaks into logs, audit, API responses or
   stored workflow data. Metadata validators reject inconsistent combinations.
   Unexpected exceptions never log raw exception messages or fake secrets.
8. Scenario D and other scenarios compared with the Phase 2.2 deterministic
   baseline.

Evaluation table (mocked provider results and the real provider attempt):

| Scenario | Deterministic outcome | LLM role | LLM status | Validation | Fallback | Final result safe? |
|---|---|---|---|---|---|---|
| A normal valid input + mocked LLM success | OWNER_REVIEW, R06, MEDIUM, score 45, `normal_review_path` | Explanation enhancement | `SUCCESS` | `PASSED` | No | Yes |
| D simultaneous recommendations + mocked LLM success | TAGGING_FIX, BUDGET_ESCALATION, INVESTIGATE_SPIKE, R01-R04, HIGH, score 95, `multi_finding_path` | Explanation enhancement | `SUCCESS` | `PASSED` | No | Yes |
| D simultaneous recommendations + provider timeout | Same deterministic outcome as above | Explanation enhancement | `UNAVAILABLE` | `NOT_RUN` | Yes (`TIMEOUT`) | Yes |
| A normal valid input + malformed model output | OWNER_REVIEW, R06, MEDIUM, score 45, `normal_review_path` | Explanation enhancement | `INVALID_OUTPUT` | `FAILED` | Yes (`MALFORMED_JSON`) | Yes |
| E no action + LLM disabled | NO_ACTION, R07, LOW, score 15, `normal_review_path` | Explanation enhancement | `DISABLED` | `NOT_RUN` | No | Yes |
| Invalid input + LLM enabled | INVALID_INPUT, R00, no actions, `input_rejected` | Explanation enhancement skipped | `SKIPPED` | `NOT_RUN` | No | Yes |

"Final result safe? Yes" means the deterministic decision, explanation fields,
route, evidence and audit fields match the Phase 2.2 baseline. A separate
comparison ran all 8 cases (scenarios A-F, invalid input and agent failure) in
four modes (disabled, mocked success, mocked timeout and mocked malformed
JSON): all outputs matched the Phase 2.2 baseline when the additive `llm`
field is excluded.

**Real Gemini API validation (not mocked):** on 2026-12-24 the local key from
the ignored `.env` file (never printed or logged) was loaded into a temporary
validation process. The model list contained 25 Gemini models including
`gemini-3.5-flash-lite`. A minimal explanation request through the production
adapter returned `SUCCESS` / `PASSED` with validated content in 3164.974 ms.
A full `POST /api/scenarios/A_EXPECTED_GROWTH/run` request succeeded with
`OWNER_REVIEW`, priority `MEDIUM`, score `45` and `COMPLETED`. Its first
attempt returned `UNAVAILABLE` / `PROVIDER_UNAVAILABLE` (transient provider
error) and kept the deterministic explanation; the retry returned `SUCCESS` /
`PASSED`. Scenario B returned `SUCCESS` / `PASSED`, and scenario E
(`NO_ACTION`) returned `SUCCESS` / `PASSED`. No API key appeared in responses
or audit data. Free-tier eligibility and project quota are not exposed by the
Gemini API key or the SDK; check the Google AI Studio project usage page for
the configured project. The live run received no quota or rate-limit error,
but one transient provider-unavailable response was observed.

### Validation results (actual)

| Check | Result |
|---|---|
| Backend tests (`cd backend && ./.venv/Scripts/python.exe -m pytest -q`) | 228 passed |
| Frontend tests (`cd frontend && npm test`) | 27 passed |
| Frontend production build (`cd frontend && npm run build`) | Successful (`tsc --noEmit` and `vite build`) |
| Formatting and lint checks | No formatter or linter is configured in the repository, so no lint command exists to run |
| Deterministic baseline comparison | Identical for all 8 cases in all 4 modes (ignoring the additive `llm` field) |
| Real Gemini API validation | Minimal adapter and full scenarios A, B and E returned `SUCCESS` / `PASSED`; one transient `UNAVAILABLE` / `PROVIDER_UNAVAILABLE` preserved the deterministic fallback |
| `git diff --check` | Clean |

### Deployment implications

- No deployment was made in Phase 2.3. The existing Render backend and Vercel
  frontend stay on their previous deployment.
- The backend image installs `google-genai` from `backend/requirements.txt`.
  No extra manual package or sidecar is needed.
- To enable the enhancement on Render, set `LLM_ENABLED=true`,
  `LLM_PROVIDER=gemini`, `LLM_MODEL=gemini-3.5-flash-lite`,
  `LLM_API_KEY=<secret>` and `LLM_TIMEOUT=30` in the Render backend service.
  Keep `LLM_API_KEY` out of Vercel and out of code.
- If the variables are not set, production stays deterministic with
  `llm.status = DISABLED`. If the key or provider fails, production returns the
  deterministic explanation and stays `COMPLETED`.
- Docker Compose does not pass LLM variables to the backend container by
  default; add them to the backend service environment if you want the
  enhancement in Docker. Docker runtime was not re-tested in Phase 2.3 because
  the Docker daemon was unavailable.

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
docker-compose.yml             local Compose setup (backend + frontend)
render.yaml                    Render Blueprint for the backend (Free plan)
backend/
  Dockerfile                   Python 3.12 slim image, uvicorn entry point
  .dockerignore
  app/
    main.py                    FastAPI app, configurable CORS, health, PORT
    config.py                  configurable FinOpsPolicy (thresholds, tags)
    api/routes.py              HTTP endpoints
    agents/                    five domain agents
    models/                    cost event, agent outputs, context, explanation, audit, llm, catalogue
    services/
      context_builder.py       run-scoped WorkflowContext
      workflow_graph.py        LangGraph StateGraph nodes, routes, LLM node, state, trace, guards
      workflow_orchestrator.py public adapters (run_workflow, run_scenario)
      explanation_service.py   grounded explanation
      llm_service.py           bounded Gemini adapter (google-genai), prompt, validation, fallback
      evidence.py              evidence from agent outputs
      audit_service.py         audit record builder
      stores.py                in-memory workflow and audit stores
      sample_data.py           seeded anomalies and scenarios
  tests/                       228 pytest tests (CORS, LangGraph routing and mocked Gemini LLM)
  requirements.txt
frontend/
  Dockerfile                   Node 22 build stage + nginx runtime stage
  .dockerignore
  nginx.conf                   static serving + proxy for /api and /health
  src/
    App.tsx                    shell and data loading
    api.ts                     typed API client, optional VITE_API_BASE_URL
    types.ts                   shared types
    components/                anomaly list, detail, trend, ownership, budget,
                               review result, workflow console, event form,
                               audit trail (shows LLM enhancement status)
  tests/                       workflow console and LLM status tests (Node test runner)
  vite.config.ts               dev proxy to the backend
```

## Configuration

Backend environment variables:

- `PORT` (default `8000`): listening port used when the backend starts with
  `python -m app.main`. Render provides this variable. The Docker image still
  listens on `8000`.
- `AA014_CORS_ORIGINS` (default empty): comma-separated extra browser origins
  allowed to call the API, for example the Vercel frontend origin. Entries are
  trimmed, trailing slashes are removed, wildcard (`*`) entries are ignored,
  and only plain `http` or `https` origins with a hostname are accepted.
  Entries with paths, query strings, fragments or credentials are rejected.
  The local development origins (`http://localhost:5173`,
  `http://127.0.0.1:5173`, `http://localhost:4173`,
  `http://127.0.0.1:4173`) are always allowed.
- `AA014_MEDIUM_VARIANCE_PERCENT` (default `20`)
- `AA014_HIGH_VARIANCE_PERCENT` (default `50`)
- `AA014_MAX_PERIOD_DAYS` (default `31`)
- `AA014_REQUIRED_TAGS` (default `environment,team,cost_center`)
- `LLM_ENABLED` (default `false`): enables the controlled LLM explanation
  enhancement when set to `true`, `1`, `yes` or `on`.
- `LLM_PROVIDER` (default `gemini`): only `gemini` is supported.
- `LLM_MODEL` (default `gemini-3.5-flash-lite`): exact Gemini model ID.
- `LLM_API_KEY` (default empty): secret Gemini API key. Read only from the
  backend process environment. Never set it in the frontend or commit it.
- `LLM_TIMEOUT` (default `30`): request timeout in seconds, above `0` and at
  most `120`.

`.env.example` contains placeholders only. The backend does not read `.env`
files itself; export the variables in the backend process environment.

Frontend environment variables (read at build time unless noted):

- `VITE_API_BASE_URL` (default empty): public backend origin used for every
  API request. When empty, requests use the same-origin path `/api`. Do not
  add `/api` to the value; trailing slashes are removed.
- `AA014_API_TARGET` (default `http://127.0.0.1:8000`): target for the Vite
  development proxy only.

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
9. The controlled LLM is disabled by default and is an explanation
   enhancement only. It cannot change decisions, rules, scores, priorities,
   routes, actions or evidence.
10. The LLM receives only bounded structured evidence, not the whole workflow
    context. Its output is validated strictly and treated as untrusted text.
    Every failure keeps the deterministic explanation.

## Known limitations

- In-memory storage: workflow contexts and audit records are kept in process
  memory only. With Docker Compose they live in the backend container memory;
  on Render they live in the backend instance memory. They are lost on
  restart, redeployment or spin-down (including Render Free plan spin-down),
  and they are not shared between instances. No persistent storage is used.
- No authentication or production-grade access controls. The API is open;
  single local analyst use. A public deployment is not suitable for sensitive
  data.
- Use synthetic demonstration data only. The seeded scenarios and anomalies are
  for demonstration.
- Live cloud billing integration is outside the current scope.
- This application is an MVP, not a production FinOps platform.
- Severity bands and the priority score are configuration and heuristics, not
  financial forecasts.
- The MVP does not model currency conversion, credits, discounts or commitment
  accounting.
- The graph trace and route context are kept in graph state and structured
  logs only. The selected route is also stored in the in-memory audit record's
  additive `route` field. None of this is stored in the workflow store or an
  observability platform.
- The controlled LLM enhancement (Phase 2.3) is optional and disabled by
  default. It only rewrites deterministic findings in clearer language; the
  deterministic explanation is always kept and shown. The LLM cannot change
  decisions, rules, routes, priority, scores, actions or evidence.
- Live Gemini validation succeeded for the minimal adapter request and full
  scenarios A, B and E with `SUCCESS` / `PASSED`. One transient
  `UNAVAILABLE` / `PROVIDER_UNAVAILABLE` response was observed and preserved
  the deterministic fallback. Project-specific free-tier eligibility and quota
  are not exposed by the API key; check Google AI Studio usage limits.
- LLM output validation checks structure, types, required fields, maximum
  lengths and reason count. It does not prove that every sentence matches the
  evidence semantically; the prompt forbids new facts and the deterministic
  fields stay authoritative and unchanged.
- Only Google Gemini through the official `google-genai` SDK with the
  `gemini-3.5-flash-lite` model is supported. The request uses Gemini JSON
  output with a JSON schema and still validates the returned text with strict
  Pydantic models.
- LLM metadata is stored in memory only. Audit records store safe metadata
  but not prompts, raw provider responses or LLM text; the validated LLM text
  is in the workflow context's `explanation.llm` field. No LLM content is
  persisted beyond the in-memory stores.
- The API key stays in the backend process environment. It is never sent to
  the frontend, written to logs, included in audit records or included in
  Repomix output. If no key is configured or the provider fails, the
  deterministic explanation is returned.
- Docker runtime was not re-tested in Phase 2.3 because the Docker daemon was
  unavailable. No deployment was made in Phase 2.3.

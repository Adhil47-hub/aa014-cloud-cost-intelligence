# AA014 Phase 3.1 Gemini Boundary Validation

## Scope

- Repository: `Adhil47-hub/aa014-cloud-cost-intelligence`
- Tested commit: `ed0731c18a5536b15389377516b768c621e18352`
- Validation area: Gemini success and fallback boundary
- Production code changes: none

## Boundary Verified

The deterministic workflow runs before Gemini:

`cost_intake` -> `variance` -> `ownership_tagging` -> `budget_change` -> `finops_decision` -> deterministic route -> `llm_explanation` -> `explanation_audit`

The LLM node builds the deterministic explanation first. Gemini output is attached only to the additive `explanation.llm` field. No edge returns from the LLM node to the decision agent, route selection, rules, score, evidence or priority.

Key code checked:

- `backend/app/services/llm_service.py`: `enhance_explanation`, `_generate_content`, settings and safe error mapping.
- `backend/app/models/llm.py`: strict `LLMExplanationContent`, `LLMExecutionMetadata` and `LLMEnhancement` validation.
- `backend/app/services/workflow_graph.py`: `_build_llm_evidence`, `_llm_is_applicable`, `_llm_explanation_node`, `_explanation_audit_node`, route and graph wiring.
- `backend/app/services/explanation_service.py`: deterministic `build_explanation`.
- `backend/app/services/audit_service.py`: metadata-only `_audit_llm`.
- `backend/tests/test_llm_explanation.py`: existing boundary tests.

## Tests Executed

All Gemini calls were mocked at the existing `_generate_content` boundary. No real provider call or API key was used.

Commands run from `backend/`:

```bash
.venv/Scripts/python.exe -m pytest tests/test_llm_explanation.py -o addopts="" -v --tb=short; echo "PYTEST_EXIT=$?"
.venv/Scripts/python.exe -m pytest -o addopts="" -q; echo "PYTEST_EXIT=$?"
```

Results:

- `tests/test_llm_explanation.py`: 78 passed.
- Complete backend suite: 228 passed.
- Both commands returned exit code 0.

## Deterministic Field Comparison

Existing tests compare a disabled-LLM baseline with Gemini success, provider failure and invalid-output runs.

Verified unchanged fields:

- `status`
- `errors`
- `final_recommendation` including actions, triggered rules, priority, score and evidence
- `route_selection`
- `route_context`
- deterministic explanation fields: `headline`, `narrative`, `rule_reasons`, `evidence`, `limitations`, `guardrails`

Scenario B (`B_UNEXPLAINED_SPIKE`) verified values on success and fallback:

- Action: `INVESTIGATE_SPIKE`
- Triggered rule: `R04_LARGE_UNEXPLAINED_VARIANCE`
- Priority: `HIGH`
- Score: `75`
- Route: `investigation_path`

Scenario D (`D_SIMULTANEOUS_FINDINGS`) verified values on success:

- Actions: `TAGGING_FIX`, `BUDGET_ESCALATION`, `INVESTIGATE_SPIKE`
- Rules: `R01_OWNER_MISSING`, `R02_REQUIRED_TAGS_MISSING`, `R03_BUDGET_THRESHOLD_BREACH`, `R04_LARGE_UNEXPLAINED_VARIANCE`
- Priority: `HIGH`
- Score: `95`
- Evidence count: `9`
- Route: `multi_finding_path`

## Validation and Fallback Checks

Verified:

- Valid JSON is accepted only after parsing and strict Pydantic validation.
- Optional code-fenced JSON is accepted after validation.
- Invalid structure, extra fields, missing fields, empty text, overlong text and wrong types are rejected.
- Provider failure, timeout, connection error, authentication error, rate limit, quota error and configuration errors keep the deterministic explanation.
- On failure, metadata records `llm_used=false`, `fallback_used=true`, safe `error_category` and no content.
- Audit records store safe metadata only, not LLM content, prompts, raw responses or secrets.

## Result

The Gemini success/fallback boundary invariant is established by existing tests and verified on commit `ed0731c18a5536b15389377516b768c621e18352`. No production code was modified and no commit or push was performed during validation.

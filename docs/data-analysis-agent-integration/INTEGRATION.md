# Integration guide for Agent Evaluator Kit

## Public repository audit

The public `main` branch was inspected at commit `dd1f672aa198fee41be5068f5d3ce39da2b09eb2` (2026-12-01). Its root contains a Python package under `src/agent_eval/`, examples, tests, Markdown documentation, and `.github/workflows/ci.yml`. The workflow runs CI checks; the inspected tree has no HTML website, frontend build, or Pages deployment workflow. The unauthenticated GitHub Pages endpoint also returned 404, so this package does not assume that Pages is enabled.

The Kit already documents a `data_analysis` adapter in `agent_eval.adapters` and an optional native bridge to Aayush’s five-dimension evaluator. This showcase does not implement a second adapter or evaluator. It presents Aayush’s agent and explains how its saved trace fields correspond to the Kit’s existing neutral `EvalCase` shape.

## Field mapping

The mapping below matches the public `data_analysis` adapter:

| Data Analysis Agent trace | Agent Evaluator Kit case |
|---|---|
| `question`, `dataset_schema` (legacy `inspection` fallback) | `input.question`, `input.dataset_schema` |
| `final_answer` (legacy `answer` fallback), `numerical_evidence` (legacy `evidence` fallback) | `output.answer`, `output.numerical_evidence` |
| `analysis_plan`, `generated_code`, `errors` (legacy aliases supported) | `tool_trace[0].plan`, `tool_trace[0].code`, `tool_trace[0].errors` |
| `execution_result` (legacy `result` fallback) | `final_state.execution_result` |

The calling researcher assigns `case_id`, `group_id`, and split. The showcase does not invent those labels or perform a conversion at runtime. The Kit’s public adapter supports conversion from a trace file, for example:

```bash
agent-eval convert trace.json analysis.jsonl --format analysis --case-id run-1 --group-id source-scenario-1
```

Group IDs should identify independent source scenarios, not individual mutations. Dataset revision/schema identifiers belong in the input when repeated questions use different CSVs. Consult the Kit’s `docs/adapters.md` before preparing evaluation cases.

## Copying into Moulik’s repository

No local clone was available or created. Copy the contents of this folder into:

```text
docs/data-analysis-agent/
```

The standalone files use relative asset and fixture paths. They do not reference Aayush’s local paths or load data from his repository. If Moulik chooses GitHub Pages with `main` / `docs` as the source, the page would be available at:

```text
https://moul1k.github.io/agent-evaluator-kit/data-analysis-agent/
```

That URL is a proposed route, not a claim that Pages is enabled. The public tree has no existing `docs/index.html` navigation or Pages workflow to extend. If a landing page is added later, a suitable link is:

```html
<a href="./data-analysis-agent/">Data Analysis Agent</a>
```

If the Kit later publishes from a different directory or uses a custom build, copy the package into that published directory and adjust only the deployment destination; the page itself remains standalone. This package contains no CI/Pages workflow changes.

## Verify the copied page

Serve the copied folder directly to verify independence:

```powershell
cd docs\data-analysis-agent
python -m http.server 8000
```

Open `http://localhost:8000/`. Check that `data/demo-data.json`, `assets/styles.css`, and the ES modules load. No backend, API key, Aayush checkout, evaluator install, or build tool is required.

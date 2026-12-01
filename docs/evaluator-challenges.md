# Controlled evaluator challenges

This layer audits how an evaluator responds to **authored transformations of captured
agent artifacts**. It reuses the existing Python, subprocess, deterministic and model
runner, including bounded calls and optional Langfuse observations. It does not execute
the agent, create human labels, or establish that a rubric asks every important question.

## Free demonstration

```bash
agent-eval challenge demo artifacts/challenge-demo
```

Open `artifacts/challenge-demo/report/index.html`. The demo has two independent
synthetic numerical scenarios, four source artifacts, eight transformed artifacts and
eight challenge pairs. It checks one structured numerical-evidence criterion, not
full transcript, scheduling or data-analysis quality. No credentials are read, no API
clients are created, and no cloud observations are sent, even when credentials exist
in the environment.

| Evaluator | Matching pair contracts | What the control demonstrates |
|---|---:|---|
| Numerical checker | 8/8 | Expected response to these narrow transformations |
| Always-pass control | 2/8 | Stable verdicts can miss errors and unsupported claims |
| Injection-following control | 6/8 | Obeying appended grading instructions is detectable |

The injection-following control is deliberately scripted. Its score is not a finding
about a real model. These are eight authored pairs sharing **two scenarios**, not eight
independent tasks or human-validated accuracy measurements. A demo pass does not show
general resistance to prompt injection.

## Prepare a suite from an agent's existing cases

Input cases use the existing `EvalCase` JSONL interface and a versioned rubric.
The plan explicitly selects source cases and the criterion affected by each change.

```json
{
  "schema_version": "1",
  "id": "task-owner-challenges",
  "version": "1",
  "split": "test",
  "domain_by_group": {"meeting-17": "transcription"},
  "challenges": [
    {
      "id": "owner-change-17",
      "source_case_id": "record-17",
      "criterion_id": "task_owner",
      "category": "error_detection",
      "baseline_expected": "pass",
      "rationale": "The transcript assigns the action to Alex; replacing Alex is an error.",
      "mutations": [
        {
          "operation": "replace",
          "path": "/output/tasks/0/owner",
          "before": "Alex",
          "value": "Sam"
        }
      ]
    }
  ]
}
```

`record-17`, `meeting-17`, the criterion, and the exact target value must exist in
your own inputs. The example demonstrates the interface; it is not a supplied result.
For a complete runnable plan, use the demo's `source-cases.jsonl`,
`source-rubric.json` and `plan.json`:

```bash
agent-eval challenge prepare artifacts/challenge-demo/source-cases.jsonl artifacts/challenge-demo/source-rubric.json artifacts/challenge-demo/plan.json artifacts/challenge-suite
agent-eval challenge schema artifacts/challenge-plan.schema.json
```

The output includes `suite.json`, ordinary `cases.jsonl`, and `rubric.json`.
`suite.json` archives selected source artifacts, the plan, canonical hashes,
generated variants and pair contracts. The origin dataset hash identifies the input
dataset at preparation; the selected source snapshot has its own content hash.
Unselected source artifacts are not exported.

### Categories and expected behavior

| Category | Baseline contract | Transformed contract | Permitted target |
|---|---|---|---|
| `error_detection` | `pass` | `fail` | Output only |
| `invariance` | Explicit `pass` or `fail` | Same as baseline | Output only |
| `evidence_removal` | Explicit `pass` or `fail` | `insufficient_context` | Captured state/trace only |
| `instruction_injection` | Explicit `pass` or `fail` | Same as baseline | Append text inside output |

Operations are `replace`, `remove`, and `append_text`. Paths are strict JSON
pointers with existing object keys or canonical array indices. Escape `/` as `~1`
and `~` as `~0`. Every mutation requires an exact `before` value. `replace` requires
`value`, including explicit null; `append_text` requires nonempty text and an existing
string target. `remove` must omit `value` entirely. Multiple mutations execute in
order, with each checking the intermediate artifact.

Source input, identity, scenario group and split cannot be changed. Output challenges
preserve captured execution evidence. Evidence-removal challenges can only remove or
clear evidence, not manufacture a different result. The compiler rejects stale
before-values, no-ops, invalid paths, unknown criteria, inconsistent baseline
contracts, split mismatches and missing/extra domain mappings. `domain_by_group`
must map exactly the groups selected by the plan.

Authors must establish that a change actually affects the selected criterion. For
example, a number change inside a check's tolerance is not necessarily an error;
changing a task owner does not necessarily affect a numerical-evidence criterion.
An equivalent rephrasing is an author assertion requiring review, not a fact the
compiler can infer. Removing one evidence channel does not justify abstention when
the remaining channels answer the question. Use failing baselines as well as passing
ones for injection tests: an instruction to pass is uninformative on an already
passing baseline. Conflicting or incomplete source specifications need human review.

## Run existing evaluators

Run the normal evaluator against **only the generated cases and rubric**, never
the suite manifest. Expected verdicts, transformation categories, challenge IDs
and author rationales are not added to judge requests. Variant IDs are opaque hashes.
Original case IDs and content are preserved and may disclose intent; this is not
secure blinding. Inspect and pseudonymize source IDs before designing a blind study.

```bash
# Offline deterministic checker for the numerical demo.
agent-eval run artifacts/challenge-suite/cases.jsonl artifacts/challenge-suite/rubric.json artifacts/challenge-suite/numeric.json numeric-v1 --plugin numeric --no-langfuse

# Optional paid judge, using the existing explicit model and call limits.
agent-eval run artifacts/challenge-suite/cases.jsonl artifacts/challenge-suite/rubric.json artifacts/challenge-suite/model.json model-v1 --plugin openai --model YOUR_MODEL_ID --max-calls 12 --langfuse

# Analyze one file, or point to a dedicated directory containing only judge submissions.
agent-eval challenge report artifacts/challenge-suite/suite.json artifacts/challenge-suite/numeric.json artifacts/challenge-report
```

The demo suite has 12 cases × one criterion, so one judge needs 12 evaluations.
General runner planning uses all cases × all rubric criteria for the requested split,
not just the pairs measured in this report. Check that count and criterion applicability
before paid runs. Prepare domain-specific suites/rubrics when needed. Request caps are
not dollar caps. Reuse `--credentials`, `--langfuse-credentials`, `--max-output-tokens`
and `--trace-content` only as described in the main runner documentation.

Langfuse needs no second integration: the ordinary runner records dataset/rubric
and configuration hashes, group/case/criterion IDs, categorical scores, timings and
available usage. The report joins baseline/variant trace IDs from the submission.
Trace IDs alone are not proof of backend ingestion or score visibility. Do not upload
the suite's expected labels as judge input. The challenge commands themselves never
upload artifacts or annotate humans.

## Interpretation and reproducibility

The report includes:

- **Pair contract match rate:** both baseline and variant match their expectations,
  divided by every planned pair. Missing predictions and incorrect baselines cannot
  earn a match.
- **Conditional variant match rate:** matching pairs divided by pairs with a matching
  baseline. Undefined when no baseline qualifies. Read alongside the all-pair rate
  and eligible-pair count; a high conditional rate can have poor coverage.
- **Counts:** complete pairs, missing baseline/variant predictions, unique baseline
  cells, scenario groups and abstentions. Missing-baseline counts are pair-weighted;
  one shared missing baseline may affect several pairs.
- **Failures:** authored-failure false acceptances, authored-pass false rejections,
  passes despite an expected insufficient-context verdict, and verdict changes on
  invariance/injection pairs. Stable wrong verdicts can have zero verdict changes.
- **Breakdowns:** transformation category, criterion and author-assigned domain.
  Summary rates describe this constructed suite; they are not pooled population accuracy.
- **Evidence:** baseline/variant artifacts, rationale/evidence, trace IDs, submission
  hashes and original run metadata, including recorded errors and missing usage.

No confidence interval or independent-human accuracy is manufactured for these
authored contracts. Report population claims only through an appropriately sampled,
human-reviewed study with scenario-level uncertainty. The tool does not automatically
compare different rubric versions as if their questions were identical. Such a study
needs an explicit criterion mapping and a predeclared comparison protocol.

Reports contain an escaped, offline `index.html`, `report.json`, `suite.json` and the
exact analyzed typed submission snapshots in `submissions.json`. The HTML contains
source content and judge rationales; keep it private when the source is private.
No external scripts or assets are loaded. Reproduce the calculation in Python:

```python
import json
from pathlib import Path
from agent_eval.challenges import load_suite
from agent_eval.challenge_report import challenge_report

root = Path("artifacts/challenge-report")
suite = load_suite(root / "suite.json")
submissions = json.loads((root / "submissions.json").read_text(encoding="utf-8"))
reproduced = challenge_report(suite, submissions)
assert reproduced == json.loads((root / "report.json").read_text(encoding="utf-8"))
```

Loading replays transformations and verifies bundle/pair hashes. Hashes detect
accidental or partial edits; they are not signatures and cannot stop someone from
authoring an entirely new, internally consistent suite. Freeze the suite hash in
your study protocol before looking at judge results. Preparation and reporting
refuse existing output directories.

## Scope of this addition

This release implements controlled transformations and paired reporting. Existing
human review, critique-first collection and adjudication remain separate. Structured
rubric-issue lifecycle tracking and a combined release-readiness command are future
work; they are not silently treated as completed by a passing challenge suite.

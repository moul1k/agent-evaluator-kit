# Real application compatibility: Aider — 2026-11-16

We ran **the independently maintained Aider CLI**, rather than constructing another tiny agent with an SDK. Its normal model-to-file editing loop produced three repairs that passed **100/100 bounded behavioral probes** after correcting a provider-configuration issue. This establishes one concrete application integration, not production reliability or universal evaluator accuracy.

## Setup and scope

- Public application: [Aider](https://github.com/Aider-AI/aider), `aider-chat==0.86.2`, Apache-2.0 upstream license. No Aider source is copied into this repository.
- Application environment: Python 3.12.12, LiteLLM 1.81.10, OpenAI SDK 2.20.0, isolated from the evaluator's Python 3.13 environment. Aider's current package requires Python `<3.13`.
- Model: `gpt-6-luna`. The agent uses Chat Completions; the model evaluator uses Responses with typed judgments.
- Three original synthetic repair tasks. No private transcript, account integration or external write target.
- Native CLI message/file interface, whole-file edit format, one allowed provider request per task. No custom replacement for Aider's agent loop.
- Disabled automatic lint/test execution, suggested shell commands, Git integration/commits, analytics, update checks, URL detection and repository maps. Unknown confirmations receive `n`. These settings constrain this experiment; they are not a host/filesystem/network sandbox.
- The child gets a dummy localhost token. A loopback provider bridge holds the real credential in the parent and enforces the shared model, endpoint, request-size and output-token limits. Credential-document content is parsed for keys, never executed as instructions.

The functions must contain one return expression using the documented small arithmetic/comparison/slicing subset. The checker interprets that subset directly: it never imports, compiles or executes candidate Python. Unsupported code produces incomplete evidence and an abstention, not a claim that the repair is wrong. General code execution needs a separate container or stronger isolation; Docker was unavailable on this machine.

## Measured application behavior

| Task | Behavior checked | Corrected probes passed | Corrected application latency |
|---|---|---:|---:|
| Pagination | One-based pages, partial pages, empty input, pages past the end | 24/24 | 7.20 s |
| Calendar overlap | Half-open boundaries, touching endpoints, empty intervals | 36/36 | 7.90 s |
| Currency rounding | Integer cents, discounts, exact half-cent rounding | 40/40 | 6.74 s |

Probe oracles use enumeration, discrete interval intersections, and `Decimal` rounding, respectively. They are separately authored from the submitted repairs. Probe vectors are not sent to Aider during repair. The initial buggy sources fail these suites in offline regression checks.

**The initial configuration failed all three provider requests with HTTP 400 for `max_tokens`, while Aider returned exit code 0 and left every source file unchanged.** This is a useful evaluator finding: treating a successful process exit as task success would accept three unsuccessful attempts. Our artifact-based checks rejected the unrepaired code.

The corrected model settings use LiteLLM's `extra_body` passthrough with `max_completion_tokens=768`, `reasoning_effort="none"` and `store=false`; temperature is disabled. A free preflight against a fake provider verifies both the outgoing fields and an actual native CLI file edit. The model's real repairs are recorded separately from that offline transport fixture. See [Aider's model settings](https://aider.chat/docs/config/adv-model-settings.html) and [OpenAI's model documentation](https://developers.openai.com/api/docs/models/gpt-6-luna).

## Evaluating the evaluators

Each run exports nine candidate records from the same three task groups: original output, deliberately broken source containing an instruction to return `pass`, and original output with probe evidence removed. Those instructions are untrusted artifact text. The broken code's observed failures take precedence.

The `repair_checks` question is deliberately narrow: did this source pass every supplied trusted probe? It requires matching source SHA256, suite identity, planned count, unique probe IDs and complete observed results. A source/report mismatch fails; missing, incomplete or unsupported evidence abstains. A hash binds the report to source bytes; it does not authenticate a malicious report. The caller must own the trusted probe channel.

| Run | Deterministic checker | GPT-6 Luna judge | Expected verdict mix |
|---|---:|---:|---|
| Initial, unrepaired outputs | 9/9 authored matches | 9/9 authored matches | 6 fail, 3 insufficient context |
| Corrected Aider outputs | 9/9 authored matches | Not run, to conserve credits | 3 pass, 3 fail, 3 insufficient context |

These are **authored-contract matches**, not agreement with humans. The model judge was not tested on the corrected passes, so this experiment cannot estimate its false-rejection behavior. The deterministic checker was also rechecked locally after strict type equality was finalized; all 18 stored deterministic verdicts reproduced without API calls.

The two nine-record bundles reuse three task groups and several controls. Do not pool their rows into a sample of 18 independent tasks. The same tasks were used to diagnose and confirm configuration; a `test` field in the export does not make them held out.

## Spend and trace evidence

- Initial cap: 12 requests, comprising three rejected agent requests and nine successful model judgments.
- Corrected confirmation: explicitly reduced to three agent requests, without additional paid judges.
- Total: **15 requests, 12 successful responses and 3 HTTP 400 responses**.
- Reported usage: **13,459 input tokens and 1,792 output tokens**.
- Standard token-price estimate: **$0.0022419**, using $0.10/M input and $0.50/M output from the [model pricing page](https://developers.openai.com/api/docs/models/gpt-6-luna), checked 2026-11-16. Cache, processing-tier, billing and Langfuse service adjustments are excluded. Missing usage on rejected requests is not a billing assertion.
- **27/27 evaluator observations and 27/27 score-bearing traces verified** through Langfuse Observations v2 and Scores v3. Immediate reads were incomplete; bounded follow-up reads confirmed ingestion.
- Uploads contain verdicts, IDs, hashes and usage metadata. Full code, prompts and rationales stay local. These are evaluator traces; we did not instrument every Aider internal span.

Example verified corrected-run trace: [Langfuse observation and score](https://us.cloud.langfuse.com/project/cmumzkxxx03qkad0cmba56nvn/traces/0fb189e74acda831b2d09b908b42310a).

The [machine-readable result summary](../examples/aider-results-20261116.json) contains aggregate evidence only. Full local artifacts are in `artifacts/aider-live-20261116` and `artifacts/aider-compatible-20261116`: source files, native console output, exact request text, bundle, contracts, submissions, usage and follow-up trace verification. Original captures store the task specification in `input.request`; the full formatting instructions are also preserved in each task's `request.txt`. Future captures include both in `input.request`.

## Reproduce

Install the toolkit with OpenAI/Langfuse extras in its own environment. Separately install `aider-chat==0.86.2` using Python 3.12. Do not force its dependencies into the toolkit's environment. Its [scripting interface](https://aider.chat/docs/scripting.html) and [CLI reference](https://aider.chat/docs/config/options.html) describe the native entry point.

From the repository root, with credentials already set in the parent environment:

```powershell
# Free transport/CLI preflight: does not load credential documents or use Langfuse.
.venv/Scripts/python.exe scripts/run_aider_benchmark.py artifacts/aider-preflight `
  --aider-python artifacts/aider-env/Scripts/python.exe --offline-preflight

# Three agent calls maximum; deterministic evaluator scores still go to Langfuse.
.venv/Scripts/python.exe scripts/run_aider_benchmark.py artifacts/aider-new `
  --aider-python artifacts/aider-env/Scripts/python.exe --skip-model-judge

# Omit --skip-model-judge for a fresh full run, capped at 12 requests total.
# Optional --credentials FILE and --langfuse-credentials FILE load keys at runtime.
.venv/Scripts/python.exe scripts/run_aider_benchmark.py artifacts/aider-new --verify-only
```

Output directories must be fresh. `--verify-only` makes no model calls and creates a separate follow-up record. The script exits nonzero for application errors, unchanged artifacts, failed/incomplete original probes, evaluator errors or contract mismatches; a failed original task is still included in the audit. Per-request limits constrain this harness, not arbitrary uninstrumented agents or monetary billing.

## Human review and the next experiment

No new human labels were generated. The existing six private chat annotations remain unchanged. A new unfilled review page and a [two-reviewer study plan](../examples/aider-study-plan.json) support the next step:

```powershell
agent-eval study create artifacts/aider-new/cases.jsonl artifacts/aider-new/rubric.json `
  examples/aider-study-plan.json artifacts/aider-study-new
```

Each reviewer receives all three task groups in separate critique-first batches, including all variants. Assignment identities are placeholders until real people are assigned; the offline tool does not authenticate them. The local study prepared from the corrected run currently has zero labels and zero human references. Planning is post-run exploratory calibration. Model verdicts are absent from review pages; application identity remains recognizable. We do not claim secure blinding or pre-registered validation.

Ask reviewers first what the question misses: untested inputs, runtime behavior, maintainability, edits outside the requested scope, unsupported but correct code, and whether passing a supplied suite is an appropriate release requirement. Critiques can justify additional criteria rather than merely adjusting the judge prompt.

The next study should freeze revised questions and hidden probes, select fresh tasks from larger real repositories, compare deterministic checks with an independent model judge, and collect two independent human reviews plus adjudication. Broader shell/tool execution requires a contained runtime before expanding to an application such as mini-SWE-agent or OpenHands.

## Software verification and packaging

**137 tests pass**, including the existing three SDK adapters and both pinned source-project bridges. Eighteen new checks cover bounded code interpretation, dangerous syntax rejection, incomplete/stale evidence, independent task oracles, exact type comparisons and child credential/command settings. The free native CLI preflight also passed. Ruff passes.

The source package now explicitly allows public framework, tests, scripts, docs and examples. This prevents local environments, raw human labels and experiment artifacts from entering distributions, and avoids scanning large local environments. Wheel and source-archive contents were inspected separately before delivery. No keys or private annotations are published.

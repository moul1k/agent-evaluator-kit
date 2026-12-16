# Evaluating a change to agent instructions

Use this workflow when a structured task has a known correct JSON output and a scoped judge.
Each run proposes at most one edit to a section of a single UTF-8 Markdown file. The operator
chooses the file and reviews the resulting diff. A separate command applies the edit.

## Try it locally

From a source checkout with the kit installed, run the offline example.

```bash
python examples/skill-loop/demo.py artifacts/skill-demo
```

The example copies [SKILL.md](../examples/skill-loop/SKILL.md) into the new directory.
The [worker](../examples/skill-loop/worker.py) reads that file on every invocation.
It can interpret three counting policies. Its proposer selects the policy that makes
the fewest errors on development examples. Repeated completions for the same job
explain why counting events overstates the number of jobs.

| Synthetic checks | Original | Proposed |
| --- | ---: | ---: |
| Development | 2/4 | 4/4 |
| Held-out test | 3/5 | 5/5 |

The numerical judge passed all three authored controls. Each of the nine tasks is
synthetic. Repeating trials measures consistency on those tasks. These results do
not establish model quality or human agreement.

Read `artifacts/skill-demo/run/report.md`, `proposal.json`, `candidate.md` and `change.diff`.
After review, you can exercise both operations on the demo copy.

```bash
agent-eval improve apply artifacts/skill-demo/SKILL.md artifacts/skill-demo/run
agent-eval improve rollback artifacts/skill-demo/SKILL.md artifacts/skill-demo/run
```

Apply requires a `review` decision, the original target path, matching file hashes and
a candidate reproducible from the saved proposal. Rollback requires the applied file
to still match the candidate. Both replace the file atomically and check for intervening
edits. Use trusted local artifacts and a single writer. Hashes detect accidental
changes but cannot authenticate a rewritten run directory.

## Connect an agent

1. Select one instruction file such as `AGENTS.md`, `SKILL.md` or a prompt document.
   Keep front matter and fixed policies outside the two unique markers.

```markdown
<!-- agent-eval:start -->
Count each completed event once.
<!-- agent-eval:end -->
```

2. Adapt the [example plan](../examples/skill-loop/plan.json). Use
   `agent-eval improve schema` to print the JSON schema. Supply one criterion,
   discovery controls with known positive and negative verdicts, and separate
   development and test groups. Each task contains an input, expected output and
   optional independently supplied final state for the judge. Keep related examples
   together. Group IDs and identical input hashes cannot cross splits.
3. Register trusted commands as JSON argument arrays. Use absolute script paths
   because agent and proposer processes run in fresh temporary directories.
   This PowerShell example runs the local adapters directly.

```powershell
$worker = ConvertTo-Json -InputObject @((Get-Command python).Source, (Resolve-Path examples/skill-loop/worker.py).Path) -Compress
agent-eval improve run examples/skill-loop/plan.json examples/skill-loop/SKILL.md artifacts/experiment-01 --agent-command $worker --proposer-command $worker --no-langfuse
```

The agent reads one JSON object from stdin with `input` and `instruction_file`.
It loads the file from its working directory, executes the task, and returns one
JSON object with `output`, `loaded_sha256` of the exact file bytes, and optional
`tool_trace`. The digest confirms the adapter acknowledged the file. Behavioral
tests check whether the agent followed it. For a larger agent, use a wrapper that
loads the staged file into its runtime and resets any state between calls.

The proposer receives `document`, `editable`, `criterion`, and development `examples`
including input, actual and expected output, pass flag, tool trace and rationale.
It returns `hypothesis` and `instructions` for the marked section. No paths, shell
commands or changes to the rubric are accepted as output fields. Inspect proposed
instructions for copied data, overly specific rules or unintended permissions.

Use `--judge-command` to supply the kit's existing [subprocess judge](../README.md#any-languagemodel-via-subprocess)
for a different criterion. The default numerical judge reads `output.numerical_evidence`
and `final_state.execution_result`. The separate exact JSON check compares the entire
output to `expected_output`, ignoring object key order. Extra keys, different numeric
representations or alternative wordings can cause a disagreement. Choose tasks with a
canonical answer. For ambiguous answers, use [independent review](study-runner.md).

Agent and proposer commands inherit a minimal environment with system paths and temp
settings. The existing subprocess judge inherits the caller's environment. These are
trusted programs with normal host access. Temporary directories isolate working files
only. Use an external sandbox for untrusted code or agents with side effects.
Run artifacts contain the complete plan, examples and document. Keep private runs local.

## Optional model and tracing

Install the optional dependencies and set `OPENAI_API_KEY` in the environment.
Supply a model available to the account. This example uses a model for the agent
and proposer and the offline numerical judge.

```bash
pip install -e ".[openai,langfuse]"
agent-eval improve run examples/skill-loop/plan.json examples/skill-loop/SKILL.md artifacts/model-01 --model gpt-6-luna --max-calls 40 --no-langfuse
```

A supplied agent or proposer command overrides the model for that role. The model
agent receives the full Markdown as instructions and the task as input. The model
proposer receives the full document and development feedback. The built-in adapter
uses the Responses API without tools, with storage disabled, no automatic retries,
and a maximum of 800 output tokens per call. This example allows up to 19 model
requests in one trial. The overall call bound includes local agent, proposer and
judge invocations. Its formula is `controls + 4 × tasks × trials + 1`. It cannot cap
provider charges or requests made inside external commands. Use `--timeout` for
individual adapter calls and `--trials` for 1 to 10 repeats.

With Langfuse credentials configured, tracing follows the kit default. Use
`--langfuse` to require credentials or `--no-langfuse` for local logging. The loop
records instruction hashes, identifiers, phases, verdicts and a decision. Keep IDs
non-sensitive. Inspect `trace-verification.json` for the backend lookup. A verified
trace establishes observation ingestion. The lookup does not verify every score.

## Decision and review

- **blocked** means a control failed, a judgment was missing, the judge disagreed
  with the exact reference, the adapter failed or the file check failed. Inspect
  `audit.json`, `decision.json` and any generated review pages before changing instructions.
- **no_change** means all development attempts passed. No proposal or test run follows.
- **reject** means a split had no fixes or any previously passing attempt failed.
  A development rejection keeps the test tasks out of execution.
- **review** means both splits improved with zero observed regressions. Review is a
  recommendation based on these examples. It does not automatically deploy the edit.

The CLI exits nonzero for blocked or rejected runs and recorded tracing errors.
Each evaluated batch saves the captured cases, judge submission and an HTML review
page without judge predictions. Share only the review page with annotators.
Use fresh test groups after inspecting held-out failures. Keeping a different
output directory preserves history but does not make reused test cases independent.

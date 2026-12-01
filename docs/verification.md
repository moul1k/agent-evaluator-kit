# Verification record

## Controlled evaluator challenges — 2026-12-01

**183 software tests pass**, including 46 new challenge checks, both pinned upstream
grading-engine bridges, and all three optional actual-SDK offline checks. Ruff passes;
the five new Python files also pass the formatter check. These are software checks,
not 183 independent agent tasks or measurements of judge accuracy.

The new `agent-eval challenge` commands prepare frozen transformations, export the
plan schema, run an API-free demonstration and report paired evaluator behavior.
Coverage includes exact applicability preconditions, protected inputs/evidence,
JSON-pointer arrays/escaping, schema validation, group/split preservation, tamper
detection/replay, provenance rejection, missing predictions, conditional denominators,
trace metadata, HTML escaping, and reproduction from saved snapshots. An existing
scheduling plugin also rejects a controlled shared-attendee overlap.

The two-scenario numerical demonstration has four baseline artifacts, eight variants
and eight pair contracts. Numerical checking matches **8/8**, always-pass **2/8**, and
the scripted instruction-following control **6/8**. The latter exposes two injected
false acceptances. These are authored transformation contracts, **zero human
references**, and no finding about any actual model's prompt-injection resistance.
See [method and usage](evaluator-challenges.md) and the
[aggregate result snapshot](../examples/challenge-results-20261201.json).

Wheel and source distributions built successfully. Their contents were checked for
the new modules/documentation/tests and excluded local artifacts/environments. The
wheel was installed into a separate local target with no dependency downloads; an
isolated Python invocation imported that installed copy and reproduced 8/8, 2/8 and
6/8. Dependencies came from the existing environment, so this is not a fresh-machine
dependency-resolution test.

No credentials were loaded, model calls made, human labels created, or Langfuse
observations uploaded. Normal judge runs retain the existing Langfuse support; the new
report joins available trace IDs and preserves usage/errors/timings. Tests use an
offline tracer double. The local final demonstration is under ignored
`artifacts/challenge-demo-final-20261201`; its report is `report/index.html`.
The all-checks JUnit record is
`artifacts/challenges-verification-20261201-all.xml`.

The first expanded run could not verify the two upstream Git commits because the
Windows execution identity differed from the checkout owner. The rerun used
process-scoped trust for those two exact local paths, kept the pinned-commit checks,
and passed all 183 tests. No global Git trust setting or upstream code was changed.
CI now includes the offline challenge demo; a remote CI pass for these changes has
not been observed. Structured rubric-issue lifecycle tracking and a combined
release-readiness command remain future work, as does independent human validation.

## Independent application integration — 2026-11-16

**137 software tests pass**, including native source bridges and SDK integrations. The unmodified Aider 0.86.2 CLI repaired three constrained synthetic functions and passed 100/100 expression probes after provider configuration was corrected. The initial three HTTP 400 failures are retained: Aider exited 0 without changing source, demonstrating why artifact checks are necessary.

The initial deterministic/model judges each matched 9/9 authored expectations; the corrected deterministic-only run matched 9/9. No human labels were created. All 27 evaluator observations and score-bearing traces were verified in Langfuse. Total 15 provider requests; reported 13,459 input and 1,792 output tokens. Package builds now use a public-file allowlist and distributions were inspected for excluded local artifacts. See [results, costs, reproduction and scope limits](aider-application-2026-11-16.md).

## External SDK interoperability — 2026-11-11

**119 software tests passed** in the isolated interop environment, including pinned original-project engine checks, actual SDK result types, and an offline native smolagents tool loop. Package wheel/source builds succeeded. The existing six human chat annotations remain unchanged.

Five successful live agent executions across three external runtimes produced 15 candidates (original/corrupted/missing state). Both deterministic and model evaluators matched all 15 narrow expectations. All 30 evaluator observations and score-bearing traces were verified in Langfuse. Earlier smolagents failures are retained and documented, not omitted from the attempt history. See [full results and limitations](agent-interop-2026-11-11.md).

## AI-assisted annotation pilot — 2026-11-11

**95 software tests passed**, including origin-label safeguards and preflight call-cap checks. The live pilot produced 12 AI judge annotations on six synthetic candidates, 12/12 authored matches, 6/6 repeated verdict agreements and 12 verified Langfuse observations with categorical scores. These are not human annotations; the study still has zero human references. See [pilot results](ai-annotation-pilot-2026-11-11.md).

## Study runner update — 2026-11-11

- **92 tests passed**, including both pinned native-engine integration checks. Without upstream checkouts, the two native checks skip explicitly.
- Frozen planning, group-balanced sampling, scoped review pages, partial/revised imports, byte-preserving archives, reviewer checks, critique progress, disagreement/adjudication and per-domain reports are covered.
- Tested a three-reviewer protocol: two votes do not prematurely create a reference.
- API-free CLI smoke: created six review batches, ran/imported a numerical judge for one domain, and generated a report with zero human references in all domains. No human labels were fabricated.
- Browser-checked the offline page: an empty initial critique blocks rubric reveal; adding an initial critique reveals criteria; a selected verdict without rationale blocks export. The browser test was not exported/imported as a human annotation.
- No paid model calls or new credential use were required for this update. Existing Langfuse-enabled judge runs remain compatible with the domain exports.
- See [study runner guide](study-runner.md) for commands, provenance normalization, privacy and offline identity limitations.

## Follow-up integration verification

The three-project harmony audit subsequently passed **65 tests**, including actual execution of both pinned native grading engines. See [capability matrix and integration checks](three-project-integration.md). Model calls were not needed for this native-engine audit. A separate CI job now checks the bridges against pinned checkouts; local success is not a claim of remote CI completion.

The later plug-and-play update supersedes the initial tracing limitation below: **6/6 live GPT-6 Luna observations and 6/6 categorical scores were retrieved using supported APIs**. See [live smoke results](live-smoke-2026-11-04.md). The updated local test suite passes **56 tests**. New integration APIs cover callable capture, configurable log mappings, hybrid routing, runtime credential loading, usage, request limits and telemetry-failure isolation. The initial record is retained below for provenance.

Environment: Windows, Python 3.13.7, isolated project virtual environment. Exact installed dependency snapshot: `requirements-tested.txt` (Windows verification snapshot, not a universal lockfile).

## Completed

- Editable installation of package with dev/OpenAI/Langfuse extras succeeded.
- Ruff checks passed.
- **35 tests passed**; JUnit saved locally under ignored artifacts/.
- Wheel and source distribution built successfully using hatchling.
- Installed `agent-eval` CLI help, demo, prepare and authored-audit commands exercised.
- Six original synthetic cases: structured numerical checker 6/6 authored matches, zero false acceptances; always-pass control 3/6 matches, three false acceptances.
- Negative-control audit gate exited **1**, as expected.
- Mocked Langfuse client tests confirmed observation metadata, categorical scoring, content omission and flush behavior.
- Mocked OpenAI structured-response adapter tests passed. **No paid model calls made for this extraction.**
- Scheduling plugin tests cover adjacent intervals, actual overlaps, independent attendees, blocked periods, fixed days, earliest starts, deadline days, missing/duplicate/unknown assignments and malformed times.

## Live tracing status — verification blocked by rate limiting

Using the owner's existing credentials, a synthetic metadata-only demo authenticated and generated 12 local Langfuse trace IDs with no recorded SDK scoring errors. SDK flush returned. However, backend trace retrieval returned **HTTP 429** for the requested IDs. Further verification was stopped. **Backend ingestion and score visibility are NOT confirmed.** The SDK can suppress exporter failures, so local IDs alone do not establish successful delivery.

First attempted trace ID: `32b1076e401d37163d94633589b375ba`. The full attempt and bounded ingestion-check reports remain in ignored `artifacts/cloud-smoke/`. No transcript content or model rationales were sent by the configured tracer.

Recheck the Langfuse project's usage/rate limits and dashboard before claiming hosted trace delivery. After access recovers, run a new synthetic `agent-eval demo artifacts/recheck --langfuse` and verify its trace IDs and categorical scores. No repeated background retries are scheduled.

## Not claimed

- Remote CI success is not inferred from local tests; inspect GitHub Actions separately.
- No real-agent executions or new cross-domain model-accuracy study were run here.
- No independent human labels collected.
- No full parity with the upstream domain engines, resolved-correction engine, or universal cost accounting.
- Collaborator code redistribution permission remains outstanding; source attribution documents the original-implementation/adapter boundary.

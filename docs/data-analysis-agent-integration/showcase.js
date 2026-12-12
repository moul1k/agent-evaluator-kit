const DIMENSIONS = [
  ["numerical_correctness", "Numerical correctness", "Do the answer’s numbers match the recorded result?"],
  ["data_grounding", "Data grounding", "Are claims tied to columns and values in the dataset?"],
  ["method_correctness", "Method correctness", "Does the analysis method fit the question?"],
  ["completeness", "Completeness", "Does the answer cover what the question asked?"],
  ["hallucination_free", "Hallucination-free", "Does the answer avoid unsupported claims?"],
];

const $ = (selector, root = document) => root.querySelector(selector);
const esc = (value) => String(value ?? "").replace(/[&<>"']/g, (char) => ({
  "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;",
})[char]);
const humanize = (value) => String(value ?? "").replaceAll("_", " ").replace(/\b\w/g, (char) => char.toUpperCase());
const score = (value) => Number.isFinite(Number(value)) ? Number(value).toFixed(2) : "—";
const percent = (value) => `${Math.round(Number(value ?? 0) * 100)}%`;
const pretty = (value) => JSON.stringify(value, null, 2);

function resultTable(result) {
  if (!result || typeof result !== "object") {
    return `<p class="empty-note">No structured result was recorded.</p>`;
  }
  const rows = Object.entries(result);
  const nested = rows.some(([, value]) => value && typeof value === "object" && !Array.isArray(value));
  if (!rows.length) return `<p class="empty-note">The recorded result is empty.</p>`;
  if (!nested) {
    return `<div class="table-scroll"><table class="result-table"><thead><tr><th scope="col">Group / metric</th><th scope="col">Recorded value</th></tr></thead><tbody>${rows.map(([key, value]) => `<tr><th scope="row">${esc(key)}</th><td>${esc(value)}</td></tr>`).join("")}</tbody></table></div>`;
  }
  const columns = [...new Set(rows.flatMap(([, value]) => value && typeof value === "object" ? Object.keys(value) : ["value"]))];
  return `<div class="table-scroll"><table class="result-table"><thead><tr><th scope="col">Group</th>${columns.map((key) => `<th scope="col">${esc(key)}</th>`).join("")}</tr></thead><tbody>${rows.map(([key, value]) => `<tr><th scope="row">${esc(key)}</th>${columns.map((column) => `<td>${esc(value && typeof value === "object" ? value[column] ?? "—" : column === "value" ? value : "—")}</td>`).join("")}</tr>`).join("")}</tbody></table></div>`;
}

function pointerPath(parts) {
  return parts.length ? `/${parts.map((part) => String(part).replace(/~/g, "~0").replace(/\//g, "~1")).join("/")}` : "";
}

function traceTree(value, parts = [], depth = 0) {
  const pointer = pointerPath(parts);
  if (value && typeof value === "object") {
    const entries = Array.isArray(value) ? value.map((item, index) => [String(index), item]) : Object.entries(value);
    if (!entries.length) return `<div class="trace-leaf"><code>${Array.isArray(value) ? "[]" : "{}"}</code><button type="button" data-pointer="${esc(pointer)}" aria-label="Resolve ${esc(pointer || "root")}">Inspect path</button></div>`;
    return `<details class="trace-node" ${depth === 0 ? "open" : ""}><summary><span>${esc(parts.at(-1) ?? "execution_result")}</span><small>${Array.isArray(value) ? `Array · ${entries.length}` : `Object · ${entries.length}`}</small><button type="button" data-pointer="${esc(pointer)}" aria-label="Resolve ${esc(pointer || "root")}">Inspect</button></summary><div class="trace-children">${entries.map(([key, child]) => traceTree(child, [...parts, key], depth + 1)).join("")}</div></details>`;
  }
  const text = value === null ? "null" : typeof value === "string" ? JSON.stringify(value) : String(value);
  return `<div class="trace-leaf"><span><code>${esc(parts.at(-1) ?? "value")}</code><b>${esc(text)}</b></span><button type="button" data-pointer="${esc(pointer)}">Inspect path</button></div>`;
}

function resolvePointer(value, pointer) {
  if (pointer === "") return { ok: true, value };
  if (typeof pointer !== "string" || !pointer.startsWith("/")) return { ok: false, error: "A JSON Pointer must be empty or start with /." };
  const tokens = pointer.slice(1).split("/");
  if (tokens.some((token) => /~(?![01])/.test(token))) return { ok: false, error: "Invalid JSON Pointer escape; use ~0 for ~ and ~1 for /." };
  let current = value;
  for (const raw of tokens) {
    const token = raw.replace(/~1/g, "/").replace(/~0/g, "~");
    if (Array.isArray(current)) {
      if (!/^(0|[1-9]\d*)$/.test(token) || Number(token) >= current.length) return { ok: false, error: `No array item at ${token}.` };
      current = current[Number(token)];
    } else if (current && typeof current === "object" && Object.hasOwn(current, token)) {
      current = current[token];
    } else {
      return { ok: false, error: `No value exists at ${pointer}.` };
    }
  }
  return { ok: true, value: current };
}

function dimensionRows(example) {
  const evaluation = example.evaluation;
  return DIMENSIONS.map(([key, label, note]) => {
    const value = evaluation.scores?.[key];
    const detail = evaluation.detail?.[key] ?? {};
    const explanation = detail.explanation ?? evaluation.explanations?.[key] ?? note;
    const issues = detail.issues ?? [];
    return `<article class="dimension-row"><div class="dimension-copy"><div><h3>${esc(label)}</h3><p>${esc(explanation)}</p>${issues.length ? `<ul>${issues.map((issue) => `<li>${esc(issue)}</li>`).join("")}</ul>` : ""}</div><span class="dimension-score">${score(value)}</span></div><div class="score-track" aria-label="${esc(label)} score ${score(value)}"><span style="width:${Math.max(0, Math.min(100, Number(value ?? 0) * 100))}%"></span></div></article>`;
  }).join("");
}

function benchmarkSection(bundle, mode, filter) {
  const current = bundle.benchmark.current_run;
  const historical = bundle.benchmark.historical_checked_in_baseline;
  const run = mode === "historical" ? historical : current;
  const summary = run.summary;
  const cases = run.cases ?? [];
  const missed = cases.filter((item) => item.expected_pass === false && item.evaluator_pass === true);
  const visible = filter === "missed" ? missed : cases;
  const dimensionBars = DIMENSIONS.map(([key, label]) => {
    const metrics = summary.per_dimension?.[key];
    const value = metrics?.accuracy ?? 0;
    return `<div class="benchmark-dimension"><span>${esc(label)}</span><strong>${percent(value)}</strong><div class="score-track"><span style="width:${Math.max(0, Math.min(100, value * 100))}%"></span></div><small>${metrics?.tp ?? 0} detected · ${metrics?.fn ?? 0} missed</small></div>`;
  }).join("");
  const caseRows = visible.map((item) => `<article class="benchmark-case ${item.expected_pass === false && item.evaluator_pass === true ? "is-missed" : ""}"><div><strong>${esc(humanize(item.case_id.replace(/^case_[A-Z]_/, "")))}</strong><small>${esc(item.case_id)}</small></div><p>${esc(item.question ?? item.description ?? "Constructed benchmark case")}</p><span class="verdict-chip ${item.expected_pass ? "is-pass" : "is-fail"}">Expected ${item.expected_pass ? "pass" : "fail"}</span><span class="verdict-chip ${item.evaluator_pass ? "is-pass" : "is-fail"}">Evaluator ${item.evaluator_pass ? "pass" : "fail"}</span><span class="case-score">${score(item.evaluator_overall_score)}</span></article>`).join("");
  return `<section class="showcase-section benchmark-section" id="benchmarks"><div class="section-heading"><div><p class="eyebrow">Measured, not assumed</p><h2>Benchmark results</h2><p>The current run and preserved historical baseline are reported separately. These are constructed, rule-labeled cases, not a broad reliability estimate.</p></div><div class="benchmark-switch" role="group" aria-label="Select benchmark run"><button type="button" data-benchmark-mode="current" aria-pressed="${mode === "current"}">Current run</button><button type="button" data-benchmark-mode="historical" aria-pressed="${mode === "historical"}">Historical baseline</button></div></div>
    <div class="benchmark-summary-grid"><div><span>Dimension accuracy</span><strong>${percent(summary.dimension_confusion.accuracy)}</strong><small>${summary.n_dimension_comparisons} case–dimension checks · TP ${summary.dimension_confusion.tp} / FP ${summary.dimension_confusion.fp} / TN ${summary.dimension_confusion.tn} / FN ${summary.dimension_confusion.fn}</small></div><div class="benchmark-critical"><span>Case-level agreement</span><strong>${summary.pass_level.correct_verdicts}<i>/${summary.pass_level.total}</i></strong><small>Expected overall pass/fail labels matched</small></div><div><span>Expected score ranges</span><strong>${summary.expected_range_agreement.matches}<i>/${summary.expected_range_agreement.total}</i></strong><small>${percent(summary.expected_range_agreement.rate)} within authored ranges</small></div><div class="benchmark-critical"><span>Expected failures passed</span><strong>${missed.length}</strong><small>Failure label; evaluator returned pass</small></div></div>
    <div class="benchmark-detail-grid"><div class="benchmark-dimensions"><h3>Dimension-level detection</h3>${dimensionBars}</div><div class="benchmark-cases"><div class="case-filter"><h3>Case ledger</h3><button type="button" data-benchmark-filter="all" aria-pressed="${filter === "all"}">All ${cases.length}</button><button type="button" data-benchmark-filter="missed" aria-pressed="${filter === "missed"}">Missed failures ${missed.length}</button></div>${caseRows || `<p class="empty-note">No cases match this filter.</p>`}</div></div>
    <p class="benchmark-caveat">Current run: ${summary.n_cases} authored cases based on two source traces. Dimension accuracy and case-level PASS agreement are different measures. Four expected failures pass the existing overall policy in both the current run and the historical baseline.</p></section>`;
}

export function renderDataAnalysisAgent(root, bundle, { context = "standalone" } = {}) {
  const examples = bundle.demo_examples ?? [];
  if (!examples.length) throw new Error("The saved bundle contains no Data Analysis Agent examples.");
  let selectedId = examples.some((item) => item.id === "correct-highest-accuracy") ? "correct-highest-accuracy" : examples[0].id;
  let benchmarkMode = "current";
  let benchmarkFilter = "all";
  const isKit = context === "agent-evaluator-kit";
  const dataset = bundle.dataset;
  const current = bundle.benchmark.current_run;
  const summary = current.summary;
  const columns = dataset.columns ?? [];
  const numericSummary = dataset.schema?.numeric_summary ?? {};

  const render = () => {
    const example = examples.find((item) => item.id === selectedId) ?? examples[0];
    const trace = example.trace;
    const evaluation = example.evaluation;
    const result = trace.execution_result ?? trace.result;
    const answer = trace.final_answer ?? trace.answer ?? "No answer was recorded.";
    const code = trace.generated_code ?? trace.code_used ?? "";
    const topStats = [
      ["CSV rows", dataset.row_count], ["Columns", columns.length], ["Saved agent examples", examples.length],
      ["Benchmark cases", summary.n_cases], ["Current dimension accuracy", percent(summary.dimension_confusion.accuracy)],
    ].map(([label, value]) => `<div class="hero-stat"><span>${esc(label)}</span><strong>${esc(value)}</strong></div>`).join("");
    const schemaChips = columns.map((column) => `<span class="schema-chip">${esc(column)}<small>${esc(dataset.schema?.dtypes?.[column] ?? "")}</small></span>`).join("");
    const aggregates = Object.entries(numericSummary).map(([key, value]) => `<div class="dataset-aggregate"><span>Mean ${esc(key)}</span><strong>${esc(Number(value.mean).toFixed(key === "latency_ms" ? 1 : 4))}</strong><small>Min ${esc(value.min)} · max ${esc(value.max)} · n=${esc(value.count)}</small></div>`).join("");
    const exampleOptions = examples.map((item) => `<option value="${esc(item.id)}" ${item.id === example.id ? "selected" : ""}>${esc(item.title)}</option>`).join("");
    const mutation = example.mutation?.type && example.mutation.type !== "none";
    const claims = trace.claims ?? [];
    const checks = [
      ["Trace structure", evaluation.trace_validation?.status], ["Dataset identity", evaluation.dataset_verification?.status],
      ["Evidence support", evaluation.evidence_support?.status], ["Calculation", evaluation.calculation_verification?.status],
    ].map(([label, status]) => `<div class="verification-item"><span>${esc(label)}</span><b class="status-label ${esc(status ?? "unverifiable")}">${esc(humanize(status ?? "unverifiable"))}</b></div>`).join("");

    root.innerHTML = `<div class="showcase-page">
      <section class="hero-section" id="overview"><div class="hero-copy"><p class="eyebrow">Data Analysis Agent <span class="static-pill"><i></i> Saved run · no live Python</span></p><h1>Ask a question about a CSV. Inspect the answer all the way back to its evidence.</h1><p class="hero-lead">A Python agent turns a dataset and a natural-language question into a pandas analysis, a recorded result, and a trace that can be evaluated dimension by dimension.</p><div class="hero-actions"><a class="primary-action" href="#experiments">Explore a saved experiment <span aria-hidden="true">↘</span></a><a class="quiet-action" href="#architecture">Follow the workflow</a></div><p class="hero-integrity">This page is a static showcase of precomputed Python outputs. It does not accept a CSV or run new questions in the browser.</p></div><div class="hero-visual" aria-label="Illustration of a CSV question, pandas code, saved result, and evaluation"><div class="visual-topline"><span>ANALYSIS RECORD</span><span class="visual-id">${esc(example.id)}</span></div><div class="visual-query"><small>QUESTION</small><strong>${esc(example.question)}</strong></div><div class="visual-code"><span class="code-dot"></span><code>${esc(code)}</code></div><div class="visual-flow"><span></span><span></span><span></span></div><div class="visual-result"><div><small>RECORDED RESULT</small><strong>${esc(Object.keys(result ?? {}).length)} output values</strong></div><span class="visual-check">✓</span></div><div class="visual-foot"><span>pandas</span><span>trace v${esc(trace.trace_schema_version ?? "legacy")}</span><span>5 evaluation dimensions</span></div></div></section>

      <section class="hero-stats" aria-label="Project data at a glance">${topStats}</section>

      <section class="showcase-section dataset-section"><div class="section-heading"><div><p class="eyebrow">The recorded input</p><h2>One small, inspectable dataset</h2><p>The bundled CSV manifest and schema are taken from the project’s versioned static data bundle.</p></div><span class="manifest-stamp">SHA-256 verified in source project</span></div><div class="dataset-panel"><div class="dataset-meta"><span class="dataset-file-mark">CSV</span><div><strong>${esc(dataset.filename)}</strong><small>${dataset.row_count} rows · ${columns.length} columns · ${esc(dataset.sha256?.slice(0, 16) ?? "")}…</small></div></div><div class="schema-chips">${schemaChips}</div><div class="dataset-aggregates">${aggregates}</div></div></section>

      <section class="showcase-section workflow-section" id="architecture"><div class="section-heading"><div><p class="eyebrow">How the agent works</p><h2>From CSV bytes to an answer you can audit</h2><p>The browser shows saved records; the live workflow belongs to the Python project.</p></div></div><ol class="workflow-rail"><li><span>01</span><strong>Inspect</strong><p>Read CSV bytes, build a schema summary, and record a dataset manifest.</p><code>src/inspector.py</code></li><li><span>02</span><strong>Reason</strong><p>Use optional LLM planning, or the offline schema-aware reasoner.</p><code>src/llm_backend.py · src/reasoner.py</code></li><li><span>03</span><strong>Generate</strong><p>Compose a pandas operation from the plan and resolved columns.</p><code>src/codegen.py</code></li><li><span>04</span><strong>Execute</strong><p>Validate generated code, then run it in a restricted namespace.</p><code>src/executor.py</code></li><li><span>05</span><strong>Trace + evaluate</strong><p>Save result-linked claims and independently score the trace.</p><code>src/agent.py · src/trace.py · src/evaluator/</code></li></ol><p class="workflow-note">The executor applies AST checks and restricted builtins; these are safeguards, not a hardened sandbox. The evaluator parses generated code and recomputes only supported operation patterns rather than executing code from a trace.</p></section>

      <section class="showcase-section experiment-section" id="experiments"><div class="section-heading experiment-heading"><div><p class="eyebrow">Recorded agent experiments</p><h2>A question, answer, and numerical result</h2><p>Choose among genuine examples saved from the project bundle. Each selection updates the answer, code, trace, and evaluation below.</p></div><label class="example-picker"><span>Choose a saved question</span><select id="example-select">${exampleOptions}</select></label></div>
        ${mutation ? `<div class="mutation-note"><strong>Controlled mutation</strong><span>${esc(example.mutation.description)}</span></div>` : ""}
        <div class="experiment-layout"><aside class="question-panel"><p class="eyebrow">Natural-language input</p><blockquote>${esc(example.question)}</blockquote><dl><div><dt>Record</dt><dd><code>${esc(evaluation.trace_id ?? example.id)}</code></dd></div><div><dt>Agent mode</dt><dd>${trace.llm_used ? "Optional LLM planner" : "Offline reasoner"}</dd></div><div><dt>Trace schema</dt><dd>${esc(trace.trace_schema_version ? `v${trace.trace_schema_version}` : "Legacy")}</dd></div><div><dt>Dataset</dt><dd>${esc(trace.dataset?.filename ?? dataset.filename)}</dd></div></dl><a href="#trace" class="panel-link">Inspect trace and pointers <span aria-hidden="true">→</span></a></aside><div class="answer-panel"><div class="answer-heading"><div><p class="eyebrow">Recorded agent answer</p><span class="recorded-label">Precomputed · read only</span></div><span class="pass-badge ${evaluation.pass ? "pass" : "fail"}">${evaluation.pass ? "PASS" : "FAIL"} · ${score(evaluation.overall_score)}</span></div><p class="answer-text">${esc(answer)}</p><div class="evidence-heading"><h3>Numerical evidence</h3><span>Saved from the execution result</span></div>${resultTable(trace.numerical_evidence ?? trace.evidence ?? result)}<details class="code-disclosure"><summary>Show generated pandas code</summary><pre><code>${esc(code || "No generated code was saved.")}</code></pre></details><div class="saved-checks">${checks}</div></div></div>
      </section>

      <section class="showcase-section trace-section" id="trace"><div class="section-heading"><div><p class="eyebrow">Readable trace explorer</p><h2>Follow a claim to its recorded value</h2><p>Choose a saved result field to resolve its JSON Pointer. Resolution reads the trace; it does not rerun the analysis.</p></div><span class="trace-format">${claims.length} structured claim${claims.length === 1 ? "" : "s"}</span></div><div class="trace-layout"><div class="trace-inspector"><div class="trace-toolbar"><span>EXECUTION RESULT</span><code>${esc(evaluation.trace_id ?? example.id)}</code></div><div class="trace-tree">${traceTree(result)}</div><form id="pointer-form" class="pointer-form"><label for="pointer-input">JSON Pointer</label><div><input id="pointer-input" type="text" value="${esc(claims[0]?.evidence_refs?.[0] ?? "")}" placeholder="/gpt-4o-mini" autocomplete="off"><button type="submit">Resolve</button></div></form><div id="pointer-output" class="pointer-output" aria-live="polite"><span>Selected value</span><pre></pre></div></div><aside class="trace-aside"><div class="trace-answer"><small>FINAL ANSWER</small><p>${esc(answer)}</p></div><div class="trace-meta"><h3>Verification record</h3>${checks}<div class="manifest-detail"><span>Dataset digest</span><code>${esc(trace.dataset?.sha256 ?? "No v2 dataset manifest")}</code></div><div class="manifest-detail"><span>Recorded analysis code</span><pre>${esc(code)}</pre></div></div></aside></div></section>

      <section class="showcase-section evaluation-section" id="evaluation"><div class="section-heading"><div><p class="eyebrow">Five evaluation dimensions</p><h2>Separate scores; explicit gates</h2><p>Each score answers a distinct question. The saved PASS decision is presented with its component scores.</p></div><div class="overall-score"><small>OVERALL SCORE</small><strong>${score(evaluation.overall_score)}</strong><span class="pass-badge ${evaluation.pass ? "pass" : "fail"}">${evaluation.pass ? "PASS" : "FAIL"}</span></div></div><div class="dimension-list">${dimensionRows(example)}</div><div class="policy-band"><div><strong>Recorded PASS policy</strong><p>Overall score ≥ 0.70, numerical correctness ≥ 0.50, and hallucination-free ≥ 0.50.</p></div><div class="policy-gates">${Object.entries(evaluation.pass_decision?.gates ?? {}).map(([name, gate]) => `<span><b>${esc(humanize(name))}</b><code>${score(gate.observed)} / ≥ ${score(gate.threshold)}</code></span>`).join("") || "Gate details are not present in this example."}</div></div><p class="evaluation-mode-note">${evaluation.llm_judge_used ? "The optional judge contributed to selected qualitative dimensions." : "This saved example was evaluated without an LLM judge; its scores are deterministic."} Numerical correctness and data grounding are deterministic in this evaluator.</p></section>

      ${benchmarkSection(bundle, benchmarkMode, benchmarkFilter)}

      <section class="showcase-section limitations-section"><div><p class="eyebrow">Scope and limitations</p><h2>What the demo can—and cannot—show</h2><p>Saved records make the workflow inspectable. They do not turn a small constructed benchmark into evidence about general agent reliability.</p></div><ul>${(bundle.limitations ?? []).map((item) => `<li>${esc(item)}</li>`).join("")}<li>The evaluator’s deterministic calculation checker supports a subset of generated pandas patterns.</li><li>Dataset identity is independently checked only when the evaluator receives the caller-supplied CSV.</li></ul></section>

      ${isKit ? `<section class="showcase-section kit-section" id="integration"><div class="section-heading"><div><p class="eyebrow">Contribution boundary</p><h2>How this agent complements the Kit</h2><p>This page presents Aayush’s agent and its saved traces. Moulik’s Agent Evaluator Kit remains the broader neutral framework for artifacts, rubrics, judges, review, and evaluator auditing.</p></div><a class="text-link" href="https://github.com/moul1k/agent-evaluator-kit" target="_blank" rel="noopener noreferrer">Explore the Kit ↗</a></div><div class="mapping-table"><div><strong>Agent trace</strong><strong>Kit EvalCase field</strong></div><div><code>question · dataset_schema</code><span><code>input.question · input.dataset_schema</code></span></div><div><code>final_answer · numerical_evidence</code><span><code>output.answer · output.numerical_evidence</code></span></div><div><code>analysis_plan · generated_code · errors</code><span><code>tool_trace[0]</code></span></div><div><code>execution_result</code><span><code>final_state.execution_result</code></span></div></div><p class="kit-boundary">The Kit already documents its own data-analysis adapter and optional native evaluator bridge. This static contribution neither reimplements those components nor runs the Kit’s Python package.</p></section>` : ""}
      <section class="showcase-outro"><div><span class="outro-mark">E<span>//</span>L</span><p>Recorded output. Inspectable evidence. Evaluation with limits in view.</p></div><a href="${isKit ? "https://github.com/moul1k/agent-evaluator-kit" : "../index.html#/overview"}" ${isKit ? 'target="_blank" rel="noopener noreferrer"' : ""}>${isKit ? "Agent Evaluator Kit repository" : "Return to EVAL//LAB"} <span aria-hidden="true">↗</span></a></section>
    </div>`;

    $("#example-select", root)?.addEventListener("change", (event) => {
      selectedId = event.target.value;
      render();
      location.hash = "experiments";
    });
    root.querySelectorAll("[data-benchmark-mode]").forEach((button) => button.addEventListener("click", () => {
      benchmarkMode = button.dataset.benchmarkMode;
      render();
      document.getElementById("benchmarks")?.scrollIntoView({ block: "start" });
    }));
    root.querySelectorAll("[data-benchmark-filter]").forEach((button) => button.addEventListener("click", () => {
      benchmarkFilter = button.dataset.benchmarkFilter;
      render();
      document.getElementById("benchmarks")?.scrollIntoView({ block: "start" });
    }));
    const pointerInput = $("#pointer-input", root);
    const pointerOutput = $("#pointer-output", root);
    const resolveAndShow = (pointer) => {
      const resolved = resolvePointer(result, pointer.trim());
      pointerInput.value = pointer.trim();
      pointerOutput.classList.toggle("is-error", !resolved.ok);
      pointerOutput.querySelector("span").textContent = resolved.ok ? `Resolved ${pointer.trim() || "(root)"}` : "Reference not resolved";
      pointerOutput.querySelector("pre").textContent = resolved.ok ? pretty(resolved.value) : resolved.error;
    };
    $("#pointer-form", root)?.addEventListener("submit", (event) => {
      event.preventDefault();
      resolveAndShow(pointerInput.value);
    });
    root.querySelectorAll("[data-pointer]").forEach((button) => button.addEventListener("click", (event) => {
      event.preventDefault();
      event.stopPropagation();
      resolveAndShow(button.dataset.pointer ?? "");
    }));
    if (pointerInput?.value) resolveAndShow(pointerInput.value);
  };

  const menu = document.getElementById("showcase-nav-toggle");
  const nav = document.getElementById("showcase-nav");
  menu?.addEventListener("click", () => {
    const open = menu.getAttribute("aria-expanded") !== "true";
    menu.setAttribute("aria-expanded", String(open));
    nav?.classList.toggle("is-open", open);
  });
  nav?.querySelectorAll("a").forEach((link) => link.addEventListener("click", () => {
    menu?.setAttribute("aria-expanded", "false");
    nav.classList.remove("is-open");
  }));
  render();
}

# Data Analysis Agent showcase contribution

This folder is a portable, static showcase for Aayush’s CSV Data Analysis Agent. It is a contribution package for the public [Agent Evaluator Kit](https://github.com/moul1k/agent-evaluator-kit); it does not replace or modify that project’s evaluator framework.

## What is included

- `index.html` — a standalone showcase page.
- `assets/styles.css` — responsive styles using the shared EVAL//LAB crimson/violet and paper/ink visual language.
- `app.js` and `showcase.js` — local rendering, saved experiment selection, trace inspection, JSON Pointer resolution, evaluation display, and benchmark filters.
- `data/demo-data.json` — a small, sanitized subset of genuine values from Aayush’s `docs/data/demo-bundle.v1.json` (bundle schema 1.1). It includes three saved examples and the current and historical benchmark summaries/cases used by the page.
- `INTEGRATION.md` — what was verified in the public Kit repository, field mapping, and copy/publish instructions.

The page is fully static. It reads `data/demo-data.json` from this folder and does not require the Aayush repository, a network API, Python, or the Agent Evaluator Kit package at runtime. The three selected traces are saved agent examples; the benchmark ledger also contains controlled trace mutations. Nothing on this page creates a new agent run.

## Preview this package

From this folder, start a local HTTP server:

```powershell
python -m http.server 8000
```

Open `http://localhost:8000/`. A static HTTP server is needed for the local JSON module fetch; no dependency installation is needed.

## Attribution and scope

The Data Analysis Agent, five-dimension evaluator, and benchmark originate in [Aayushx9/benchmarking-evaluation-layer](https://github.com/Aayushx9/benchmarking-evaluation-layer). The Agent Evaluator Kit is Moulik’s existing agent-neutral framework. This package contributes only a presentation layer, a reduced static fixture, and an integration guide. It does not vendor or execute the Kit’s Python code and does not claim ownership of it.

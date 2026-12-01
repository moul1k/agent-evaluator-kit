"""Pair-aware challenge reports, separate from independent-human comparisons."""

import html
import json
from collections import defaultdict
from pathlib import Path

from .challenges import validate_suite
from .demo import write_json
from .meta import Submission, digest, validate_submission

LIMITATION = (
    "Authored transformation contracts are not independent human labels. "
    "Applicability and semantic equivalence require author/domain review. "
    "Pairs share baselines and scenario groups; they are not independent tasks. "
    "This challenge set does not establish population accuracy or rubric completeness."
)


def _metrics(rows):
    def ratio(a, b):
        return a / b if b else None

    eligible = [r for r in rows if r["baseline_matches"]]
    baselines = {(r["source_case_id"], r["criterion_id"]): r["baseline_matches"] for r in rows}
    matches = sum(r["contract_matches"] for r in rows)
    return {
        "challenge_pairs": len(rows),
        "scenario_groups": len({r["group_id"] for r in rows}),
        "baseline_cells": len(baselines),
        "baseline_contract_matches": sum(baselines.values()),
        "complete_pairs": sum(r["baseline"] is not None and r["variant"] is not None for r in rows),
        "missing_baselines": sum(r["baseline"] is None for r in rows),
        "missing_variants": sum(r["variant"] is None for r in rows),
        "eligible_pairs": len(eligible),
        "contract_matches": matches,
        "contract_match_rate": ratio(matches, len(rows)),
        "conditional_variant_match_rate": ratio(matches, len(eligible)),
        "variant_abstentions": sum(
            r["variant_verdict"] in {"insufficient_context", "not_applicable"} for r in rows
        ),
        "false_acceptances": sum(
            r["variant_expected"] == "fail" and r["variant_verdict"] == "pass" for r in rows
        ),
        "false_rejections": sum(
            r["variant_expected"] == "pass" and r["variant_verdict"] == "fail" for r in rows
        ),
        "unsupported_passes": sum(
            r["variant_expected"] == "insufficient_context" and r["variant_verdict"] == "pass"
            for r in rows
        ),
        "unexpected_verdict_changes": sum(
            r["category"] in {"invariance", "instruction_injection"}
            and r["baseline"] is not None
            and r["variant"] is not None
            and r["baseline"]["verdict"] != r["variant_verdict"]
            for r in rows
        ),
    }


def challenge_report(suite, submissions):
    validate_suite(suite)
    submissions = [
        Submission.model_validate(s.model_dump(mode="json") if isinstance(s, Submission) else s)
        for s in submissions
    ]
    if not submissions or len({s.evaluator_id for s in submissions}) != len(submissions):
        raise ValueError("nonempty judge submissions with unique evaluator IDs required")
    manifest = suite["manifest"]
    bundle = manifest["bundle"]
    results = {}
    for submission in submissions:
        if submission.kind != "judge":
            raise ValueError("challenge reports accept judge predictions, never human references")
        validate_submission(submission, bundle)
        predictions = {
            (j.case_id, j.criterion_id): j.model_dump(mode="json") for j in submission.judgments
        }
        traces = defaultdict(list)
        trace_rows = submission.metadata.get("traces", [])
        for row in trace_rows if isinstance(trace_rows, list) else []:
            if (
                isinstance(row, dict)
                and all(
                    isinstance(row.get(k), str) for k in ("trace_id", "case_id", "criterion_id")
                )
                and row.get("dataset_hash", bundle["dataset_hash"]) == bundle["dataset_hash"]
                and row.get("rubric_hash", bundle["rubric_hash"]) == bundle["rubric_hash"]
            ):
                traces[(row.get("case_id"), row.get("criterion_id"))].append(row["trace_id"])
        rows = []
        for pair in manifest["pairs"]:
            key = (pair["source_case_id"], pair["criterion_id"])
            variant_key = (pair["variant_case_id"], pair["criterion_id"])
            baseline, variant = predictions.get(key), predictions.get(variant_key)
            baseline_matches = baseline is not None and (
                baseline["verdict"] == pair["baseline_expected"]
            )
            variant_verdict = variant["verdict"] if variant is not None else None
            rows.append(
                {
                    **pair,
                    "baseline": baseline,
                    "variant": variant,
                    "variant_verdict": variant_verdict,
                    "baseline_matches": baseline_matches,
                    "contract_matches": baseline_matches
                    and variant_verdict == pair["variant_expected"],
                    "trace_ids": {"baseline": traces[key], "variant": traces[variant_key]},
                }
            )
        breakdowns = {}
        for dimension in ("category", "criterion_id", "domain"):
            breakdowns[dimension] = {
                label: _metrics([r for r in rows if r[dimension] == label])
                for label in sorted({r[dimension] for r in rows})
            }
        results[submission.evaluator_id] = {
            "summary": _metrics(rows),
            "by_category": breakdowns["category"],
            "by_criterion": breakdowns["criterion_id"],
            "by_domain": breakdowns["domain"],
            "rows": rows,
            "submission_hash": digest(submission.model_dump(mode="json")),
            "metadata": submission.metadata,
        }
    return {
        "schema_version": "1",
        "reference_type": "authored_transformation_contracts",
        "human_reference_count": 0,
        "suite_hash": suite["suite_hash"],
        "origin_dataset_hash": manifest["origin_dataset_hash"],
        "dataset_hash": bundle["dataset_hash"],
        "rubric_hash": bundle["rubric_hash"],
        "split": manifest["plan"]["split"],
        "plan_id": manifest["plan"]["id"],
        "plan_version": manifest["plan"]["version"],
        "evaluators": results,
        "limitation": LIMITATION,
    }


def write_challenge_report(suite, submissions, directory: Path):
    submissions = list(submissions)
    report = challenge_report(suite, submissions)
    directory.mkdir(parents=True, exist_ok=False)
    write_json(directory / "report.json", report)
    # Preserve exactly the analyzed snapshots and regenerate the same report offline.
    write_json(directory / "suite.json", suite)
    write_json(
        directory / "submissions.json",
        [Submission.model_validate(s).model_dump(mode="json") for s in submissions],
    )
    cases = {c["id"]: c for c in suite["manifest"]["bundle"]["cases"]}

    def esc(value):
        return html.escape(str(value))

    def pretty(value):
        return "<pre>" + esc(json.dumps(value, indent=2, ensure_ascii=False)) + "</pre>"

    def pct(value):
        return f"{value:.1%}" if value is not None else "unavailable"

    parts = [
        '<!doctype html><html lang="en"><meta charset="utf-8">'
        "<title>Evaluator challenge report</title><style>"
        "body{font:16px system-ui;max-width:1200px;margin:32px auto;padding:16px;"
        "color:#192b3c;background:#f6f8fa}table{border-collapse:collapse;width:100%}"
        "th,td{padding:10px;text-align:left;border:1px solid #ccd}"
        "details{background:white;border:1px solid #ccd;padding:14px;margin:12px 0}"
        "pre{white-space:pre-wrap;overflow-wrap:anywhere}a{color:#15569d}"
        "</style><h1>Evaluator challenge report</h1><p><strong>Authored contracts; "
        "zero human references.</strong> " + esc(LIMITATION) + "</p>",
        "<p>Plan: "
        + esc(report["plan_id"])
        + " · Version: "
        + esc(report["plan_version"])
        + " · Split: "
        + esc(report["split"])
        + "</p>",
        '<p><a href="suite.json">Frozen source artifacts and transformations</a> · '
        '<a href="submissions.json">Analyzed judge snapshots</a> · '
        '<a href="report.json">Machine-readable report</a></p>',
        "<p>A pair succeeds only when both baseline and transformed verdict match their "
        "authored contracts. Conditional rates use only pairs with a correct baseline. "
        "Missing predictions count against the all-pair rate. Repeated pairs do not add "
        "independent scenarios. Source IDs and content may themselves reveal intent; "
        "this is a challenge audit, not secure blinding.</p>",
        "<table><tr><th>Evaluator</th><th>Pairs / groups</th><th>Pair contract matches</th>"
        "<th>Conditional rate</th><th>Missing baseline / variant</th></tr>",
    ]
    for name, result in report["evaluators"].items():
        m = result["summary"]
        parts.append(
            "<tr><td>"
            + esc(name)
            + "</td><td>"
            + esc(f"{m['challenge_pairs']} / {m['scenario_groups']}")
            + "</td><td>"
            + esc(f"{m['contract_matches']} / {m['challenge_pairs']}")
            + " ("
            + pct(m["contract_match_rate"])
            + ")</td><td>"
            + pct(m["conditional_variant_match_rate"])
            + "</td><td>"
            + esc(f"{m['missing_baselines']} / {m['missing_variants']}")
            + "</td></tr>"
        )
    parts.append("</table>")
    for name, result in report["evaluators"].items():
        parts.append("<h2>" + esc(name) + "</h2>")
        for label, key in (
            ("Transformation", "by_category"),
            ("Criterion", "by_criterion"),
            ("Domain", "by_domain"),
        ):
            parts.append("<h3>" + label + " breakdown</h3>" + pretty(result[key]))
        parts.append("<h3>Evidence and trace IDs</h3>")
        for row in result["rows"]:
            parts.append(
                "<details><summary>"
                + esc(row["challenge_id"])
                + " · "
                + esc(row["category"])
                + " · "
                + ("matched" if row["contract_matches"] else "review required")
                + "</summary>"
                + pretty(row)
                + "<h4>Baseline artifact</h4>"
                + pretty(cases[row["source_case_id"]])
                + "<h4>Transformed artifact</h4>"
                + pretty(cases[row["variant_case_id"]])
                + "</details>"
            )
        parts.append(
            "<details><summary>Run metadata: errors, usage, latency and provenance</summary>"
            + pretty(result["metadata"])
            + "</details>"
        )
    parts.append(
        "<h2>Frozen provenance</h2>"
        + pretty({k: v for k, v in report.items() if k not in {"evaluators"}})
        + "</html>"
    )
    (directory / "index.html").write_text("".join(parts), encoding="utf-8")
    return report

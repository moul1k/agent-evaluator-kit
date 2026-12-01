"""Challenge planning/reporting is offline; evaluation uses the existing bounded runner."""

import json
from pathlib import Path

import typer

from .challenge_demo import challenge_demo
from .challenge_report import write_challenge_report
from .challenges import ChallengePlan, create_suite, load_suite, write_suite
from .demo import write_json
from .meta import Submission, load_bundle

app = typer.Typer(no_args_is_help=True, help="Authored evaluator transformations and reports.")


@app.command("schema")
def schema(output: Path):
    """Export the strict challenge-plan JSON schema without API calls."""
    write_json(output, ChallengePlan.model_json_schema())


@app.command("prepare")
def prepare(cases: Path, rubric: Path, plan: Path, output: Path):
    """Freeze applicable transformations; expectations are excluded from judge cases."""
    suite = create_suite(
        load_bundle(cases, rubric),
        ChallengePlan.model_validate_json(plan.read_text(encoding="utf-8")),
    )
    write_suite(suite, output)
    typer.echo(
        json.dumps(
            {
                "suite_hash": suite["suite_hash"],
                "pairs": len(suite["manifest"]["pairs"]),
                "cases": len(suite["manifest"]["bundle"]["cases"]),
            },
            indent=2,
        )
    )


@app.command("report")
def report(suite: Path, submissions: Path, output: Path):
    """Analyze one judge file or a directory of judge files; keep missing cells visible."""
    paths = sorted(submissions.glob("*.json")) if submissions.is_dir() else [submissions]
    predictions = [
        Submission.model_validate_json(path.read_text(encoding="utf-8")) for path in paths
    ]
    result = write_challenge_report(load_suite(suite), predictions, output)
    typer.echo(
        json.dumps(
            {name: values["summary"] for name, values in result["evaluators"].items()}, indent=2
        )
    )


@app.command("demo")
def demo(output: Path):
    """Run free deterministic and deliberately broken controls; no cloud or human labels."""
    result = challenge_demo(output)
    typer.echo(
        json.dumps(
            {name: values["summary"] for name, values in result["evaluators"].items()}, indent=2
        )
    )

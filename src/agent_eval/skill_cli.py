"""Run a single reviewed improvement cycle from a frozen plan."""

import json
from pathlib import Path

import typer

from .config import load_credentials, tracing_enabled
from .demo import write_json
from .evaluators import NumericResultEvaluator, SubprocessEvaluator
from .skill_adapters import CommandAgent, CommandProposer, ModelAdapter
from .skill_loop import Plan, experiment
from .skill_patch import promote
from .tracing import LangfuseTracer

app = typer.Typer(no_args_is_help=True)


def command(value):
    parts = json.loads(value)
    if not isinstance(parts, list) or not parts or not all(isinstance(p, str) and p for p in parts):
        raise typer.BadParameter("commands must be nonempty JSON string arrays")
    return parts


@app.command("run")
def run_loop(
    plan: Path,
    target: Path,
    output: Path,
    agent_command: str = "",
    proposer_command: str = "",
    judge_command: str = "",
    model: str = "",
    timeout: int = typer.Option(45, min=1, max=300),
    trials: int = typer.Option(1, min=1, max=10),
    max_calls: int = typer.Option(100, min=1),
    langfuse: bool | None = None,
    credentials: Path | None = None,
    langfuse_credentials: Path | None = None,
):
    """Compare one proposed Markdown change with the original. Never edit the source."""
    design = Plan.model_validate_json(plan.read_bytes())
    if not model and not (agent_command and proposer_command):
        raise typer.BadParameter("provide both commands or use --model for missing adapters")
    if not judge_command and design.rubric.criteria[0].id != "numerical_evidence":
        raise typer.BadParameter("supply --judge-command for custom criteria")
    load_credentials(credentials, langfuse_credentials)
    cloud = (
        ModelAdapter(model, timeout) if model and not (agent_command and proposer_command) else None
    )
    agent = CommandAgent(command(agent_command), timeout) if agent_command else cloud.agent
    proposer = (
        CommandProposer(command(proposer_command), timeout) if proposer_command else cloud.propose
    )
    judge = (
        SubprocessEvaluator(command(judge_command), timeout)
        if judge_command
        else NumericResultEvaluator()
    )
    configuration = {
        "agent": agent_command or model,
        "proposer": proposer_command or model,
        "judge": {"adapter": judge_command or "numeric"},
        "timeout": timeout,
    }
    tracer = LangfuseTracer() if tracing_enabled(langfuse) else None
    result = experiment(
        design,
        target,
        output,
        agent=agent,
        proposer=proposer,
        judge=judge,
        configuration=configuration,
        trials=trials,
        max_calls=max_calls,
        tracer=tracer,
        usage=cloud.usage if cloud else None,
    )
    typer.echo(
        json.dumps({k: result[k] for k in ("decision", "reason", "calls", "splits")}, indent=2)
    )
    if tracer and result.get("loop_trace_id"):
        verification = tracer.verify_trace(result["loop_trace_id"])
        write_json(output / "trace-verification.json", verification)
        typer.echo(f"Langfuse trace verification: {verification['status']}")
    if result["decision"] in ("blocked", "reject") or result["tracing_errors"]:
        raise typer.Exit(1)


@app.command("apply")
def apply_change(target: Path, output: Path):
    """Apply a reviewed proposal if the target and run artifacts still match."""
    promote(target, output)
    typer.echo(f"Updated {target}")


@app.command()
def rollback(target: Path, output: Path):
    """Restore the original bytes unless the applied file has changed since."""
    promote(target, output, rollback=True)
    typer.echo(f"Restored {target}")


@app.command()
def schema():
    """Print the experiment plan JSON schema."""
    typer.echo(json.dumps(Plan.model_json_schema(), indent=2))

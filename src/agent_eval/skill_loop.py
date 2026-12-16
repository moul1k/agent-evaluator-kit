"""One bounded proposal per experiment. Test cases open only after development improves."""

import copy
import tempfile
import time
from pathlib import Path
from typing import Literal

from pydantic import Field, JsonValue, model_validator

from .audit import Contract, audit
from .demo import write_json
from .meta import Rubric, bundle_from_cases, digest
from .review import export_review
from .runner import run
from .schemas import EvalCase, StrictModel
from .skill_adapters import Response
from .skill_patch import Proposal, read_target, revised, save_patch, section, sha
from .tracing import safe_observation


class Task(StrictModel):
    id: str
    group_id: str
    split: Literal["development", "test"]
    input: dict[str, JsonValue]
    expected_output: JsonValue
    final_state: dict[str, JsonValue] | None = None

    def case(self, output, trace=None):
        return EvalCase(
            **self.model_dump(exclude={"expected_output"}), output=output, tool_trace=trace or []
        )


class Control(StrictModel):
    case: EvalCase
    expected: Literal["pass", "fail", "insufficient_context", "not_applicable"]


class Plan(StrictModel):
    rubric: Rubric
    controls: list[Control]
    tasks: list[Task] = Field(min_length=2)

    @model_validator(mode="after")
    def validate_design(self):
        if len(self.rubric.criteria) != 1:
            raise ValueError("use one scoped criterion per experiment")
        if {t.split for t in self.tasks} != {"development", "test"}:
            raise ValueError("development and test tasks required")
        if not {"pass", "fail"} <= {c.expected for c in self.controls}:
            raise ValueError("both positive and negative judge controls required")
        if any(c.case.split != "discovery" for c in self.controls):
            raise ValueError("controls belong to discovery")
        bundle_from_cases(
            [c.case for c in self.controls] + [t.case(None) for t in self.tasks], self.rubric
        )
        return self


class StopLoop(Exception):
    """A completed evaluation which must not produce an applicable change."""


def experiment(
    plan: Plan,
    target: Path,
    output: Path,
    *,
    agent,
    proposer,
    judge,
    configuration: dict,
    tracer=None,
    max_calls=100,
    trials=1,
    usage=None,
):
    plan = Plan.model_validate(plan.model_dump())
    baseline = read_target(target)
    _, editable, _ = section(baseline)
    # Each task has two versions, each with one agent and one judge call per trial.
    planned = len(plan.controls) + 4 * len(plan.tasks) * trials + 1
    if not 1 <= trials <= 10 or planned > max_calls:
        raise ValueError("invalid trial count or experiment exceeds max_calls")
    output.mkdir(parents=True, exist_ok=False)
    (output / "baseline.md").write_bytes(baseline)
    write_json(output / "plan.json", plan.model_dump())
    info = {
        "target": str(target.resolve()),
        "baseline_sha256": sha(baseline),
        "plan_hash": digest(plan.model_dump()),
        "configuration_hash": digest(configuration),
        "trials": trials,
        "planned_call_limit": planned,
        "calls": 0,
        "decision": "blocked",
        "reason": "incomplete experiment",
        "reference": "authored exact JSON expectations",
        "splits": {},
        "trace_ids": [],
        "tracing_errors": [],
        "model_usage": usage if usage is not None else [],
    }
    criterion = plan.rubric.criteria[0]
    info["events"] = []

    def invoke(role, operation, **context):
        info["calls"] += 1
        event = {"operation": role, **context}
        info["events"].append(event)
        start = time.perf_counter()
        with safe_observation(tracer, dict(event), {}, info["tracing_errors"]) as span:
            try:
                result = operation()
                event["status"] = "completed"
                return result
            finally:
                event.setdefault("status", "failed")
                event["latency_ms"] = round(1000 * (time.perf_counter() - start), 1)
                if span:
                    try:
                        event["trace_id"] = span.trace_id
                        span.update(output={"status": event["status"]})
                    except Exception as exc:
                        info["tracing_errors"].append({"error_type": type(exc).__name__})

    def grade(cases, split, name, version=None):
        bundle = bundle_from_cases(cases, plan.rubric)
        info["calls"] += len(cases)
        sub = run(
            bundle,
            judge,
            "loop-judge",
            split=split,
            tracer=tracer,
            configuration=configuration["judge"],
            max_calls=max_calls,
        )
        write_json(output / f"{name}.json", sub.model_dump(mode="json"))
        info["trace_ids"].extend(row["trace_id"] for row in sub.metadata["traces"])
        info["tracing_errors"].extend(sub.metadata["tracing_errors"])
        if version:
            write_json(output / f"{name}-cases.json", bundle)
            export_review(bundle, output / f"{name}-review.html")
        if sub.metadata["errors"] or len(sub.judgments) != len(cases):
            raise StopLoop("incomplete judge responses")
        return bundle, sub

    def evaluate(tasks, version, content):
        split = tasks[0].split
        scores = {}
        for trial in range(trials):
            cases = []
            for task in tasks:
                with tempfile.TemporaryDirectory() as tmp:
                    path = Path(tmp) / target.name
                    path.write_bytes(content)
                    response = invoke(
                        "agent",
                        lambda: Response.model_validate(agent(path, copy.deepcopy(task.input))),
                        split=split,
                        version=version,
                        trial=trial + 1,
                        case_id=task.id,
                        instruction_hash=sha(content),
                    )
                    if response.loaded_sha256 != sha(content) or path.read_bytes() != content:
                        raise StopLoop("agent did not acknowledge the unchanged instruction file")
                    cases.append(task.case(response.output, response.tool_trace))
            name = f"{split}-{version}-{trial + 1}"
            _, sub = grade(cases, split, name, version)
            by_id = {j.case_id: j for j in sub.judgments}
            for task, case in zip(tasks, cases, strict=True):
                judgment = by_id[task.id]
                passed = digest(case.output) == digest(task.expected_output)
                if judgment.verdict != ("pass" if passed else "fail"):
                    raise StopLoop(
                        f"{name}: judge disagrees with reference or abstained on {task.id}"
                    )
                scores[task.id, trial] = {
                    "pass": passed,
                    "output": case.output,
                    "rationale": judgment.rationale,
                    "tool_trace": case.tool_trace,
                }
        return scores

    def cycle():
        bundle, sub = grade([c.case for c in plan.controls], "discovery", "controls")
        checks = audit(
            bundle,
            sub,
            [
                Contract(
                    case_id=c.case.id,
                    criterion_id=criterion.id,
                    expected=c.expected,
                    defect="judge control",
                )
                for c in plan.controls
            ],
        )
        write_json(output / "audit.json", checks)
        info["audit"] = {
            k: checks[k]
            for k in ("cells", "match_rate", "false_acceptances", "false_rejections", "missing")
        }
        if checks["match_rate"] != 1:
            raise StopLoop("judge failed authored controls")
        for split in ("development", "test"):
            tasks = [t for t in plan.tasks if t.split == split]
            before = evaluate(tasks, "baseline", baseline)
            stats = info["splits"][split] = {
                "attempts": len(before),
                "groups": len({t.group_id for t in tasks}),
                "baseline_passes": sum(row["pass"] for row in before.values()),
            }
            if split == "development":
                if all(row["pass"] for row in before.values()):
                    info.update(decision="no_change", reason="no development failures")
                    return
                feedback = {
                    "document": baseline.decode(),
                    "editable": editable,
                    "criterion": criterion.model_dump(),
                    "examples": [
                        {
                            "input": task.input,
                            "expected_output": task.expected_output,
                            **before[task.id, i],
                        }
                        for task in tasks
                        for i in range(trials)
                    ],
                }
                proposal = invoke(
                    "proposer",
                    lambda: Proposal.model_validate(proposer(copy.deepcopy(feedback))),
                    split=split,
                    instruction_hash=sha(baseline),
                )
                candidate = revised(baseline, proposal)
                info["candidate_sha256"] = sha(candidate)
                write_json(output / "proposal.json", proposal.model_dump())
                save_patch(output, baseline, candidate, target.name)
            after = evaluate(tasks, "candidate", candidate)

            def changed(previous):
                return [
                    {"id": key[0], "trial": key[1] + 1}
                    for key, row in before.items()
                    if row["pass"] == previous and after[key]["pass"] != previous
                ]

            stats.update(
                candidate_passes=sum(row["pass"] for row in after.values()),
                regressions=changed(True),
                fixes=changed(False),
            )
            if stats["regressions"] or not stats["fixes"]:
                info.update(decision="reject", reason=f"{split} regression or no gain")
                return
        if read_target(target) != baseline:
            raise StopLoop("source changed during run")
        info.update(decision="review", reason="both splits improved without observed regressions")

    metadata = {
        "operation": "skill-loop",
        "plan_hash": info["plan_hash"],
        "configuration_hash": info["configuration_hash"],
        "baseline": sha(baseline),
    }
    try:
        with safe_observation(tracer, metadata, {}, info["tracing_errors"]) as span:
            try:
                cycle()
            except StopLoop as exc:
                info["reason"] = str(exc)
            except Exception as exc:
                # Adapter errors can contain private inputs, provider messages or credentials.
                info["reason"] = f"experiment error: {type(exc).__name__}"
                # Return the blocked decision instead of exposing a third-party error.
            finally:
                if span:
                    try:
                        info["loop_trace_id"] = span.trace_id
                        span.update(
                            output={
                                "decision": info["decision"],
                                "calls": info["calls"],
                                "candidate": info.get("candidate_sha256"),
                            }
                        )
                    except Exception as exc:
                        info["tracing_errors"].append({"error_type": type(exc).__name__})
    finally:
        if tracer:
            try:
                tracer.flush()
            except Exception as exc:
                info["tracing_errors"].append({"error_type": type(exc).__name__})
        write_json(output / "decision.json", info)
        lines = [
            "# Instruction experiment",
            "",
            f"**{info['decision']}**",
            "",
            info["reason"],
            "",
            "Authored expectations. Independent human validation is pending.",
            "",
            "| Split | Baseline | Candidate | Regressions |",
            "| --- | --- | --- | --- |",
        ]
        for split, row in info["splits"].items():
            n = row["attempts"]
            lines.append(
                f"| {split} | {row['baseline_passes']}/{n} | "
                f"{row.get('candidate_passes', 'pending')}/{n} | "
                f"{len(row['regressions']) if 'regressions' in row else 'pending'} |"
            )
        (output / "report.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    return info

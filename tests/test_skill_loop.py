import json
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest
from typer.testing import CliRunner

from agent_eval.cli import app
from agent_eval.demo import AlwaysPass
from agent_eval.evaluators import NumericResultEvaluator
from agent_eval.skill_adapters import ModelAdapter, Response
from agent_eval.skill_loop import Plan, experiment
from agent_eval.skill_patch import Proposal, promote, revised, sha

EXAMPLE = Path(__file__).resolve().parents[1] / "examples/skill-loop"


@pytest.fixture
def setup(tmp_path):
    target = tmp_path / "AGENTS.md"
    target.write_bytes((EXAMPLE / "SKILL.md").read_text().replace("\n", "\r\n").encode())
    plan = Plan.model_validate_json((EXAMPLE / "plan.json").read_bytes())
    return plan, target, tmp_path / "experiment"


def adapter(path, task):
    assert set(task) == {"events"}
    raw = path.read_bytes()
    jobs = [e["job"] for e in task["events"] if e["status"] == "completed"]
    answer = len(set(jobs)) if b"distinct" in raw else len(jobs)
    return Response(loaded_sha256=sha(raw), output={"numerical_evidence": answer})


def proposal(feedback):
    return Proposal(hypothesis="Duplicates", instructions="Count distinct completed job IDs.")


def cycle(setup, **overrides):
    options = dict(
        agent=adapter,
        proposer=proposal,
        judge=NumericResultEvaluator(),
        configuration={"judge": {"plugin": "numeric"}},
    )
    return experiment(*setup, **(options | overrides))


def test_cli_real_process_review_apply_and_rollback(setup):
    _, target, out = setup
    original = target.read_bytes()
    command = json.dumps([sys.executable, str(EXAMPLE / "worker.py")])
    runner = CliRunner()
    args = [str(target), str(out)]
    result = runner.invoke(
        app,
        [
            "improve",
            "run",
            str(EXAMPLE / "plan.json"),
            *args,
            "--agent-command",
            command,
            "--proposer-command",
            command,
            "--no-langfuse",
        ],
    )
    assert result.exit_code == 0, result.output
    report = json.loads((out / "decision.json").read_bytes())
    assert report["decision"] == "review"
    assert report["audit"]["match_rate"] == 1
    assert report["splits"]["test"]["baseline_passes"] == 3
    assert report["splits"]["test"]["candidate_passes"] == 5
    assert target.read_bytes() == original
    assert runner.invoke(app, ["improve", "apply", *args]).exit_code == 0
    assert b"distinct job ID" in target.read_bytes()
    assert target.read_bytes().count(b"\r\n") == original.count(b"\r\n")
    assert runner.invoke(app, ["improve", "rollback", *args]).exit_code == 0
    assert target.read_bytes() == original


def test_failure_information_stays_in_development(setup):
    plan, target, out = setup
    received = []

    def inspect(feedback):
        received.extend(e["input"] for e in feedback["examples"])
        assert not list(out.glob("test-*.json"))
        return proposal(feedback)

    result = cycle(setup, proposer=inspect, trials=2)
    assert received == [t.input for t in plan.tasks if t.split == "development" for _ in range(2)]
    assert result["calls"] == 76
    assert result["splits"]["test"]["groups"] == 5
    assert result["splits"]["test"]["attempts"] == 10
    target.write_text("independent edit", encoding="utf-8")
    with pytest.raises(ValueError, match="changed"):
        promote(target, out)
    assert target.read_text() == "independent edit"


def test_bad_judge_blocks_before_agent(setup):
    result = cycle(setup, judge=AlwaysPass(), agent=None)
    assert result["decision"] == "blocked"
    assert result["audit"]["false_acceptances"] == 1
    assert result["calls"] == 3
    assert not (setup[2] / "candidate.md").exists()


def test_disagreement_or_abstention_on_real_cases_blocks(setup):
    class Unreliable(NumericResultEvaluator):
        def evaluate(self, case, criterion):
            j = super().evaluate(case, criterion)
            if case.split != "discovery":
                j.verdict = "insufficient_context"
            return j

    result = cycle(setup, judge=Unreliable())
    assert result["decision"] == "blocked"
    assert "abstained" in result["reason"]
    assert (setup[2] / "development-baseline-1-review.html").is_file()


def test_reject_regression_even_with_net_gain(setup):
    def flawed(path, task):
        response = adapter(path, task)
        if b"distinct" in path.read_bytes() and not task["events"]:
            response.output["numerical_evidence"] = 1
        return response

    result = cycle(setup, agent=flawed)
    assert result["decision"] == "reject"
    assert result["splits"]["test"]["candidate_passes"] == 4
    assert result["splits"]["test"]["regressions"] == [{"id": "case-9", "trial": 1}]
    with pytest.raises(ValueError, match="ineligible"):
        promote(setup[1], setup[2])


def test_no_development_gain_keeps_test_closed(setup):
    result = cycle(
        setup, proposer=lambda _: Proposal(hypothesis="Try", instructions="Count events.")
    )
    assert result["decision"] == "reject"
    assert "test" not in result["splits"]
    assert not list(setup[2].glob("test-*.json"))


def test_no_failure_does_not_propose(setup):
    setup[1].write_bytes(revised(setup[1].read_bytes(), proposal(None)))
    assert cycle(setup, proposer=None)["decision"] == "no_change"


def test_missing_instruction_acknowledgment_blocks(setup):
    result = cycle(setup, agent=lambda *_: Response(loaded_sha256="wrong", output=0))
    assert result["decision"] == "blocked"
    assert "acknowledge" in result["reason"]


def test_timeout_leaves_redacted_blocked_receipt(setup):
    def broken(*_):
        raise TimeoutError("sensitive content")

    info = cycle(setup, agent=broken)
    assert "TimeoutError" in info["reason"]
    assert "sensitive content" not in (setup[2] / "decision.json").read_text()


def test_preflight_budget_and_cross_split_leakage(setup):
    with pytest.raises(ValueError, match="max_calls"):
        cycle(setup, max_calls=39)
    plan, _, out = setup
    plan.tasks[-1].input = plan.tasks[0].input
    with pytest.raises(ValueError, match="cross splits"):
        cycle(setup)
    assert not out.exists()


def test_tampered_patch_cannot_apply(setup):
    cycle(setup)
    (setup[2] / "candidate.md").write_text("different instructions", encoding="utf-8")
    with pytest.raises(ValueError, match="artifacts changed"):
        promote(setup[1], setup[2])


def test_model_adapter_sends_actual_skill_and_parses_proposal(setup):
    calls = []

    def respond(**kwargs):
        calls.append(kwargs)
        return SimpleNamespace(
            status="completed",
            output_text='{"numerical_evidence":2}',
            output_parsed=proposal(None),
            usage=SimpleNamespace(total_tokens=12),
        )

    client = SimpleNamespace(responses=SimpleNamespace(create=respond, parse=respond))
    model = ModelAdapter("example", 20, client=client)
    response = model.agent(setup[1], {"events": []})
    assert response.loaded_sha256 == sha(setup[1].read_bytes())
    assert "Count each completed event once." in calls[0]["instructions"]
    assert model.propose({"examples": []}) == proposal(None)
    assert all(call["store"] is False for call in calls)
    assert len(model.usage) == 2

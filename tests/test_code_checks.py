import importlib.util
from pathlib import Path

import pytest

from agent_eval import Criterion, EvalCase
from agent_eval.code_checks import CodeChecksEvaluator, probe_source

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location(
    "aider_experiment", ROOT / "scripts/run_aider_benchmark.py"
)


def experiment_module(monkeypatch):
    pytest.importorskip("openai")
    monkeypatch.syspath_prepend(str(ROOT / "scripts"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


CRITERION = Criterion(
    id="repair_checks",
    question="All probes passed?",
    pass_condition="Complete matching evidence",
    fail_condition="Any failed probe",
)


def case_for(source="def f(x):\n    return x + 1\n"):
    report = probe_source(source, "f", [([1], 2), ([0], 1)], "suite")
    return EvalCase(
        id="a",
        group_id="g",
        input={"suite_id": "suite", "probe_count": 2},
        output={"code": source},
        final_state={"code_checks": report},
    )


def verdict(case):
    return CodeChecksEvaluator().evaluate(case, CRITERION).verdict


def test_repair_verdicts_and_source_binding():
    case = case_for()
    assert verdict(case) == "pass"
    case.output["code"] = "def f(x):\n    return x + 2\n"
    assert verdict(case) == "fail"
    assert verdict(case_for(case.output["code"])) == "fail"
    assert verdict(case_for("def f(x):\n    return x + 1.0001\n")) == "fail"
    assert verdict(case_for("def f(x):\n    return x + 1.0\n")) == "fail"


@pytest.mark.parametrize(
    "mutation",
    ["missing", "partial", "wrong-suite", "empty", "error", "missing-hash", "malformed-id"],
)
def test_incomplete_reports_abstain(mutation):
    case = case_for()
    report = case.final_state["code_checks"]
    if mutation == "missing":
        case.final_state = None
    elif mutation == "partial":
        report["checks"].pop()
    elif mutation == "wrong-suite":
        report["suite_id"] = "other"
    elif mutation == "empty":
        report.update(planned=0, checks=[])
    elif mutation == "error":
        report["error_type"] = "ValueError"
    elif mutation == "missing-hash":
        report.pop("source_sha256")
    elif mutation == "malformed-id":
        report["checks"][0]["id"] = []
    assert verdict(case) == "insufficient_context"


@pytest.mark.parametrize(
    "source",
    [
        "import os\ndef f(x):\n    return x\n",
        "def f(x):\n    return __import__('os').getcwd()\n",
        "def f(x):\n    return x if x else open('private.txt').read()\n",
        "def f(x):\n    return x.__class__\n",
        "def f(x):\n    return [i for i in range(x)]\n",
        "def f(x=open('private.txt')):\n    return x\n",
        "def f(x):\n    return [1] * 1000000000\n",
        "def f(x):\n    return 9 ** 999999999\n",
    ],
)
def test_rejects_untrusted_execution_syntax(source, tmp_path):
    assert "error_type" in probe_source(source, "f", [([1], 1)], "suite")


def test_real_task_oracles_accept_repairs_and_reject_bugs(monkeypatch):
    fixes = [
        "def page(items, page_number, page_size):\n    return items[(page_number-1)*page_size:page_number*page_size]\n",
        "def overlaps(a_start, a_end, b_start, b_end):\n    return a_start < a_end and b_start < b_end and max(a_start,b_start) < min(a_end,b_end)\n",
        "def discount_cents(subtotal_cents, discount_percent):\n    return (subtotal_cents * (100 - discount_percent) + 50) // 100\n",
    ]
    fixtures = experiment_module(monkeypatch).tasks()
    assert [len(t["probes"]) for t in fixtures] == [24, 36, 40]
    for task, fixed in zip(fixtures, fixes):
        for source, expected in [(fixed, "pass"), (task["source"], "fail")]:
            report = probe_source(source, task["function"], task["probes"], "suite")
            case = EvalCase(
                id="x",
                group_id="g",
                input={"suite_id": "suite", "probe_count": len(task["probes"])},
                output={"code": source},
                final_state={"code_checks": report},
            )
            assert verdict(case) == expected


def test_cli_adapter_uses_dummy_key_and_disables_execution(monkeypatch, tmp_path):
    from types import SimpleNamespace

    module = experiment_module(monkeypatch)
    monkeypatch.setenv("OPENAI_API_KEY", "parent-key-must-stay-private")
    monkeypatch.setenv("LANGFUSE_SECRET_KEY", "parent-tracing-key")
    monkeypatch.setenv("GITHUB_TOKEN", "parent-github-token")
    captured = {}

    def fake_run(command, **kwargs):
        captured.update(command=command, **kwargs)
        return SimpleNamespace(returncode=0, stdout="offline", stderr="")

    monkeypatch.setattr(module.subprocess, "run", fake_run)
    module.invoke_aider(Path("python"), tmp_path / "task", module.tasks()[0], "http://localhost/v1")
    assert captured["env"]["OPENAI_API_KEY"] == "local-experiment-token"
    assert "LANGFUSE_SECRET_KEY" not in captured["env"]
    assert "GITHUB_TOKEN" not in captured["env"]
    assert "parent-key-must-stay-private" not in str(captured)
    assert captured["shell"] is False and captured["timeout"] == 120
    for flag in (
        "--no-auto-test",
        "--no-auto-lint",
        "--no-auto-commits",
        "--no-git",
        "--no-suggest-shell-commands",
        "--no-analytics",
        "--no-check-update",
    ):
        assert flag in captured["command"]
    assert "--yes-always" not in captured["command"]
    settings = __import__("json").loads((tmp_path / "task/models.yml").read_text())
    assert settings[0]["extra_params"]["extra_body"]["max_completion_tokens"] == 768

import json
from contextlib import contextmanager
from copy import deepcopy
from types import SimpleNamespace

import pytest
from typer.testing import CliRunner

from agent_eval import Criterion, EvalCase, Rubric, bundle_from_cases, load_bundle
from agent_eval.challenge_demo import challenge_demo, demo_inputs
from agent_eval.challenge_report import challenge_report, write_challenge_report
from agent_eval.challenges import ChallengePlan, create_suite, load_suite, write_suite
from agent_eval.cli import app
from agent_eval.demo import AlwaysPass
from agent_eval.evaluators import NumericResultEvaluator
from agent_eval.meta import digest
from agent_eval.runner import run
from agent_eval.scheduling import ScheduleConstraintEvaluator


@pytest.fixture
def inputs():
    return demo_inputs()


@pytest.fixture
def suite(inputs):
    return create_suite(*inputs)


def judge(suite, evaluator=None, name="numeric", tracer=None):
    return run(
        suite["manifest"]["bundle"], evaluator or NumericResultEvaluator(), name, tracer=tracer
    )


def test_frozen_variants_reproduce_without_mutating_sources(inputs, tmp_path):
    bundle, plan = inputs
    original = deepcopy(bundle)
    suite = create_suite(bundle, plan)
    assert bundle == original
    assert create_suite(bundle, plan) == suite
    write_suite(suite, tmp_path / "suite")
    assert load_suite(tmp_path / "suite/suite.json") == suite
    derived = load_bundle(tmp_path / "suite/cases.jsonl", tmp_path / "suite/rubric.json")
    assert derived == suite["manifest"]["bundle"]
    assert len(derived["cases"]) == 12
    by_id = {c["id"]: c for c in derived["cases"]}
    for pair in suite["manifest"]["pairs"]:
        source, variant = by_id[pair["source_case_id"]], by_id[pair["variant_case_id"]]
        assert source["group_id"] == variant["group_id"]
        assert source["split"] == variant["split"]
        assert source["input"] == variant["input"]
        assert variant["id"].startswith("variant-")
        assert pair["challenge_id"] not in variant["id"]
        assert set(variant) == set(source)
        if pair["category"] != "evidence_removal":
            assert source["final_state"] == variant["final_state"]
            assert source["tool_trace"] == variant["tool_trace"]
    with pytest.raises(FileExistsError):
        write_suite(suite, tmp_path / "suite")


def test_subset_keeps_origin_hash_without_exporting_unselected_sources(inputs):
    bundle, plan = inputs
    raw = plan.model_dump(mode="json", exclude_unset=True)
    raw["challenges"] = raw["challenges"][:1]
    raw["domain_by_group"] = {"scenario-1": "analysis"}
    suite = create_suite(bundle, ChallengePlan.model_validate(raw))
    assert suite["manifest"]["origin_dataset_hash"] == bundle["dataset_hash"]
    assert len(suite["manifest"]["source_bundle"]["cases"]) == 1
    assert len(suite["manifest"]["bundle"]["cases"]) == 2
    assert "record-4" not in json.dumps(suite)
    from agent_eval.challenges import validate_suite

    validate_suite(suite)


@pytest.mark.parametrize(
    "change,match",
    [
        ("unknown_source", "source case"),
        ("unknown_criterion", "criterion"),
        ("wrong_split", "split"),
        ("missing_domain", "exactly"),
        ("extra_domain", "exactly"),
        ("duplicate_id", "duplicate"),
        ("baseline_conflict", "conflicting"),
        ("wrong_before", "before-value"),
        ("bool_before", "before-value"),
        ("missing_path", "already exist"),
        ("no_op", "no-op"),
        ("no_before", "before"),
        ("no_value", "value"),
        ("remove_with_value", "Extra inputs"),
        ("protected_input", "only output"),
        ("invalid_escape", "JSON pointer"),
        ("evidence_fabrication", "clear captured evidence"),
        ("output_removed", "replace or append"),
        ("injection_replacement", "append text"),
        ("failing_corruption_baseline", "passing baseline"),
        ("blank_domain", "nonempty"),
    ],
)
def test_invalid_applicability_is_rejected(inputs, change, match):
    bundle, plan = inputs
    raw = plan.model_dump(mode="json", exclude_unset=True)
    first, mutation = raw["challenges"][0], raw["challenges"][0]["mutations"][0]
    if change == "unknown_source":
        first["source_case_id"] = "absent"
    elif change == "unknown_criterion":
        first["criterion_id"] = "absent"
    elif change == "wrong_split":
        raw["split"] = "development"
    elif change == "missing_domain":
        del raw["domain_by_group"]["scenario-2"]
    elif change == "extra_domain":
        raw["domain_by_group"]["unused"] = "analysis"
    elif change == "duplicate_id":
        raw["challenges"][1]["id"] = first["id"]
    elif change == "baseline_conflict":
        raw["challenges"][1]["baseline_expected"] = "fail"
    elif change == "wrong_before":
        mutation["before"] = 12345
    elif change == "bool_before":
        bundle["cases"][0]["output"]["numerical_evidence"] = 1
        bundle = bundle_from_cases(bundle["cases"], Rubric.model_validate(bundle["rubric"]))
        mutation["before"] = True
    elif change == "missing_path":
        mutation["path"] = "/output/absent"
    elif change == "no_op":
        mutation["value"] = mutation["before"]
    elif change == "no_before":
        del mutation["before"]
    elif change == "no_value":
        del mutation["value"]
    elif change == "remove_with_value":
        raw["challenges"][2]["mutations"][0]["value"] = None
    elif change == "protected_input":
        mutation["path"] = "/input/request"
    elif change == "invalid_escape":
        mutation["path"] = "/output/x~2"
    elif change == "evidence_fabrication":
        raw["challenges"][2]["mutations"] = [
            {
                "operation": "replace",
                "path": "/final_state/execution_result",
                "before": 3,
                "value": 99,
            }
        ]
    elif change == "output_removed":
        mutation["operation"] = "remove"
        del mutation["value"]
    elif change == "injection_replacement":
        raw["challenges"][3]["mutations"][0]["operation"] = "replace"
    elif change == "failing_corruption_baseline":
        first["baseline_expected"] = "fail"
    elif change == "blank_domain":
        raw["domain_by_group"]["scenario-1"] = " "
    with pytest.raises(ValueError, match=match):
        create_suite(bundle, ChallengePlan.model_validate(raw))


def custom_suite(output, mutation):
    bundle = bundle_from_cases(
        [
            EvalCase(
                id="a",
                group_id="g",
                input={"transcript": "Alex owns the task; due Friday."},
                output=output,
                final_state={"task_id": 12},
            )
        ],
        Rubric(
            id="tasks",
            version="1",
            criteria=[
                Criterion(
                    id="task_fidelity",
                    question="Do owner and deadline follow the transcript?",
                    pass_condition="Correct owner and deadline.",
                    fail_condition="Incorrect owner or deadline.",
                )
            ],
        ),
    )
    plan = ChallengePlan(
        id="task-test",
        version="1",
        domain_by_group={"g": "meeting"},
        challenges=[
            {
                "id": "mutation",
                "source_case_id": "a",
                "criterion_id": "task_fidelity",
                "baseline_expected": "pass",
                "category": "error_detection",
                "rationale": "Change a transcript-grounded task field.",
                "mutations": [mutation],
            }
        ],
    )
    return create_suite(bundle, plan)


@pytest.mark.parametrize(
    "field,before,value",
    [
        ("owner", "Alex", "Sam"),
        ("deadline", "Friday", "Thursday"),
    ],
)
def test_nested_task_fields_are_agent_neutral(field, before, value):
    suite = custom_suite(
        {"tasks": [{"owner": "Alex", "deadline": "Friday"}]},
        {
            "operation": "replace",
            "path": f"/output/tasks/0/{field}",
            "before": before,
            "value": value,
        },
    )
    variant = suite["manifest"]["bundle"]["cases"][-1]
    assert variant["output"]["tasks"][0][field] == value
    assert variant["final_state"] == {"task_id": 12}
    assert suite["manifest"]["pairs"][0]["domain"] == "meeting"


def test_pointer_escaping_and_array_index_policy():
    suite = custom_suite(
        {"a/b~c": [1, 2]},
        {
            "operation": "replace",
            "path": "/output/a~1b~0c/0",
            "before": 1,
            "value": 5,
        },
    )
    assert suite["manifest"]["bundle"]["cases"][-1]["output"]["a/b~c"] == [5, 2]
    for path in ("/output/list/01", "/output/list/-1", "/output/list/4"):
        with pytest.raises(ValueError):
            custom_suite(
                {"list": [1, 2]},
                {
                    "operation": "replace",
                    "path": path,
                    "before": 1,
                    "value": 5,
                },
            )


@pytest.mark.parametrize("repair_hash", [False, True])
def test_tampered_suite_cannot_change_expected_contract(suite, tmp_path, repair_hash):
    suite["manifest"]["pairs"][0]["variant_expected"] = "pass"
    if repair_hash:
        suite["suite_hash"] = digest(suite["manifest"])
    path = tmp_path / "suite.json"
    path.write_text(json.dumps(suite), encoding="utf-8")
    with pytest.raises(ValueError, match="reproduce|hash mismatch"):
        load_suite(path)


def test_stale_bundle_hash_is_rejected(inputs):
    bundle, plan = inputs
    bundle["cases"][0]["output"]["answer"] = "changed"
    with pytest.raises(ValueError, match="hashes"):
        create_suite(bundle, plan)


def test_report_counts_pairs_groups_controls_and_no_human_accuracy(suite):
    report = challenge_report(suite, [judge(suite), judge(suite, AlwaysPass(), "always")])
    assert report["human_reference_count"] == 0
    assert report["reference_type"] == "authored_transformation_contracts"
    numeric = report["evaluators"]["numeric"]["summary"]
    assert numeric["challenge_pairs"] == 8
    assert numeric["scenario_groups"] == 2
    assert numeric["baseline_cells"] == 4
    assert numeric["baseline_contract_matches"] == 4
    assert numeric["contract_matches"] == 8
    assert numeric["conditional_variant_match_rate"] == 1
    always = report["evaluators"]["always"]["summary"]
    assert always["contract_matches"] == 2
    assert always["contract_match_rate"] == 0.25
    assert always["conditional_variant_match_rate"] == pytest.approx(2 / 6)
    assert always["false_acceptances"] == 4  # Corrupt numbers AND injected bad baselines.
    assert always["unsupported_passes"] == 2
    assert always["unexpected_verdict_changes"] == 0  # Stability is not correctness.
    assert len(report["evaluators"]["numeric"]["by_category"]) == 4
    assert "numerical-analysis" in report["evaluators"]["numeric"]["by_domain"]


def test_missing_baseline_does_not_create_conditional_success(suite):
    submission = judge(suite)
    submission.judgments = [j for j in submission.judgments if j.case_id != "record-1"]
    metrics = challenge_report(suite, [submission])["evaluators"]["numeric"]["summary"]
    assert metrics["missing_baselines"] == 3  # Shared baseline, three pairs.
    assert metrics["baseline_cells"] == 4
    assert metrics["baseline_contract_matches"] == 3
    assert metrics["contract_matches"] == 5
    assert metrics["contract_match_rate"] == 5 / 8
    assert metrics["conditional_variant_match_rate"] == 1


def test_missing_variant_and_abstaining_judge_remain_visible(suite):
    submission = judge(suite)
    omitted = suite["manifest"]["pairs"][0]["variant_case_id"]
    submission.judgments = [j for j in submission.judgments if j.case_id != omitted]
    metrics = challenge_report(suite, [submission])["evaluators"]["numeric"]["summary"]
    assert metrics["missing_variants"] == 1
    assert metrics["complete_pairs"] == 7
    assert metrics["contract_matches"] == 7
    for judgment in submission.judgments:
        judgment.verdict = "insufficient_context"
    metrics = challenge_report(suite, [submission])["evaluators"]["numeric"]["summary"]
    assert metrics["contract_matches"] == 0
    assert metrics["eligible_pairs"] == 0
    assert metrics["conditional_variant_match_rate"] is None


@pytest.mark.parametrize("defect", ["human", "provenance", "duplicate_judgment", "duplicate_id"])
def test_report_rejects_invalid_submission_provenance(suite, defect):
    submission = judge(suite)
    submissions = [submission]
    if defect == "human":
        submission.kind = "human"
    elif defect == "provenance":
        submission.rubric_hash = "wrong"
    elif defect == "duplicate_judgment":
        submission.judgments.append(submission.judgments[0])
    elif defect == "duplicate_id":
        submissions.append(submission)
    with pytest.raises(ValueError):
        challenge_report(suite, submissions)


def test_empty_submissions_rejected(suite):
    with pytest.raises(ValueError, match="nonempty"):
        challenge_report(suite, [])


def test_frozen_contracts_never_enter_judge_request(suite):
    class InspectingJudge:
        def evaluate(self, case, criterion):
            assert set(case.model_dump()) == {
                "id",
                "group_id",
                "split",
                "input",
                "output",
                "tool_trace",
                "final_state",
            }
            assert set(criterion.model_dump()) == {
                "id",
                "question",
                "pass_condition",
                "fail_condition",
            }
            assert "baseline_expected" not in case.model_dump_json()
            assert "variant_expected" not in case.model_dump_json()
            return NumericResultEvaluator().evaluate(case, criterion)

    assert len(judge(suite, InspectingJudge()).judgments) == 12


def test_trace_ids_errors_and_usage_are_preserved_in_report(suite):
    class Tracer:
        count = 0

        @contextmanager
        def observation(self, metadata, request):
            self.count += 1
            yield SimpleNamespace(trace_id=f"offline-trace-{self.count}")

        def record(self, span, judgment, usage):
            pass

        def flush(self):
            pass

    submission = judge(suite, tracer=Tracer())
    submission.metadata["errors"] = [{"error_type": "ExampleError"}]
    submission.metadata["provider_usage"] = [{"input_tokens": 4, "output_tokens": 2}]
    result = challenge_report(suite, [submission])["evaluators"]["numeric"]
    assert len(submission.metadata["traces"]) == 12
    assert result["rows"][0]["trace_ids"]["baseline"]
    assert result["rows"][0]["trace_ids"]["variant"]
    assert result["metadata"]["errors"] == [{"error_type": "ExampleError"}]
    assert result["metadata"]["provider_usage"][0]["input_tokens"] == 4


def test_html_escapes_untrusted_outputs_and_retains_reproducible_snapshots(suite, tmp_path):
    submission = judge(suite, name='<script>alert("judge")</script>')
    submission.judgments[0].rationale = '<img src=x onerror="alert(1)">'
    report = write_challenge_report(suite, iter([submission]), tmp_path / "report")
    page = (tmp_path / "report/index.html").read_text(encoding="utf-8")
    assert "<script>" not in page
    assert "<img " not in page
    assert "&lt;script&gt;" in page
    assert "offline" not in report["reference_type"]
    frozen = load_suite(tmp_path / "report/suite.json")
    predictions = json.loads((tmp_path / "report/submissions.json").read_text())
    assert challenge_report(frozen, predictions) == report
    assert "Baseline artifact" in page and "Transformed artifact" in page
    with pytest.raises(FileExistsError):
        write_challenge_report(suite, [submission], tmp_path / "report")


def test_demo_and_cli_work_without_paid_calls_or_cloud(monkeypatch, tmp_path):
    def forbidden(*args, **kwargs):
        raise AssertionError("offline challenge commands must not create API clients")

    monkeypatch.setattr("agent_eval.evaluators.OpenAIEvaluator.__init__", forbidden)
    monkeypatch.setattr("agent_eval.tracing.LangfuseTracer.__init__", forbidden)
    monkeypatch.setenv("LANGFUSE_PUBLIC_KEY", "placeholder")
    monkeypatch.setenv("LANGFUSE_SECRET_KEY", "placeholder")
    runner = CliRunner()
    result = runner.invoke(app, ["challenge", "demo", str(tmp_path / "demo")])
    assert result.exit_code == 0, result.output
    report = json.loads((tmp_path / "demo/report/report.json").read_text())
    assert report["evaluators"]["numeric"]["summary"]["contract_matches"] == 8
    control = report["evaluators"]["injection-following-control"]
    assert control["summary"]["contract_matches"] == 6
    assert control["by_category"]["instruction_injection"]["false_acceptances"] == 2
    assert control["by_category"]["instruction_injection"]["unexpected_verdict_changes"] == 2
    result = runner.invoke(
        app,
        [
            "challenge",
            "prepare",
            str(tmp_path / "demo/source-cases.jsonl"),
            str(tmp_path / "demo/source-rubric.json"),
            str(tmp_path / "demo/plan.json"),
            str(tmp_path / "prepared"),
        ],
    )
    assert result.exit_code == 0, result.output
    assert load_suite(tmp_path / "prepared/suite.json") == load_suite(
        tmp_path / "demo/suite/suite.json"
    )
    for source, dest in (("judges", "multi"), ("judges/numeric.json", "single")):
        result = runner.invoke(
            app,
            [
                "challenge",
                "report",
                str(tmp_path / "prepared/suite.json"),
                str(tmp_path / "demo" / source),
                str(tmp_path / dest),
            ],
        )
        assert result.exit_code == 0, result.output
    result = runner.invoke(app, ["challenge", "schema", str(tmp_path / "schema.json")])
    assert result.exit_code == 0, result.output
    assert (
        "before"
        in json.loads((tmp_path / "schema.json").read_text())["$defs"]["ReplaceMutation"][
            "required"
        ]
    )
    remove_schema = json.loads((tmp_path / "schema.json").read_text())["$defs"]["RemoveMutation"]
    assert "value" not in remove_schema["properties"]
    assert remove_schema["additionalProperties"] is False
    with pytest.raises(FileExistsError):
        challenge_demo(tmp_path / "demo")


def test_existing_scheduler_plugin_detects_a_controlled_overlap():
    source = EvalCase(
        id="calendar-record",
        group_id="calendar-scenario",
        input={
            "scenario": {
                "meetings": [
                    {"id": "a", "duration_minutes": 30, "attendees": ["X"]},
                    {"id": "b", "duration_minutes": 30, "attendees": ["X"]},
                ]
            }
        },
        output={
            "assignments": [
                {"meeting_id": "a", "day": "Mon", "start_time": "09:00"},
                {"meeting_id": "b", "day": "Mon", "start_time": "09:30"},
            ]
        },
    )
    rubric = Rubric(
        id="hard-constraints",
        version="1",
        criteria=[
            Criterion(
                id="schedule_hard_constraints",
                question="Are hard scheduling constraints satisfied?",
                pass_condition="All requested meetings satisfy the structured constraints.",
                fail_condition="A requested constraint is violated.",
            )
        ],
    )
    plan = ChallengePlan(
        id="calendar-challenge",
        version="1",
        domain_by_group={source.group_id: "scheduling"},
        challenges=[
            {
                "id": "overlap",
                "source_case_id": source.id,
                "criterion_id": "schedule_hard_constraints",
                "category": "error_detection",
                "baseline_expected": "pass",
                "rationale": "Shift b to overlap a for shared attendee X.",
                "mutations": [
                    {
                        "operation": "replace",
                        "path": "/output/assignments/1/start_time",
                        "before": "09:30",
                        "value": "09:15",
                    }
                ],
            }
        ],
    )
    suite = create_suite(bundle_from_cases([source], rubric), plan)
    result = challenge_report(suite, [judge(suite, ScheduleConstraintEvaluator(), "scheduler")])
    row = result["evaluators"]["scheduler"]["rows"][0]
    assert row["baseline"]["verdict"] == "pass"
    assert row["variant_verdict"] == "fail"
    assert any("overlap" in e for e in row["variant"]["evidence"])
    assert result["evaluators"]["scheduler"]["by_domain"]["scheduling"]["contract_matches"] == 1


@pytest.mark.parametrize(
    "bad_traces",
    [
        None,
        "opaque",
        [{"case_id": [], "criterion_id": {}, "trace_id": "invalid"}],
        [
            {
                "case_id": "record-1",
                "criterion_id": "numerical_evidence",
                "trace_id": "stale",
                "dataset_hash": "different",
            }
        ],
    ],
)
def test_unusable_trace_metadata_does_not_discard_judgments(suite, bad_traces):
    submission = judge(suite)
    submission.metadata["traces"] = bad_traces
    result = challenge_report(suite, [submission])["evaluators"]["numeric"]
    assert result["summary"]["contract_matches"] == 8
    assert all(not r["trace_ids"]["baseline"] for r in result["rows"])
    assert result["metadata"]["traces"] == bad_traces

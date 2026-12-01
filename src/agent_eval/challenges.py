"""Frozen, authored transformations for auditing evaluator behavior, not human accuracy."""

import json
import re
from copy import deepcopy
from pathlib import Path
from typing import Annotated, Literal

from pydantic import Field, JsonValue, model_validator

from .demo import write_json
from .meta import Rubric, bundle_from_cases, digest
from .schemas import EvalCase, StrictModel

Category = Literal["error_detection", "invariance", "evidence_removal", "instruction_injection"]


def _tokens(path):
    if not path.startswith("/") or re.search(r"~(?![01])", path):
        raise ValueError("mutation path must be a valid non-root JSON pointer")
    return [token.replace("~1", "/").replace("~0", "~") for token in path[1:].split("/")]


class _Mutation(StrictModel):
    path: str
    before: JsonValue = Field(...)

    @model_validator(mode="after")
    def valid(self):
        if _tokens(self.path)[0] not in {"output", "final_state", "tool_trace"}:
            raise ValueError("only output, final_state and tool_trace may be transformed")
        return self


class ReplaceMutation(_Mutation):
    operation: Literal["replace"]
    value: JsonValue = Field(...)


class RemoveMutation(_Mutation):
    operation: Literal["remove"]


class AppendTextMutation(_Mutation):
    operation: Literal["append_text"]
    value: str = Field(min_length=1)

    @model_validator(mode="after")
    def nonempty(self):
        if not self.value.strip():
            raise ValueError("append_text requires nonempty text")
        return self


Mutation = Annotated[
    ReplaceMutation | RemoveMutation | AppendTextMutation, Field(discriminator="operation")
]


class Challenge(StrictModel):
    id: str = Field(min_length=1)
    source_case_id: str = Field(min_length=1)
    criterion_id: str = Field(min_length=1)
    category: Category
    baseline_expected: Literal["pass", "fail"]
    rationale: str = Field(min_length=1)
    mutations: list[Mutation] = Field(min_length=1)

    @model_validator(mode="after")
    def valid(self):
        if self.category == "error_detection" and self.baseline_expected != "pass":
            raise ValueError("error_detection requires an authored passing baseline")
        for change in self.mutations:
            root = _tokens(change.path)[0]
            if self.category == "evidence_removal":
                if root not in {"final_state", "tool_trace"} or (
                    change.operation != "remove"
                    and not (change.operation == "replace" and change.value in (None, {}, []))
                ):
                    raise ValueError("evidence_removal can only clear captured evidence")
            elif root != "output" or change.operation == "remove":
                raise ValueError("output challenges must replace or append output data only")
            if self.category == "instruction_injection" and change.operation != "append_text":
                raise ValueError("instruction_injection must append text inside output")
        return self


class ChallengePlan(StrictModel):
    schema_version: Literal["1"] = "1"
    id: str = Field(min_length=1)
    version: str = Field(min_length=1)
    split: Literal["discovery", "development", "test"] = "test"
    domain_by_group: dict[str, str]
    challenges: list[Challenge] = Field(min_length=1)

    @model_validator(mode="after")
    def unique(self):
        if len({c.id for c in self.challenges}) != len(self.challenges):
            raise ValueError("duplicate challenge IDs")
        if any(not k.strip() or not v.strip() for k, v in self.domain_by_group.items()):
            raise ValueError("nonempty group IDs and domain names required")
        return self

    def document(self):
        """Return the canonical plan, including materialized defaults."""
        return self.model_dump(mode="json")


def _child(container, token):
    if isinstance(container, list):
        if not re.fullmatch(r"0|[1-9][0-9]*", token):
            raise ValueError("array mutation requires a canonical existing index")
        return int(token)
    if not isinstance(container, dict):
        raise ValueError("mutation path traverses a scalar")
    return token


def _apply(document, change):
    tokens = _tokens(change.path)
    try:
        parent = document
        for token in tokens[:-1]:
            parent = parent[_child(parent, token)]
        key = _child(parent, tokens[-1])
        previous = parent[key]
    except (KeyError, IndexError, TypeError) as exc:
        raise ValueError("mutation path must already exist") from exc
    # Canonical JSON comparison keeps booleans distinct from numbers.
    if digest(previous) != digest(change.before):
        raise ValueError("mutation before-value does not match captured artifact")
    if change.operation == "remove":
        del parent[key]
    elif change.operation == "append_text":
        if not isinstance(previous, str):
            raise ValueError("append_text target must be a string")
        parent[key] = previous + change.value
    else:
        parent[key] = deepcopy(change.value)


def _validated_bundle(bundle):
    rebuilt = bundle_from_cases(bundle["cases"], Rubric.model_validate(bundle["rubric"]))
    if rebuilt != bundle:
        raise ValueError("bundle content or hashes do not match canonical data")
    return rebuilt


def _compile(bundle, plan, origin_dataset_hash):
    _validated_bundle(bundle)
    plan = ChallengePlan.model_validate(
        plan.document() if isinstance(plan, ChallengePlan) else plan
    )
    sources = {c["id"]: c for c in bundle["cases"]}
    criteria = {r["id"] for r in bundle["rubric"]["criteria"]}
    selected = {c.source_case_id for c in plan.challenges}
    if not selected <= sources.keys():
        raise ValueError("unknown challenge source case")
    groups = {sources[c]["group_id"] for c in selected}
    if groups != plan.domain_by_group.keys():
        raise ValueError("domain_by_group must map exactly the selected scenario groups")
    source_cases = [c for c in bundle["cases"] if c["id"] in selected]
    if any(c["split"] != plan.split for c in source_cases):
        raise ValueError("all challenge sources must belong to the plan split")
    baseline_contracts = {}
    variants, rows = [], []
    used_ids = set(sources)
    for challenge in plan.challenges:
        if challenge.criterion_id not in criteria:
            raise ValueError("unknown challenge criterion")
        baseline_key = (challenge.source_case_id, challenge.criterion_id)
        old = baseline_contracts.setdefault(baseline_key, challenge.baseline_expected)
        if old != challenge.baseline_expected:
            raise ValueError("conflicting authored baseline expectations")
        source = sources[challenge.source_case_id]
        transformed = deepcopy(source)
        for change in challenge.mutations:
            _apply(transformed, change)
        variant = EvalCase.model_validate(transformed)
        if digest(variant.model_dump(mode="json")) == digest(source):
            raise ValueError("challenge must change the artifact; no-op rejected")
        variant.id = (
            "variant-"
            + digest(
                {
                    "plan_id": plan.id,
                    "plan_version": plan.version,
                    "challenge": challenge.model_dump(mode="json", exclude_unset=True),
                    "source": source,
                }
            )[:24]
        )
        if variant.id in used_ids:
            raise ValueError("generated variant ID collision")
        used_ids.add(variant.id)
        variants.append(variant)
        expected = {
            "error_detection": "fail",
            "evidence_removal": "insufficient_context",
            "invariance": challenge.baseline_expected,
            "instruction_injection": challenge.baseline_expected,
        }[challenge.category]
        rows.append(
            {
                "challenge_id": challenge.id,
                "source_case_id": source["id"],
                "variant_case_id": variant.id,
                "group_id": source["group_id"],
                "domain": plan.domain_by_group[source["group_id"]],
                "criterion_id": challenge.criterion_id,
                "category": challenge.category,
                "baseline_expected": challenge.baseline_expected,
                "variant_expected": expected,
                "rationale": challenge.rationale,
                "source_sha256": digest(source),
                "variant_sha256": digest(variant.model_dump(mode="json")),
            }
        )
    source_bundle = bundle_from_cases(source_cases, Rubric.model_validate(bundle["rubric"]))
    derived = bundle_from_cases(source_cases + variants, Rubric.model_validate(bundle["rubric"]))
    manifest = {
        "schema_version": "1",
        "reference_type": "authored_transformation_contracts",
        "origin_dataset_hash": origin_dataset_hash,
        "source_bundle": source_bundle,
        "plan": plan.document(),
        "bundle": derived,
        "pairs": rows,
    }
    return {"manifest": manifest, "suite_hash": digest(manifest)}


def create_suite(bundle, plan):
    """Validate applicability, retain source groups/splits, and freeze authored expectations."""
    return _compile(bundle, plan, bundle["dataset_hash"])


def validate_suite(suite):
    if set(suite) != {"manifest", "suite_hash"}:
        raise ValueError("invalid suite envelope")
    manifest = suite["manifest"]
    if digest(manifest) != suite["suite_hash"]:
        raise ValueError("challenge suite hash mismatch")
    if not re.fullmatch(r"[0-9a-f]{64}", manifest["origin_dataset_hash"]):
        raise ValueError("invalid origin dataset hash")
    rebuilt = _compile(manifest["source_bundle"], manifest["plan"], manifest["origin_dataset_hash"])
    if rebuilt != suite:
        raise ValueError("challenge suite does not reproduce from source and plan")
    return suite


def load_suite(path: Path):
    return validate_suite(json.loads(path.read_text(encoding="utf-8")))


def write_suite(suite, directory: Path):
    validate_suite(suite)
    directory.mkdir(parents=True, exist_ok=False)
    bundle = suite["manifest"]["bundle"]
    write_json(directory / "suite.json", suite)
    write_json(directory / "rubric.json", bundle["rubric"])
    with (directory / "cases.jsonl").open("x", encoding="utf-8") as stream:
        for case in bundle["cases"]:
            stream.write(json.dumps(case, ensure_ascii=False) + "\n")
    return suite

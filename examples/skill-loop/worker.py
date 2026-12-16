"""Offline example. A tiny interpreter for a finite set of aggregation policies."""

import hashlib
import json
import sys
from pathlib import Path

EVENTS = "Count each completed event once."
JOBS = "Count each distinct job ID once if it has at least one completed event."
LAST = "Count a job ID only if its last event is completed."


def count(data, rule):
    events = data["events"]
    completed = [e["job"] for e in events if e["status"] == "completed"]
    if rule == EVENTS:
        return len(completed)
    if rule == JOBS:
        return len(set(completed))
    if rule == LAST:
        return list({e["job"]: e["status"] for e in events}.values()).count("completed")
    raise ValueError("unknown example policy")


def propose(feedback):
    examples = feedback["examples"]

    def errors(rule):
        return sum(
            count(e["input"], rule) != e["expected_output"]["numerical_evidence"] for e in examples
        )

    selected = min((EVENTS, JOBS, LAST), key=errors)
    return {
        "hypothesis": "Repeated completion events can inflate the job count.",
        "instructions": selected,
    }


def main():
    request = json.load(sys.stdin)
    if "examples" in request:
        result = propose(request)
    else:
        raw = Path(request["instruction_file"]).read_bytes()
        rule = (
            raw.decode().split("<!-- agent-eval:start -->")[1].split("<!-- agent-eval:end -->")[0]
        )
        result = {
            "loaded_sha256": hashlib.sha256(raw).hexdigest(),
            "output": {"numerical_evidence": count(request["input"], rule.strip())},
        }
    print(json.dumps(result))


if __name__ == "__main__":
    main()

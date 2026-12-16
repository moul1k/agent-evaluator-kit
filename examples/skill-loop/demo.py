"""Run from a source checkout with the kit installed. Keep the example skill pristine."""

import json
import shutil
import sys
from pathlib import Path

from agent_eval.cli import app


def main():
    if len(sys.argv) != 2:
        raise SystemExit("Usage: python examples/skill-loop/demo.py NEW_DIRECTORY")
    folder = Path(sys.argv[1])
    folder.mkdir(parents=True, exist_ok=False)
    source = Path(__file__).resolve().parent
    target = folder / "SKILL.md"
    shutil.copyfile(source / "SKILL.md", target)
    command = json.dumps([sys.executable, str(source / "worker.py")])
    app(
        args=[
            "improve",
            "run",
            str(source / "plan.json"),
            str(target),
            str(folder / "run"),
            "--agent-command",
            command,
            "--proposer-command",
            command,
            "--no-langfuse",
        ]
    )


if __name__ == "__main__":
    main()

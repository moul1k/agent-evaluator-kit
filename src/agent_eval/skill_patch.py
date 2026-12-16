"""Restrict each experiment to a marked section of one caller-selected Markdown file."""

import difflib
import hashlib
import json
import os
import stat
import tempfile
from pathlib import Path

from pydantic import Field

from .schemas import StrictModel

START = "<!-- agent-eval:start -->"
END = "<!-- agent-eval:end -->"


class Proposal(StrictModel):
    hypothesis: str = Field(min_length=1, max_length=1000)
    instructions: str = Field(min_length=1, max_length=4000)


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def read_target(path: Path) -> bytes:
    if path.suffix.lower() != ".md" or path.is_symlink() or not path.is_file():
        raise ValueError("select a regular Markdown file")
    return path.read_bytes()


def section(data: bytes):
    text = data.decode("utf-8")
    if text.count(START) != 1 or text.count(END) != 1 or text.index(START) >= text.index(END):
        raise ValueError("expected one ordered pair of agent-eval markers")
    left, rest = text.split(START)
    current, right = rest.split(END)
    return left + START, current.strip(), END + right


def revised(original: bytes, proposal: Proposal) -> bytes:
    left, old, right = section(original)
    new = proposal.instructions.strip().replace("\r\n", "\n")
    if (
        not new
        or new == old.replace("\r\n", "\n")
        or "<!--" in new
        or any(ord(ch) < 32 and ch not in "\n\t" for ch in new)
    ):
        raise ValueError("empty, unchanged or invalid instruction section")
    newline = "\r\n" if b"\r\n" in original else "\n"
    return (left + newline + new.replace("\n", newline) + newline + right).encode()


def save_patch(folder: Path, original: bytes, candidate: bytes, name: str):
    (folder / "candidate.md").write_bytes(candidate)
    patch = difflib.unified_diff(
        original.decode().splitlines(True),
        candidate.decode().splitlines(True),
        fromfile=f"a/{name}",
        tofile=f"b/{name}",
    )
    (folder / "change.diff").write_bytes("".join(patch).encode())


def promote(target: Path, folder: Path, *, rollback=False):
    """Apply a reviewed local run, or restore its original bytes if still current."""
    report = json.loads((folder / "decision.json").read_text(encoding="utf-8"))
    if report["decision"] != "review" or str(target.resolve()) != report["target"]:
        raise ValueError("run is ineligible or target differs")
    before = (folder / "baseline.md").read_bytes()
    after = (folder / "candidate.md").read_bytes()
    proposal = Proposal.model_validate_json((folder / "proposal.json").read_bytes())
    if (
        sha(before) != report["baseline_sha256"]
        or sha(after) != report["candidate_sha256"]
        or revised(before, proposal) != after
    ):
        raise ValueError("run artifacts changed")
    expected, updated = (after, before) if rollback else (before, after)
    if read_target(target) != expected:
        raise ValueError("target changed since evaluation")
    with tempfile.NamedTemporaryFile(dir=target.parent, delete=False) as stream:
        tmp = Path(stream.name)
        stream.write(updated)
    try:
        os.chmod(tmp, stat.S_IMODE(target.stat().st_mode))
        if read_target(target) != expected:
            raise ValueError("target changed during update")
        os.replace(tmp, target)
    finally:
        tmp.unlink(missing_ok=True)

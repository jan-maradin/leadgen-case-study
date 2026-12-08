"""Holdout lock for the scoring eval (excerpt from leadgen/evals/score.py).

``golden.yaml`` names each company's exact profile version, its split (``tune`` to tune on,
``holdout`` measured once at the end) and my blind label: ``call``, ``maybe`` or ``no``.
Labels are locked: the file must be committed, unchanged and complete before the eval is
allowed to call the model. This way, the holdout cannot be quietly edited after the results
have been seen.
"""

from __future__ import annotations

import subprocess
from pathlib import Path

# Defined elsewhere in the module: REPO_ROOT, LABELS, GoldenCompany, load_golden()


def label_problems(golden: dict[str, GoldenCompany]) -> list[str]:
    problems = []
    for g in golden.values():
        if g.label not in LABELS:
            problems.append(f"{g.domain}: no label")
        elif g.label in ("call", "no") and not g.note:
            problems.append(f"{g.domain}: label '{g.label}' needs a note")
        if g.split not in ("tune", "holdout"):
            problems.append(f"{g.domain}: unknown split '{g.split}'")
    return problems


def lock_problem(path: Path) -> str | None:
    """Why the labels are not locked yet, or None: committed, no local changes, complete."""
    if not path.exists():
        return f"{path} does not exist (run 'leadgen eval score-snapshot' first)"
    rel = path.relative_to(REPO_ROOT).as_posix()

    def git(*args: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(["git", *args], cwd=REPO_ROOT, capture_output=True, text=True)

    if git("ls-files", "--error-unmatch", rel).returncode != 0:
        return f"{rel} is not committed"
    if git("status", "--porcelain", "--", rel).stdout.strip():
        return f"{rel} has uncommitted changes"
    problems = label_problems(load_golden(path))
    if problems:
        return f"{rel}: {len(problems)} labels missing or incomplete ({problems[0]}, ...)"
    return None

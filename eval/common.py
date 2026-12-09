"""Shared helpers for the evaluation scripts."""

from __future__ import annotations

import csv
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

EVAL_DIR = ROOT / "eval"
REPORTS_DIR = EVAL_DIR / "reports"


def load_questions(path: Path) -> list[dict]:
    with open(path, encoding="utf-8", newline="") as f:
        return [{"id": str(r["id"]).strip(), "question": r["question"]} for r in csv.DictReader(f)]


def load_gold(path: Path) -> dict[str, dict]:
    with open(path, encoding="utf-8") as f:
        items = yaml.safe_load(f)
    return {str(g["id"]): g for g in items}

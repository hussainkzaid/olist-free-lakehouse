"""Combine the ML modules in src/ml/ into ONE file: src/ml_job/olist_ml_job.py

Why: on Databricks Free Edition, job machines sometimes fail to read workspace files (OSError 5).
A task that loads one file (plus a retry) is reliable; a task that imports 4-5 helper files is not.
The modules stay separate for tests and readability; the job runs the combined copy.

Run after changing anything in src/ml/:   python scripts/bundle_ml.py
(CI fails if the combined file is out of date.)

Usage of the combined file (job tasks):
    python olist_ml_job.py train --catalog olist
    python olist_ml_job.py score --catalog olist
    python olist_ml_job.py drift --catalog olist
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src" / "ml"
OUT = ROOT / "src" / "ml_job" / "olist_ml_job.py"

# dependency order; each module's main() is renamed so they can live in one file
MODULES = [("br_holidays", None), ("features", None), ("modeling", None), ("local_gold", None),
           ("train", "train_main"), ("score", "score_main"), ("monitor_drift", "drift_main")]
INTERNAL = "|".join(m for m, _ in MODULES)
IMPORT_RE = re.compile(rf"^\s*from ({INTERNAL}) import .*$")
HERE_BLOCK = re.compile(r"try:  # Databricks Python tasks.*?\nsys\.path\.insert\(0, str\(_HERE\)\)\n", re.S)

HEADER = '''"""GENERATED FILE - do not edit. Built by scripts/bundle_ml.py from src/ml/*.py.

All late-delivery ML code in one file, so a Databricks job task only has to read a single workspace file.
    python olist_ml_job.py train|score|drift --catalog olist
"""
from __future__ import annotations
'''

FOOTER = '''

# ---------------------------------------------------------------- entry point
COMMANDS = {"train": train_main, "score": score_main, "drift": drift_main}

if __name__ == "__main__":
    if len(sys.argv) < 2 or sys.argv[1] not in COMMANDS:
        sys.exit(f"usage: olist_ml_job.py {{{'|'.join(COMMANDS)}}} [options]")
    COMMANDS[sys.argv[1]](sys.argv[2:])
'''


def strip_module(name: str, main_name: str | None) -> str:
    code = (SRC / f"{name}.py").read_text(encoding="utf-8")
    code = HERE_BLOCK.sub("", code)
    code = code.replace("from __future__ import annotations\n", "")
    code = "\n".join(l for l in code.splitlines() if not IMPORT_RE.match(l))
    code = re.sub(r'\nif __name__ == "__main__":\n    main\(\)\n?', "\n", code)
    if main_name:
        code = re.sub(r"^def main\(", f"def {main_name}(", code, flags=re.M)
    return f"\n\n# {'-' * 64} from src/ml/{name}.py\n{code.strip()}\n"


def build() -> str:
    return HEADER + "".join(strip_module(n, m) for n, m in MODULES) + FOOTER


if __name__ == "__main__":
    OUT.parent.mkdir(parents=True, exist_ok=True)
    text = build()
    if "--check" in sys.argv:
        current = OUT.read_text(encoding="utf-8") if OUT.exists() else ""
        sys.exit(0 if current == text else f"{OUT} is out of date: run python scripts/bundle_ml.py")
    OUT.write_text(text, encoding="utf-8")
    print(f"wrote {OUT.relative_to(ROOT)} ({len(text.splitlines())} lines)")

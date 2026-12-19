#!/usr/bin/env python3
"""Validate resume YAML files against schema/resume.schema.json.

Usage: validate.py FILE [FILE ...]
Exits non-zero if any file fails. Syntax/style is checked separately by yamllint.
"""
import json
import sys
from pathlib import Path

import yaml
from jsonschema import Draft202012Validator

ROOT = Path(__file__).resolve().parent.parent
SCHEMA_PATH = ROOT / "schema" / "resume.schema.json"


def load_resume(path):
    """Parse a resume YAML file, returning (data, [errors])."""
    text = Path(path).read_text(encoding="utf-8")
    if not text.strip():
        return None, ["file is empty"]
    try:
        data = yaml.safe_load(text)
    except yaml.YAMLError as exc:
        return None, [f"YAML parse error: {exc}"]
    if not isinstance(data, dict):
        return None, ["top level must be a mapping of sections"]
    return data, []


def check(data):
    """Return a list of human-readable problems with parsed resume data."""
    schema = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
    validator = Draft202012Validator(schema)
    errors = []
    for err in sorted(validator.iter_errors(data), key=lambda e: list(e.absolute_path)):
        where = "/".join(str(p) for p in err.absolute_path) or "(root)"
        errors.append(f"{where}: {err.message}")
    if errors:
        return errors

    # Checks JSON Schema can't express: date ordering.
    for i, job in enumerate(data["employment-history"]):
        end = job["end-date"]
        if end != "Present" and end < job["start-date"]:
            errors.append(
                f"employment-history/{i}: end-date {end} is before start-date {job['start-date']}"
            )
    return errors


def main(argv):
    if not argv:
        print(__doc__, file=sys.stderr)
        return 2
    failed = False
    for path in argv:
        data, errors = load_resume(path)
        if not errors:
            errors = check(data)
        if errors:
            failed = True
            print(f"FAIL {path}")
            for e in errors:
                print(f"  - {e}")
                # GitHub Actions annotation
                print(f"::error file={path}::{e}")
        else:
            print(f"OK   {path}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

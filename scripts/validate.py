#!/usr/bin/env python3
"""Merge and validate resume variants against schema/resume.schema.json.

Usage: validate.py [VARIANT_DIR ...]   validate the given variants (default: all)
       validate.py --list              print every variant directory, one per line
       validate.py --matrix            print the CI build matrix as JSON (one entry per variant)

A variant is a directory in resume-inputs/ holding .yml files. Its files are merged
(in filename order) into one resume before validation; see merge().
Exits non-zero if any variant fails. Syntax/style is checked separately by yamllint.
"""
import json
import sys
from pathlib import Path

import yaml
from jsonschema import Draft202012Validator

ROOT = Path(__file__).resolve().parent.parent
SCHEMA_PATH = ROOT / "schema" / "resume.schema.json"
VARIANTS_DIR = ROOT / "resume-inputs"
CONTACT_FIELDS = ("email", "phone")  # values are "omit" or "<environment>:<variable/secret name>"


def yaml_files(directory):
    d = Path(directory)
    return sorted([*d.glob("*.yml"), *d.glob("*.yaml")])


def variant_dirs():
    """Directories in VARIANTS_DIR containing YAML, excluding dot-dirs."""
    if not VARIANTS_DIR.is_dir():
        return []
    return [d for d in sorted(VARIANTS_DIR.iterdir())
            if d.is_dir() and not d.name.startswith(".") and yaml_files(d)]


def load_yaml(path):
    """Parse one YAML file, returning (data, [errors])."""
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


def merge(base, extra, where, errors):
    """Merge extra into base: mappings merge by key, lists concatenate,
    and a scalar defined twice is an error."""
    for key, value in extra.items():
        path = f"{where}/{key}" if where else key
        if key not in base:
            base[key] = value
        elif isinstance(base[key], dict) and isinstance(value, dict):
            merge(base[key], value, path, errors)
        elif isinstance(base[key], list) and isinstance(value, list):
            base[key] = base[key] + value
        else:
            errors.append(f"{path}: defined in more than one file")


def load_variant(directory):
    """Merge every YAML file in a variant directory, returning (data, [errors])."""
    files = yaml_files(directory)
    if not files:
        return None, ["no .yml files found"]
    merged, errors = {}, []
    for f in files:
        data, errs = load_yaml(f)
        if errs:
            errors += [f"{f.name}: {e}" for e in errs]
            continue
        merge_errs = []
        merge(merged, data, "", merge_errs)
        errors += [f"{f.name}: {e}" for e in merge_errs]
    return (None if errors else merged), errors


def audience(data):
    return data["personal-info"].get("audience", "public")


def contact_refs(data):
    """Return {field: (environment, name)} for contact fields that aren't omitted."""
    pi = data["personal-info"]
    return {f: tuple(pi[f].split(":", 1)) for f in CONTACT_FIELDS if pi.get(f, "omit") != "omit"}


def environment(data):
    """The single GitHub environment a variant's references use, or "" if none."""
    envs = {env for env, _ in contact_refs(data).values()}
    return envs.pop() if len(envs) == 1 else ""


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

    # Checks JSON Schema can't express: one environment per variant, date ordering.
    envs = sorted({env for env, _ in contact_refs(data).values()})
    if len(envs) > 1:
        errors.append(f"personal-info: email/phone must use one environment, got {', '.join(envs)}")
    for i, job in enumerate(data["employment-history"]):
        end = job["end-date"]
        if end != "Present" and end < job["start-date"]:
            errors.append(
                f"employment-history/{i}: end-date {end} is before start-date {job['start-date']}"
            )
    return errors


def main(argv):
    if argv == ["--list"]:
        for d in variant_dirs():
            print(d.relative_to(ROOT).as_posix())
        return 0
    if argv == ["--matrix"]:
        include = []
        for d in variant_dirs():
            data, errors = load_variant(d)
            if errors or check(data):
                raise SystemExit(f"{d.name} is invalid; run validate.py for details")
            refs = contact_refs(data)
            include.append({"variant": d.name, "environment": environment(data), "audience": audience(data),
                            **{f"{f}_name": refs[f][1].upper() if f in refs else "" for f in CONTACT_FIELDS}})
        print(json.dumps(include))
        return 0
    dirs = [Path(a) for a in argv] or variant_dirs()
    if not dirs:
        print("no variant directories found", file=sys.stderr)
        return 1
    failed = False
    for d in dirs:
        data, errors = load_variant(d)
        errors = errors or check(data)
        if errors:
            failed = True
            print(f"FAIL {d.name}")
            for e in errors:
                print(f"  - {e}")
                print(f"::error file={VARIANTS_DIR.name}/{d.name}::{e}")  # GitHub Actions annotation
        else:
            print(f"OK   {d.name}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

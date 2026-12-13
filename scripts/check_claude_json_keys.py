#!/usr/bin/env python3
"""Compare docs/claude-json-keys.csv with ccacc and with a real ~/.claude.json.

    uv run --no-project python scripts/check_claude_json_keys.py [--config PATH | --no-config]

1. The CSV against ccacc: the account and dropped rows must match ACCOUNT_KEYS and
   DROPPED_KEYS, and each row's on_new must match what reset_account_state (ccacc new) does.
2. The CSV against ~/.claude.json: keys Claude Code writes that the CSV does not list yet.

Only key names are printed, never values. Exits 1 when anything differs.
"""

import argparse
import csv
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CSV_PATH = ROOT / "docs" / "claude-json-keys.csv"
CCACC_PATH = ROOT / "ccacc"

COLUMNS = ["key", "scope", "bound_to", "on_new", "category", "meaning", "meaning_basis"]
# scope: what ccacc does on a switch. bound_to: what the value itself belongs to -- the account
# (comes from the account, organization or subscription, or holds their IDs), this device
# (local IDs, install, paths, apps), none (preferences and habits), or unknown.
SCOPES = {"account", "dropped", "shared"}
BOUNDS = {"account", "device", "none", "unknown"}
ON_NEW = {"delete", "regenerate", "set-false", "reset-0", "reset-empty", "reset-now",
          "zero-values", "keep-project-mcp", "keep"}
BASES = {"observed", "name"}


def load_rows(path=CSV_PATH):
    """Read the CSV and return (rows, problems)."""
    problems = []
    with open(path, newline="") as handle:
        reader = csv.DictReader(handle)
        if reader.fieldnames != COLUMNS:
            return [], [f"CSV columns are {reader.fieldnames}, expected {COLUMNS}"]
        rows = list(reader)
    seen = set()
    for number, row in enumerate(rows, start=2):
        key = row["key"]
        if not key:
            problems.append(f"line {number}: empty key")
        if key in seen:
            problems.append(f"line {number}: {key} is listed twice")
        seen.add(key)
        for column, allowed in (("scope", SCOPES), ("bound_to", BOUNDS), ("on_new", ON_NEW),
                                ("meaning_basis", BASES)):
            if row[column] not in allowed:
                problems.append(f"line {number}: {key} has {column} {row[column]!r}")
        if not row["meaning"] or not row["category"]:
            problems.append(f"line {number}: {key} has no meaning or category")
        if row["scope"] == "shared" and row["on_new"] != "keep":
            problems.append(f"line {number}: shared key {key} must have on_new keep")
        if row["scope"] == "dropped" and row["on_new"] != "delete":
            problems.append(f"line {number}: dropped key {key} must have on_new delete")
        if row["scope"] == "shared" and row["bound_to"] in ("account", "unknown"):
            problems.append(f"line {number}: {key} is bound to {row['bound_to']} but shared; "
                            "it would carry one account's data into another")
    return rows, problems


def _json_list(source, name):
    match = re.search(rf"^{name}='(\[.*?\])'$", source, re.S | re.M)
    if not match:
        raise ValueError(f"{name} not found in ccacc")
    return json.loads(match.group(1))


def _function_body(source, name):
    match = re.search(rf"^{name}\(\) \{{\n(.*?)^\}}$", source, re.S | re.M)
    if not match:
        raise ValueError(f"{name}() not found in ccacc")
    return match.group(1)


def ccacc_handling(source):
    """Return (ACCOUNT_KEYS, DROPPED_KEYS, {key: on_new}) as ccacc implements them."""
    account = _json_list(source, "ACCOUNT_KEYS")
    dropped = _json_list(source, "DROPPED_KEYS")
    reset = _function_body(source, "reset_account_state")
    identity = _function_body(source, "new_identity")

    on_new = {}

    def put(key, action):
        if key in on_new and on_new[key] != action:
            raise ValueError(f"reset_account_state handles {key} twice ({on_new[key]}, {action})")
        on_new[key] = action

    deleted = re.search(r"\bdel\((.*?)\)\s*\n\s*\|", reset, re.S)
    if not deleted:
        raise ValueError("the del(...) list of reset_account_state not found")
    for key in re.findall(r"\.([A-Za-z_][A-Za-z0-9_]*)", deleted.group(1)):
        put(key, "delete")
    if re.search(r"with_entries\(select\(\.key as \$k \| \$dropped \| index\(\$k\) \| not\)\)", reset):
        for key in dropped:
            put(key, "delete")
    values = {"{}": "reset-empty", "0": "reset-0", "$now": "reset-now"}
    for key, value in re.findall(r'reset\("([A-Za-z0-9_]+)"; (\{\}|0|\$now)\)', reset):
        put(key, values[value])
    for key in re.findall(r'\bzero\("([A-Za-z0-9_]+)"\)', reset):
        put(key, "zero-values")
    for key in re.findall(r'has\("([A-Za-z0-9_]+)"\) then \.\1 \|= with_entries\(\.value = 0\)', reset):
        put(key, "zero-values")
    for key in re.findall(r"^\s*\| \.([A-Za-z0-9_]+) = false$", reset, re.M):
        put(key, "set-false")
    if re.search(r"^\s*\| \.projects = ", reset, re.M):
        put("projects", "keep-project-mcp")
    if re.search(r"\| \. \+ \$ids$", reset, re.M):
        for key in re.findall(r"\b([A-Za-z_]+): \$[a-z_]+", identity):
            put(key, "regenerate")
    return account, dropped, on_new


def check_ccacc(rows, source):
    """Differences between the CSV and ccacc, as readable lines."""
    problems = []
    account, dropped, on_new = ccacc_handling(source)
    by_scope = {scope: {row["key"] for row in rows if row["scope"] == scope} for scope in SCOPES}
    listed = {row["key"] for row in rows}

    for scope, keys, name in (("account", account, "ACCOUNT_KEYS"), ("dropped", dropped, "DROPPED_KEYS")):
        for key in sorted(set(keys) - by_scope[scope]):
            where = "missing from the CSV" if key not in listed else "not marked " + scope
            problems.append(f"{key} is in {name} but {where}")
        for key in sorted(by_scope[scope] - set(keys)):
            problems.append(f"{key} is marked {scope} in the CSV but is not in {name}")

    for row in rows:
        actual = on_new.get(row["key"], "keep")
        if row["on_new"] != actual:
            problems.append(f"{row['key']}: CSV says new does {row['on_new']}, ccacc does {actual}")
    for key in sorted(set(on_new) - listed):
        problems.append(f"{key}: ccacc new handles it ({on_new[key]}) but the CSV does not list it")
    for key in sorted(set(on_new) & by_scope["shared"]):
        problems.append(f"{key} is shared in the CSV but ccacc new changes it")
    return problems


def check_config(rows, config):
    """Return (keys in the config the CSV lacks, CSV keys the config lacks)."""
    listed = {row["key"] for row in rows}
    present = set(config)
    return sorted(present - listed), sorted(listed - present)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--config", type=Path, default=Path.home() / ".claude.json",
                        help="Claude Code config to compare (default: ~/.claude.json)")
    parser.add_argument("--no-config", action="store_true", help="only compare the CSV with ccacc")
    parser.add_argument("--absent", action="store_true", help="also list CSV keys the config does not have")
    args = parser.parse_args(argv)

    rows, problems = load_rows()
    if not problems:
        problems = check_ccacc(rows, CCACC_PATH.read_text())
    failed = bool(problems)
    if problems:
        print("CSV and ccacc differ:")
        for line in problems:
            print("  " + line)
    else:
        print(f"CSV and ccacc agree ({len(rows)} keys).")

    if not args.no_config and rows:
        config = json.loads(args.config.read_text())
        unknown, absent = check_config(rows, config)
        if unknown:
            failed = True
            print(f"{args.config} has {len(unknown)} key(s) the CSV does not list:")
            for key in unknown:
                print("  " + key)
        else:
            print(f"Every key in {args.config} is listed in the CSV.")
        print(f"{len(absent)} CSV key(s) are not in {args.config} right now.")
        if args.absent:
            for key in absent:
                print("  " + key)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())

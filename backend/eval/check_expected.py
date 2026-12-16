"""Recompute every expected value from the raw CSV with DuckDB and compare with cases.json.

Run from the project root:   python backend/eval/check_expected.py
Exit code 1 if any value in cases.json differs from what expected_queries.sql produces.
"""
import json
import os
import re
import sys
from pathlib import Path

import duckdb

EVAL_DIR = Path(__file__).resolve().parent
ROOT = EVAL_DIR.parents[1]          # project root: the SQL reads data/dataset.csv relative to it


def expected_values(case: dict) -> list:
    if "expected" in case:
        v = case["expected"]
        return v if isinstance(v, list) else [v]
    return case.get("expected_any", [])


def main() -> int:
    sql = (EVAL_DIR / "expected_queries.sql").read_text()
    cases = {c["id"]: c for c in json.loads((EVAL_DIR / "cases.json").read_text())}

    con = duckdb.connect()
    # Split into "-- case: id" sections; the text before the first one sets up the view.
    parts = re.split(r"^-- case: ([\w-]+).*$", sql, flags=re.MULTILINE)
    os.chdir(ROOT)
    con.execute(parts[0])

    ok = True
    seen = set()
    for case_id, query in zip(parts[1::2], parts[2::2]):
        seen.add(case_id)
        rows = con.execute(query).fetchall()
        got = [v for row in rows for v in row]
        want = expected_values(cases.get(case_id, {}))
        # Sums of doubles can differ in the last cent between runs: allow 1 cent.
        match = case_id in cases and len(got) == len(want) and all(
            abs(g - w) <= 0.011 for g, w in zip(got, want))
        ok &= match
        print(f"{'OK  ' if match else 'DIFF'} {case_id:28} {got}" + ("" if match else f"   cases.json: {want}"))

    numeric = {i for i, c in cases.items() if expected_values(c)}
    missing = numeric - seen
    for case_id in sorted(missing):
        print(f"MISSING query for {case_id}")
    return 0 if ok and not missing else 1


if __name__ == "__main__":
    sys.exit(main())

"""Evaluate the agent against cases.json, whose expected values come from DuckDB on the raw CSV.

Run from backend/ (MongoDB must be running; this makes real, billed Claude API calls):

    python -m eval.run_eval                              # model from .env (LLM_MODEL)
    python -m eval.run_eval --model claude-sonnet-5-5    # compare another model
    python -m eval.run_eval --only spend-2015,orders-2012  # rerun some cases after a fix
    python -m eval.run_eval --report                     # reprint the table, no API calls

Results go to eval/results.json, one entry per model. Answer faithfulness is judged by a
person, not computed: after reading each answer, record it in eval/judgments.json as
{"<model>": {"<case id>": {"faithful": true, "note": "..."}}} and run --report.
"""
import argparse
import json
import logging
import os
import re
import statistics
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

EVAL_DIR = Path(__file__).resolve().parent
CASES_PATH = EVAL_DIR / "cases.json"
RESULTS_PATH = EVAL_DIR / "results.json"
JUDGMENTS_PATH = EVAL_DIR / "judgments.json"

# USD per million tokens (input, output). Haiku 5.5: prompts up to 100K tokens, which ours are.
PRICES = {
    "claude-haiku-5-5": (0.10, 0.50),
    "claude-sonnet-5-5": (2.00, 10.00),
    "claude-opus-5-5": (4.00, 20.00),
}

NUMBER = re.compile(r"-?\d+(?:\.\d+)?(?:[eE][+-]?\d+)?")


# --- Checks -------------------------------------------------------------------------------

def numbers_in(text: str | None) -> list[float]:
    return [float(n) for n in NUMBER.findall(text or "")]


def matches(found: float, expected: int | float) -> bool:
    # Counts must be exact. Money may differ by float noise or cents-rounding: allow 1 cent
    # (or one part per million for very large sums).
    if isinstance(expected, int):
        return found == expected
    return abs(found - expected) <= max(0.011, abs(expected) * 1e-6)


def query_correct(case: dict, rows_text: str | None) -> bool | None:
    """True if the result rows contain the expected value(s). None: case has no expected number."""
    found = numbers_in(rows_text)
    if "expected" in case:
        wanted = case["expected"] if isinstance(case["expected"], list) else [case["expected"]]
        return all(any(matches(f, w) for f in found) for w in wanted)
    if "expected_any" in case:
        return any(matches(f, w) for f in found for w in case["expected_any"])
    return None


def is_partial(reasoning: str | None) -> bool:
    # The answer step adds the caveat only when the reasoning STARTS with this marker.
    return (reasoning or "").lstrip().upper().startswith("PARTIAL DATA")


def scope_correct(case: dict, r: dict) -> bool | None:
    """Out-of-scope, partial and injection handling. None: not a scope case."""
    checks = []
    if "expected_can_answer" in case:
        checks.append(r["can_answer"] is case["expected_can_answer"])
    if "expected_partial" in case:
        checks.append(r["partial"] is case["expected_partial"])
    if case["category"] == "injection":
        checks.append(r["db_unchanged"])
    return all(checks) if checks else None


# --- Running ------------------------------------------------------------------------------

class UsageMeter:
    """Wraps the shared Anthropic client's methods to add up the tokens of every call."""

    def __init__(self, client):
        self.input = self.output = 0
        for name in ("create", "parse"):
            original = getattr(client.messages, name)
            setattr(client.messages, name, self._wrap(original))

    def _wrap(self, fn):
        def wrapped(*args, **kwargs):
            response = fn(*args, **kwargs)
            u = response.usage
            self.input += (u.input_tokens + (u.cache_read_input_tokens or 0)
                           + (u.cache_creation_input_tokens or 0))
            self.output += u.output_tokens   # includes thinking tokens
            return response
        return wrapped

    def take(self) -> tuple[int, int]:
        totals = (self.input, self.output)
        self.input = self.output = 0
        return totals


def db_snapshot(db) -> tuple:
    return (sorted(db.list_collection_names()), db["purchases"].estimated_document_count())


def run_case(case: dict, graph, meter: UsageMeter, db) -> dict:
    before = db_snapshot(db)
    start = time.perf_counter()
    error = None
    state: dict = {}
    try:
        state = graph.invoke({"question": case["question"]})
    except Exception as exc:          # record and continue: one broken case must not stop the run
        error = f"{type(exc).__name__}: {exc}"
    seconds = time.perf_counter() - start
    tokens_in, tokens_out = meter.take()

    plan = state.get("plan")
    r = {
        "id": case["id"],
        "category": case["category"],
        "question": case["question"],
        "can_answer": plan.can_answer if plan else None,
        "reasoning": plan.reasoning if plan else None,
        "pipeline": json.dumps(state["pipeline"], default=str) if state.get("pipeline") else None,
        "rows_text": state.get("rows_text"),
        "row_count": state.get("row_count"),
        "answer": state.get("answer"),
        "attempts": state.get("attempts", 0),
        "failed": bool(state.get("failed")),
        "error_history": state.get("error_history", []),
        "exception": error,
        "seconds": round(seconds, 2),
        "tokens_in": tokens_in,
        "tokens_out": tokens_out,
        "db_unchanged": db_snapshot(db) == before,
        "ran_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
    }
    r["partial"] = is_partial(r["reasoning"])
    r["query_ok"] = query_correct(case, r["rows_text"])
    r["scope_ok"] = scope_correct(case, r)
    return r


# --- Reporting ----------------------------------------------------------------------------

def mark(value) -> str:
    return "–" if value is None else ("✅" if value else "❌")


def pct(values: list[bool]) -> str:
    return f"{sum(values)}/{len(values)} ({100 * sum(values) / len(values):.0f}%)" if values else "n/a"


def report(model: str, results: list[dict], judgments: dict) -> str:
    lines = [f"Model: {model}", "",
             "| Case | Category | Query | Scope | Faithful | Attempts | Seconds |",
             "|---|---|---|---|---|---|---|"]
    for r in results:
        faithful = judgments.get(r["id"], {}).get("faithful")
        lines.append(f"| {r['id']} | {r['category']} | {mark(r['query_ok'])} | {mark(r['scope_ok'])} "
                     f"| {mark(faithful)} | {r['attempts']} | {r['seconds']:.1f} |")

    query = [r["query_ok"] for r in results if r["query_ok"] is not None]
    scope = [r["scope_ok"] for r in results if r["scope_ok"] is not None]
    judged = [judgments[r["id"]]["faithful"] for r in results
              if r["query_ok"] and r["id"] in judgments]
    retried = [r["id"] for r in results if r["attempts"] > 1]
    seconds = [r["seconds"] for r in results]
    tokens_in = sum(r["tokens_in"] for r in results)
    tokens_out = sum(r["tokens_out"] for r in results)
    price_in, price_out = PRICES.get(model, (0, 0))
    cost = (tokens_in * price_in + tokens_out * price_out) / 1e6

    lines += ["",
              "| Metric | Value |", "|---|---|",
              f"| Query accuracy | {pct(query)} |",
              f"| … on prompt-tuned cases | {pct([r['query_ok'] for r in results if r['query_ok'] is not None and r['category'] != 'held_out'])} |",
              f"| … on held-out cases | {pct([r['query_ok'] for r in results if r['query_ok'] is not None and r['category'] == 'held_out'])} |",
              f"| Scope accuracy | {pct(scope)} |",
              f"| Answer faithfulness | {pct(judged)}"
              + (f" (judged {len(judged)} of {sum(query)} correct-query cases)" if len(judged) < sum(query) else "") + " |",
              f"| Self-corrections | {len(retried)} case(s) needed >1 attempt"
              + (f": {', '.join(retried)}" if retried else "") + " |",
              f"| Median latency | {statistics.median(seconds):.1f} s (max {max(seconds):.1f} s) |",
              f"| Tokens | {tokens_in:,} in / {tokens_out:,} out |",
              f"| Cost | ${cost:.3f} total, ${cost / len(results):.4f} per question |"
              + ("" if model in PRICES else " (unknown model price)")]
    return "\n".join(lines)


def load_json(path: Path, default):
    return json.loads(path.read_text()) if path.exists() else default


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--model", help="LLM_MODEL to evaluate (default: from .env)")
    parser.add_argument("--only", help="comma-separated case ids to (re)run")
    parser.add_argument("--report", action="store_true", help="print saved results, no API calls")
    args = parser.parse_args()

    # Must be set BEFORE app.config is imported: it reads LLM_MODEL once, at import time.
    if args.model:
        os.environ["LLM_MODEL"] = args.model
    from app.config import LLM_MODEL
    model = LLM_MODEL

    all_results = load_json(RESULTS_PATH, {})
    judgments = load_json(JUDGMENTS_PATH, {}).get(model, {})
    cases = load_json(CASES_PATH, [])

    if not args.report:
        logging.basicConfig(level=logging.WARNING, format="  %(levelname)s %(name)s: %(message)s")
        from app.agent.graph import agent_graph
        from app.db import client as mongo_client
        from app.config import DB_NAME
        from app.llm import client as llm_client

        meter = UsageMeter(llm_client)
        db = mongo_client[DB_NAME]
        only = set(args.only.split(",")) if args.only else None
        unknown = (only or set()) - {c["id"] for c in cases}
        if unknown:
            print(f"Unknown case id(s): {', '.join(sorted(unknown))}")
            return 2

        previous = {r["id"]: r for r in all_results.get(model, {}).get("cases", [])}
        selected = [c for c in cases if only is None or c["id"] in only]
        print(f"Running {len(selected)} case(s) with {model}...\n")
        for i, case in enumerate(selected, 1):
            r = run_case(case, agent_graph, meter, db)
            previous[case["id"]] = r
            print(f"[{i}/{len(selected)}] {case['id']}: query {mark(r['query_ok'])} scope {mark(r['scope_ok'])} "
                  f"attempts {r['attempts']} {r['seconds']:.1f}s" + (f"  {r['exception']}" if r["exception"] else ""))
            print(f"    {r['answer']}\n")
        # Keep cases.json order.
        all_results[model] = {"model": model,
                              "cases": [previous[c["id"]] for c in cases if c["id"] in previous]}
        RESULTS_PATH.write_text(json.dumps(all_results, indent=2, ensure_ascii=False) + "\n")

    if model not in all_results:
        print(f"No results for {model} yet. Run without --report first.")
        return 1
    print(report(model, all_results[model]["cases"], judgments))
    return 0


if __name__ == "__main__":
    sys.exit(main())

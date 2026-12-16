"""Check an LLM-generated pipeline before it touches MongoDB.

The pipeline is untrusted input. We use an ALLOWLIST of stages (anything not
listed is rejected), plus a scan of every nested key for operators that can
write data, run JavaScript or read other collections.
Run the self-test from backend/:   python -m app.agent.validator
"""
from collections.abc import Iterator
from typing import Any

ALLOWED_STAGES = {
    "$match", "$group", "$sort", "$limit", "$project", "$count",
    "$unwind", "$addFields", "$set", "$sortByCount",
}
FORBIDDEN_OPERATORS = {
    "$out", "$merge",                          # write to a collection
    "$where", "$function", "$accumulator",     # run server-side JavaScript
    "$lookup", "$unionWith",                   # read other collections
}
MAX_STAGES = 20
MAX_ROWS = 50


class UnsafePipelineError(ValueError):
    """The generated pipeline failed validation."""


def _find_keys(obj: Any) -> Iterator[str]:
    """Yield every dict key at any depth of nested dicts and lists."""
    if isinstance(obj, dict):
        for key, value in obj.items():
            yield key
            yield from _find_keys(value)
    elif isinstance(obj, list):
        for item in obj:
            yield from _find_keys(item)


def _is_safe_limit(stage: dict) -> bool:
    value = stage.get("$limit")
    # bool is a subclass of int in Python, so rule it out explicitly.
    return isinstance(value, int) and not isinstance(value, bool) and 0 < value <= MAX_ROWS


def validate_pipeline(pipeline: Any) -> list[dict]:
    """Return a safe copy of the pipeline, or raise UnsafePipelineError."""
    # Rule 1: a list of 1 to MAX_STAGES stages.
    if not isinstance(pipeline, list):
        raise UnsafePipelineError(f"Pipeline must be a list, got {type(pipeline).__name__}")
    if not 1 <= len(pipeline) <= MAX_STAGES:
        raise UnsafePipelineError(f"Pipeline must have 1 to {MAX_STAGES} stages, got {len(pipeline)}")

    for i, stage in enumerate(pipeline):
        # Rule 2: each stage is a dict with exactly one key.
        if not isinstance(stage, dict) or len(stage) != 1:
            raise UnsafePipelineError(f"Stage {i} must be a dict with exactly one key: {stage!r}")
        # Rule 3: that key is on the allowlist.
        (name,) = stage
        if name not in ALLOWED_STAGES:
            raise UnsafePipelineError(f"Stage {i} uses a stage that is not allowed: {name}")

    # Rule 4: forbidden operators at any depth ($where can hide inside $match).
    found = FORBIDDEN_OPERATORS.intersection(_find_keys(pipeline))
    if found:
        raise UnsafePipelineError(f"Pipeline uses forbidden operators: {sorted(found)}")

    # Rule 5: always end with a $limit of at most MAX_ROWS, enforced here, not just in the prompt.
    safe = list(pipeline)
    if not _is_safe_limit(safe[-1]):
        safe.append({"$limit": MAX_ROWS})
    return safe


if __name__ == "__main__":
    from datetime import datetime

    bad = [
        "not a list",
        [],
        [{"$out": "hacked"}],
        [{"$match": {"$where": "sleep(5000)"}}],
        [{"$match": {}, "$limit": 5}],                       # two keys in one stage
        [{"$addFields": {"x": {"$function": {"body": "...", "args": [], "lang": "js"}}}}],
        [{"$match": {}}] * 21,                               # too many stages
        [{"$lookup": {"from": "users", "as": "u"}}],         # not on the allowlist
        [{"$group": {"_id": None, "x": {"$accumulator": {}}}}],
    ]
    for p in bad:
        try:
            validate_pipeline(p)
            print("FAIL  accepted:", repr(p)[:70])
        except UnsafePipelineError as e:
            print("ok    rejected:", e)

    # A real pipeline from 5a, already ending in a safe $limit: must pass unchanged.
    real = [
        {"$match": {"creation_date": {"$gte": datetime(2014, 1, 1), "$lt": datetime(2014, 2, 1)}}},
        {"$group": {"_id": {"department": "$department", "po_number": "$po_number"}}},
        {"$count": "orders"},
        {"$limit": 1},
    ]
    print("ok    unchanged" if validate_pipeline(real) == real else "FAIL  real pipeline was changed")

    for p in ([{"$match": {}}], [{"$match": {}}, {"$limit": 500}], [{"$limit": True}]):
        out = validate_pipeline(p)
        print("ok    appended $limit 50" if out[-1] == {"$limit": MAX_ROWS} and len(out) == len(p) + 1
              else f"FAIL  {out}")

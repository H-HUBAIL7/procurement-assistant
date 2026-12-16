"""Question -> MongoDB aggregation pipeline, using Claude with structured output.

Run from inside backend/:   python -m app.agent.query_generator
"""
from bson import json_util
from pydantic import BaseModel

from app.agent.prompts import SYSTEM_PROMPT
from app.agent.validator import UnsafePipelineError
from app.config import LLM_MODEL
from app.llm import client


class QueryPlan(BaseModel):
    reasoning: str          # FIRST: the model plans before writing the pipeline
    can_answer: bool
    # Shown to the user when can_answer is false; "" otherwise. LLM text, so the frontend
    # renders it with textContent like every other answer.
    user_message: str
    pipeline_json: str


class PipelineJSONError(UnsafePipelineError):
    """pipeline_json could not be parsed. Keeps the raw text so a retry can show it to the model."""

    def __init__(self, message: str, pipeline_json: str):
        super().__init__(message)
        self.pipeline_json = pipeline_json


def build_user_message(question: str, error_history: list[dict] | None = None) -> str:
    """The question alone on the first attempt. On a retry, also EVERY earlier failed attempt
    (pipeline + error), so the model doesn't reintroduce a mistake it already fixed."""
    if not error_history:
        return question
    attempts = "\n\n".join(
        f"Attempt {i}:\n{entry['pipeline_json'] or '(none)'}\nFailed with: {entry['error']}"
        for i, entry in enumerate(error_history, start=1)
    )
    return (
        f"{question}\n\n"
        f"Your earlier pipelines for this question failed:\n\n{attempts}\n\n"
        "Return a corrected plan for the original question that avoids ALL of these errors."
    )


def generate_pipeline(
    question: str,
    error_history: list[dict] | None = None,
) -> tuple[QueryPlan, list[dict]]:
    """Ask the model for a pipeline. Returns the plan and the parsed pipeline
    ([] when the model says it can't answer). Does NOT validate the pipeline.
    On a retry, pass error_history: one {"pipeline_json", "error"} dict per failed attempt."""
    response = client.messages.parse(
        model=LLM_MODEL,
        max_tokens=4096,
        system=SYSTEM_PROMPT,
        messages=[{"role": "user", "content": build_user_message(question, error_history)}],
        output_format=QueryPlan,
    )
    plan = response.parsed_output
    if plan is None:
        # Refusal or cut off by max_tokens: there is no valid JSON to read.
        raise RuntimeError(f"No structured output (stop_reason={response.stop_reason})")

    if not plan.can_answer:
        return plan, []

    # json_util.loads, not json.loads: it turns {"$date": "..."} into a real datetime.
    # Shape checks (is it a list? allowed stages?) belong to validate_pipeline.
    try:
        pipeline = json_util.loads(plan.pipeline_json)
    except ValueError as exc:   # json.JSONDecodeError is a ValueError
        raise PipelineJSONError(f"Pipeline is not valid JSON: {exc}", plan.pipeline_json) from exc
    return plan, pipeline


if __name__ == "__main__":
    from app.db import get_collection

    for q in ["How many orders were created in January 2014?",
              "Which quarter had the highest spending?",
              "Top 5 suppliers for Caltrans by total spending",
              "How many orders in January 2024?",
              "What was the total spending in 2015?",                    # partial period
              "How much did the Department of Technology spend in total?",  # renamed department
              ]:
        plan, pipeline = generate_pipeline(q)
        print(f"\n=== {q}")
        print("  REASONING:", plan.reasoning)
        print("  CAN_ANSWER:", plan.can_answer)
        print("  PIPELINE:", pipeline)
        if pipeline:
            print("  RESULT:", list(get_collection().aggregate(pipeline)))

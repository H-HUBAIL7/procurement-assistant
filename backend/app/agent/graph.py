"""The agent as a LangGraph graph: generate -> validate -> execute -> answer, with retries.

Design rule: NODES do the work (LLM calls, database calls) and return only the fields
they change. ROUTERS only read the state and return the next node's name.

Error handling:
- Errors the LLM can fix (bad JSON, unsafe pipeline, MongoDB rejecting the query) are stored
  in state["error"] and fed back to the model on the next attempt, up to MAX_ATTEMPTS.
- Errors it can't fix (database down, Claude API down) are NOT caught: the exception stops
  the graph at once, and the route turns it into a 503. A new pipeline won't start MongoDB.

Print the diagram:   python -m app.agent.graph
"""
import logging
from typing import TypedDict

from langgraph.graph import END, START, StateGraph
from pymongo.errors import OperationFailure

from app.agent.answer import generate_answer, serialize_rows
from app.agent.query_generator import PipelineJSONError, QueryPlan, generate_pipeline
from app.agent.validator import UnsafePipelineError, validate_pipeline
from app.db import get_collection

logger = logging.getLogger(__name__)

MAX_ATTEMPTS = 3

OUT_OF_SCOPE_ANSWER = (
    "This question cannot be answered from the available data, which covers California "
    "state purchase orders created between July 2, 2012 and June 30, 2015."
)


class AgentState(TypedDict, total=False):
    question: str
    plan: QueryPlan | None
    pipeline_json: str | None  # raw text of the current attempt
    pipeline: list | None       # parsed, and after validate_node: the safe pipeline
    rows_text: str | None
    row_count: int
    truncated: bool
    error: str | None           # fixable error of the current attempt
    error_history: list[dict]   # every failed attempt: {"pipeline_json", "error"}, fed back to the LLM
    attempts: int
    failed: bool                # True when all attempts were used up
    answer: str | None


# --- Nodes: do the work, return only the fields they change ---------------------------

def generate_node(state: AgentState) -> dict:
    attempts = state.get("attempts", 0) + 1
    try:
        plan, pipeline = generate_pipeline(state["question"], state.get("error_history"))
    except PipelineJSONError as exc:
        return {"error": str(exc), "pipeline_json": exc.pipeline_json, "attempts": attempts}
    logger.info("attempt %d: generated %s", attempts, plan.pipeline_json)
    return {"plan": plan, "pipeline": pipeline, "pipeline_json": plan.pipeline_json,
            "attempts": attempts, "error": None}


def validate_node(state: AgentState) -> dict:
    try:
        return {"pipeline": validate_pipeline(state["pipeline"])}
    except UnsafePipelineError as exc:
        return {"error": f"UnsafePipelineError: {exc}"}


def execute_node(state: AgentState) -> dict:
    try:
        # maxTimeMS: MongoDB itself kills the query after 10 s. A second net, separate from the validator.
        rows = list(get_collection().aggregate(state["pipeline"], maxTimeMS=10_000))
    except OperationFailure as exc:
        # MongoDB is up but rejected this query (bad operator, too slow, result too large):
        # a different pipeline can fix that. Connection errors are not caught here on purpose.
        # errmsg is MongoDB's own short message; str(exc) adds a long "full error" dump.
        reason = (exc.details or {}).get("errmsg", str(exc))
        return {"error": f"MongoDB rejected the pipeline: {reason}"}
    rows_text, truncated = serialize_rows(rows)
    return {"rows_text": rows_text, "row_count": len(rows), "truncated": truncated}


def answer_node(state: AgentState) -> dict:
    answer = generate_answer(state["question"], state["plan"], state["rows_text"],
                             state["row_count"], state["truncated"])
    return {"answer": answer}


def out_of_scope_node(state: AgentState) -> dict:
    # The model's own one-sentence reason; the fixed text is only a fallback if it left it empty.
    return {"answer": state["plan"].user_message.strip() or OUT_OF_SCOPE_ANSWER}


def retry_check_node(state: AgentState) -> dict:
    # Every failed attempt passes through here: log it and add it to the history.
    logger.warning("attempt %d of %d failed: %s", state["attempts"], MAX_ATTEMPTS, state["error"])
    entry = {"pipeline_json": state.get("pipeline_json"), "error": state["error"]}
    # A new list, not .append(): nodes return changes instead of mutating the state.
    return {"error_history": state.get("error_history", []) + [entry]}


def fail_node(state: AgentState) -> dict:
    logger.error("giving up after %d attempts: %s", state["attempts"], state["error"])
    return {"failed": True}


# --- Routers: read the state, return the next node's name ------------------------------

def route_after_generate(state: AgentState) -> str:
    if state.get("error"):
        return "retry_check"
    if not state["plan"].can_answer:
        return "out_of_scope"
    return "validate"


def route_after_validate(state: AgentState) -> str:
    return "retry_check" if state.get("error") else "execute"


def route_after_execute(state: AgentState) -> str:
    return "retry_check" if state.get("error") else "answer"


def route_after_retry_check(state: AgentState) -> str:
    return "generate" if state["attempts"] < MAX_ATTEMPTS else "fail"


# --- Graph ------------------------------------------------------------------------------

builder = StateGraph(AgentState)
builder.add_node("generate", generate_node)
builder.add_node("validate", validate_node)
builder.add_node("execute", execute_node)
builder.add_node("answer", answer_node)
builder.add_node("out_of_scope", out_of_scope_node)
builder.add_node("retry_check", retry_check_node)
builder.add_node("fail", fail_node)

builder.add_edge(START, "generate")
# The lists name every possible destination, so the diagram can draw the branches.
builder.add_conditional_edges("generate", route_after_generate, ["out_of_scope", "retry_check", "validate"])
builder.add_conditional_edges("validate", route_after_validate, ["retry_check", "execute"])
builder.add_conditional_edges("execute", route_after_execute, ["retry_check", "answer"])
builder.add_conditional_edges("retry_check", route_after_retry_check, ["generate", "fail"])
builder.add_edge("answer", END)
builder.add_edge("out_of_scope", END)
builder.add_edge("fail", END)

agent_graph = builder.compile()


if __name__ == "__main__":
    print(agent_graph.get_graph().draw_mermaid())

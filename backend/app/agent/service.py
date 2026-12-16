"""The whole question -> answer flow. Routes call answer_question() and nothing else;
the flow itself lives in graph.py."""
from bson import json_util

from app.agent.graph import agent_graph


class QueryFailedError(Exception):
    """Every attempt to build a working pipeline failed."""


def answer_question(question: str) -> dict:
    state = agent_graph.invoke({"question": question, "attempts": 0})
    if state.get("failed"):
        raise QueryFailedError(state["error"])
    plan = state.get("plan")
    pipeline = state.get("pipeline") if plan and plan.can_answer else None
    return {
        "answer": state["answer"],
        "reasoning": plan.reasoning if plan else None,
        "pipeline": json_util.dumps(pipeline) if pipeline else None,
    }

"""Scratch file for learning the Claude API. Run from the project root:

    python3 scripts/llm_playground.py
"""
from typing import Literal

from anthropic import Anthropic
from dotenv import load_dotenv
from pydantic import BaseModel

load_dotenv("backend/.env")      # must run BEFORE Anthropic() is created
client = Anthropic()             # reads ANTHROPIC_API_KEY from the environment

response = client.messages.create(
    model="claude-haiku-5-5",
    max_tokens=300,
    output_config={"effort": "low"},   # a one-sentence answer needs little thinking
    system="You are a procurement data assistant. Answer in one sentence.",
    messages=[{"role": "user", "content": "What is a purchase order?"}],
)

# Haiku 5.5 thinks by default, so content[0] is usually a "thinking" block,
# not text. Print the text blocks instead of assuming the first one is text.
for block in response.content:
    print(f"[{block.type}]")
    if block.type == "text":
        print(block.text)

print(response.stop_reason)      # "end_turn" is good; "max_tokens" means the reply was cut off
print(response.usage)


# --- Step 4: structured output -------------------------------------------------

class QuestionAnalysis(BaseModel):
    intent: Literal["count_orders", "total_spending", "top_items", "top_suppliers", "other"]
    time_period: str | None      # e.g. "January 2014", or None if not mentioned
    department: str | None


QUESTIONS = [
    "How many orders did Caltrans create in Q1 2014?",
    "What was the total spending in fiscal year 2013-2014?",
    "Which suppliers did the Department of Corrections buy from most?",
]

for question in QUESTIONS:
    response = client.messages.parse(
        model="claude-haiku-5-5",
        max_tokens=1024,
        output_config={"effort": "low"},
        system=(
            "You analyze questions about California state procurement data. "
            "Use null for time_period or department when the question does not mention one."
        ),
        messages=[{"role": "user", "content": question}],
        output_format=QuestionAnalysis,
    )
    analysis = response.parsed_output   # a QuestionAnalysis instance, already validated
    print(f"\n{question}")
    print(f"  {analysis!r}")
    print(f"  intent={analysis.intent}  tokens in/out={response.usage.input_tokens}/{response.usage.output_tokens}")

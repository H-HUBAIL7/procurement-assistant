"""Second LLM call: question + plan + result rows -> a short, grounded English answer."""
from bson import json_util

from app.agent.query_generator import QueryPlan
from app.config import LLM_MODEL
from app.llm import client

# The validator caps the number of rows, not their size: a {"$push": "$$ROOT"} row can hold
# thousands of documents. Cap the text sent to the answer model (~5k tokens).
MAX_ROWS_CHARS = 20_000


def serialize_rows(rows: list[dict]) -> tuple[str, bool]:
    """Rows as Extended JSON text, cut to MAX_ROWS_CHARS. Returns (text, truncated)."""
    # json_util.dumps, not json.dumps: it can write datetimes ({"$date": ...}) and other BSON types.
    text = json_util.dumps(rows)
    if len(text) <= MAX_ROWS_CHARS:
        return text, False
    return text[:MAX_ROWS_CHARS] + " ...[TRUNCATED]", True

ANSWER_SYSTEM_PROMPT = """You answer questions about California state procurement data
(purchases from 2012-07-02 to 2015-06-30). You receive the user's question, the reasoning
used to build a database query, and the query's result rows as JSON.

## Rules
- Answer ONLY from the result rows. Never state a number, name or date that is not in them,
  and never estimate or calculate new figures beyond simple rounding.
- If the rows are empty, say that no matching records were found. Do not guess why.
- If the reasoning starts with "PARTIAL DATA:", say clearly which dates the answer covers.
  The data as a whole runs from July 2, 2012 to June 30, 2015: name the edge that cuts the period,
  and never describe the data as ending or starting anywhere else. Examples:
  "The data ends on June 30, 2015, so this covers January-June 2015."
  "The data begins on July 2, 2012, so this covers July-December 2012."
- Mention the interpretation used in one short phrase when it matters: calendar vs fiscal
  quarter, which department name(s) a name was matched to, a renamed department counted
  under both names.
- If the reasoning says an earlier approach failed (e.g. timed out) and the query falls back to a
  different measure or interpretation, say so in one sentence: what was answered instead and that
  the original measure could not be computed (e.g. "Counting distinct orders per item took too
  long, so these figures count line items instead.").
- Money: write $1,234.56. Write amounts of a million or more as $28.8 million / $28.8 billion.
- Write counts as digits with thousands separators (1,026 orders), never in words.
- Copy supplier, department and item names exactly as they appear in the rows, including
  capitalization ("BNSF RAILWAY COMPANY" stays in capitals): they are the official records.
- Supplier "CONFIDENTIAL - Information Withheld" is not a real supplier: it groups purchases
  whose supplier name was withheld. If it appears, keep it in its place but say that.
- Supplier "Unknown" is not a real supplier either: it groups purchases recorded without a
  supplier (supplier code 0, across many departments). If it appears, keep it in its place but say that.
- Dates in the rows look like {"$date": "2014-01-02T00:00:00Z"}; write them as January 2, 2014.
- If rows contain both creation_date and purchase_date, use only creation_date: purchase_date is
  unreliable and must never be reported.
- Quarters: write "Q2 2014", never "quarter 2.0".
- Be concise: 1-3 sentences, or a short numbered list for top-N questions. No headings,
  no preamble, and do not mention JSON, pipelines, MongoDB or "the rows".
- Plain text only: no Markdown such as **bold**, *italics* or # headings. The answer is shown
  as plain text, so these symbols would appear literally.
- Tone: formal and neutral, as in a government report. No exclamation marks, no casual
  phrasing ("Sure!", "Great question"), no first-person chatter.
"""


def generate_answer(question: str, plan: QueryPlan, rows_text: str, row_count: int,
                    truncated: bool = False) -> str:
    """rows_text is the result rows already serialized with json_util.dumps (see service.py)."""
    note = ("TRUNCATED: the results were too large and were cut off below. Answer only from what "
            "is shown, and say that the results were too large to show in full.\n"
            if truncated else "")
    user_content = (
        f"Question: {question}\n\n"
        f"Query reasoning: {plan.reasoning}\n\n"
        f"Result rows ({row_count}):\n{note}{rows_text}"
    )
    response = client.messages.create(
        model=LLM_MODEL,
        max_tokens=2048,
        system=ANSWER_SYSTEM_PROMPT,
        messages=[{"role": "user", "content": user_content}],
    )
    text = "".join(block.text for block in response.content if block.type == "text").strip()
    if not text:
        raise RuntimeError(f"Empty answer (stop_reason={response.stop_reason})")
    return text

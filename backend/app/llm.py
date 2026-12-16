"""One shared Anthropic client for the whole process (same idea as db.py)."""
from anthropic import Anthropic

import app.config  # noqa: F401  loads .env, so ANTHROPIC_API_KEY is set before the client is built

client = Anthropic()

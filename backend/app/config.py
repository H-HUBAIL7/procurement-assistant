"""Settings read from the environment, with .env loaded first."""
import os

from dotenv import load_dotenv

# Searches upward from this file for a .env and loads it.
# Real environment variables win over .env values (override=False is the default).
load_dotenv()

MONGO_URI = os.getenv("MONGO_URI", "mongodb://localhost:27017")
DB_NAME = os.getenv("DB_NAME", "procurement")
COLLECTION_NAME = os.getenv("COLLECTION_NAME", "purchases")
LLM_MODEL = os.getenv("LLM_MODEL", "claude-haiku-5-5")

# Browser origins allowed to call the API (CORS). Comma-separated in .env.
CORS_ORIGINS = [
    o.strip()
    for o in os.getenv("CORS_ORIGINS", "http://localhost:5500,http://127.0.0.1:5500").split(",")
    if o.strip()
]

"""Check that the backend's database user (MONGO_URI in backend/.env) can read but not write.

Run from the project root:   python scripts/check_readonly.py
Expected: the read works and the write fails with an authorization error.
"""
import os
import sys

from dotenv import load_dotenv
from pymongo import MongoClient
from pymongo.errors import OperationFailure

load_dotenv("backend/.env")
collection = MongoClient(os.environ["MONGO_URI"], serverSelectionTimeoutMS=3000)[
    os.getenv("DB_NAME", "procurement")][os.getenv("COLLECTION_NAME", "purchases")]

print(f"read:  {collection.estimated_document_count():,} documents")
try:
    result = collection.insert_one({"check_readonly": True})
except OperationFailure as exc:
    print(f"write: refused, as it should be ({exc.details.get('codeName', exc.code)})")
    sys.exit(0)

collection.delete_one({"_id": result.inserted_id})   # undo the test document
print("write: SUCCEEDED. MONGO_URI is not read-only (test document removed again).")
sys.exit(1)

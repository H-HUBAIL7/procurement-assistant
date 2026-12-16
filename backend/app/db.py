"""One shared MongoClient for the whole process.

MongoClient keeps its own thread-safe connection pool, so it is created once
here and reused by every request. Creating it is lazy: no connection is made
until the first operation, so importing this module never blocks.
"""
from pymongo import MongoClient
from pymongo.collection import Collection

from app.config import COLLECTION_NAME, DB_NAME, MONGO_URI

# Fail after 3 s when MongoDB is unreachable, instead of the 30 s default.
client = MongoClient(MONGO_URI, serverSelectionTimeoutMS=3000)


def get_collection() -> Collection:
    return client[DB_NAME][COLLECTION_NAME]

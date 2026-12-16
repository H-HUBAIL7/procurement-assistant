import logging

import anthropic
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from pymongo.errors import PyMongoError

from app.agent.service import QueryFailedError, answer_question
from app.config import CORS_ORIGINS
from app.db import client, get_collection
from app.schemas import ChatRequest, ChatResponse

logger = logging.getLogger(__name__)

app = FastAPI(title="Procurement Assistant")

# The chat page runs on another origin (port 5500), so the browser needs the API's permission
# to read its responses. Allow only the listed origins, never "*".
app.add_middleware(
    CORSMiddleware,
    allow_origins=CORS_ORIGINS,
    allow_methods=["GET", "POST"],
    allow_headers=["Content-Type"],
)


@app.get("/api/health")
def health():
    try:
        client.admin.command("ping")
        # Reads the count from collection metadata: instant, even on millions of docs.
        documents = get_collection().estimated_document_count()
    except PyMongoError as exc:
        logger.exception("Health check failed")  # full stack trace goes to the server log
        return JSONResponse(
            status_code=503,
            content={
                "status": "error",
                "error": "Cannot reach MongoDB",
                "detail": type(exc).__name__,
            },
        )
    return {"status": "ok", "documents": documents}


# Plain def, not async def: pymongo and the Anthropic client block, so FastAPI runs this in its thread pool.
@app.post("/api/chat", response_model=ChatResponse)
def chat(request: ChatRequest) -> ChatResponse:
    try:
        return ChatResponse(**answer_question(request.question))
    except QueryFailedError:
        # Unsafe pipelines, bad JSON and queries MongoDB rejected are retried inside the graph;
        # this is what's left when every attempt failed. The graph already logged each one.
        raise HTTPException(status_code=400, detail="I couldn't build a working query for that question.")
    except PyMongoError:
        # Not retried: server down, network error, server selection timeout.
        logger.exception("Database error while answering %r", request.question)
        raise HTTPException(status_code=503, detail="The database is unavailable. Please try again later.")
    except anthropic.APIError:
        logger.exception("Claude API error while answering %r", request.question)
        raise HTTPException(status_code=503, detail="The AI service is unavailable. Please try again later.")
    except Exception:
        logger.exception("Unexpected error while answering %r", request.question)
        raise HTTPException(status_code=500, detail="Something went wrong. Please try again.")

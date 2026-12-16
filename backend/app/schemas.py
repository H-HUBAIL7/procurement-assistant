from pydantic import BaseModel, Field

class ChatRequest(BaseModel):
    question: str = Field(min_length=1, max_length=500)

class ChatResponse(BaseModel):
    answer: str
    reasoning: str | None = None
    pipeline: str | None = None   # Extended JSON string, so dates keep their type

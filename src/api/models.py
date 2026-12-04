"""Request and response models for the API."""

from pydantic import BaseModel

from src.rag.retriever import CHAT_TOP_K


class QueryRequest(BaseModel):
    query: str
    top_k: int = CHAT_TOP_K


class QueryResponse(BaseModel):
    answer: str
    sources: list[str]
    query: str

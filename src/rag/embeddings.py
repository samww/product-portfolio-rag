"""Embed queries with the same OpenAI model used to index the documents."""

from collections.abc import Callable

from openai import OpenAI

EMBEDDING_MODEL = "text-embedding-3-small"


def build_embed(openai_client: OpenAI) -> Callable[[list[str]], list[list[float]]]:
    def _embed(texts: list[str]) -> list[list[float]]:
        response = openai_client.embeddings.create(model=EMBEDDING_MODEL, input=texts)
        return [item.embedding for item in response.data]
    return _embed

"""Tests for the evals endpoints, using fake embedding and chat calls."""

import time
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import MagicMock

import httpx
import openai
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from openai import OpenAI

from src.api.routes import router
from src.evals.questions import load_questions
from src.evals.runner import BASELINE_PATH, load_baseline


@pytest.fixture
def openai_client(stub_embed):
    """Fake client that gives the right answer to authservice-owner."""
    client = MagicMock()
    client.with_options.return_value = client
    client.embeddings.create.side_effect = lambda input, **_: MagicMock(
        data=[MagicMock(embedding=vector) for vector in stub_embed(input)])
    client.chat.completions.create.return_value.choices[0].message.content = "Platform Engineering owns it."
    return client


@pytest.fixture
def api(chroma_collection, stub_embed, openai_client):
    document = "Application: AuthService"
    chroma_collection.upsert(
        ids=["app-authservice"], documents=[document], embeddings=stub_embed([document]),
        metadatas=[{"doc_type": "application"}],
    )
    app = FastAPI()
    app.include_router(router)
    app.state.collection = chroma_collection
    app.state.openai_client = openai_client
    with TestClient(app) as client:
        yield client


def assert_openai_not_called(client):
    client.embeddings.create.assert_not_called()
    client.chat.completions.create.assert_not_called()


def test_results_returns_every_question_and_the_baseline_without_calling_openai(api, openai_client):
    response = api.get("/evals/results")

    assert response.status_code == 200
    body = response.json()
    assert set(body) == {"questions", "baseline"}
    assert [q["id"] for q in body["questions"]] == [q.id for q in load_questions()]
    assert body["baseline"] == load_baseline().model_dump(mode="json")
    assert_openai_not_called(openai_client)


def test_run_returns_the_scored_result_compared_with_the_baseline(api, openai_client):
    passed = api.post("/evals/run/authservice-owner")
    assert passed.status_code == 200
    assert passed.json()["result"] == "pass"
    assert passed.json()["answer"] == "Platform Engineering owns it."
    assert passed.json()["retrieved"] == ["AuthService"]

    openai_client.chat.completions.create.return_value.choices[0].message.content = "Finance owns it."
    regressed = api.post("/evals/run/authservice-owner").json()
    assert (regressed["result"], regressed["change"]) == ("fail", "regression")


def test_run_rejects_an_unknown_id_without_calling_openai(api, openai_client):
    response = api.post("/evals/run/Who owns AuthService?")

    assert response.status_code == 404
    assert_openai_not_called(openai_client)


def test_run_refuses_an_empty_index_without_calling_openai(api, chroma_collection, openai_client):
    chroma_collection.delete(ids=["app-authservice"])

    response = api.post("/evals/run/authservice-owner")

    assert response.status_code == 503
    assert_openai_not_called(openai_client)


def test_run_gives_each_openai_call_30_seconds(api, stub_embed):
    timeouts = {}

    def respond(request):
        timeouts[request.url.path] = request.extensions["timeout"]["read"]
        if request.url.path.endswith("/embeddings"):
            return httpx.Response(200, json={"object": "list", "model": "m", "data": [
                {"object": "embedding", "index": 0, "embedding": stub_embed(["text"])[0]}]})
        return httpx.Response(200, json={"id": "x", "object": "chat.completion", "created": 0, "model": "m", "choices": [
            {"index": 0, "finish_reason": "stop", "message": {"role": "assistant", "content": "Hi"}}]})

    api.app.state.openai_client = OpenAI(
        api_key="fake", http_client=httpx.Client(transport=httpx.MockTransport(respond)))

    assert api.post("/evals/run/authservice-owner").json()["answer"] == "Hi"
    assert timeouts == {"/v1/embeddings": 30, "/v1/chat/completions": 30}


def test_an_openai_failure_is_an_error_result_with_details_only_in_the_log(api, openai_client, caplog):
    openai_client.chat.completions.create.side_effect = openai.RateLimitError(
        "Limit reached for org-secret",
        response=httpx.Response(429, request=httpx.Request("POST", "https://example.invalid")), body=None)

    response = api.post("/evals/run/authservice-owner")

    assert response.status_code == 200
    assert response.json()["result"] == "error"
    assert response.json()["error"] == "RateLimitError"
    assert "org-secret" in caplog.text


def test_a_run_never_changes_the_baseline(api, openai_client):
    before = BASELINE_PATH.read_bytes()
    openai_client.chat.completions.create.return_value.choices[0].message.content = "Finance owns it."

    assert api.post("/evals/run/authservice-owner").json()["change"] == "regression"
    assert BASELINE_PATH.read_bytes() == before


def test_concurrent_runs_overlap(api, openai_client):
    completion = openai_client.chat.completions.create.return_value

    def slow_answer(**_):
        time.sleep(1)
        return completion

    openai_client.chat.completions.create.side_effect = slow_answer
    ids = [q.id for q in load_questions()[:4]]
    start = time.perf_counter()
    with ThreadPoolExecutor(4) as pool:
        responses = list(pool.map(lambda test_id: api.post(f"/evals/run/{test_id}"), ids))
    elapsed = time.perf_counter() - start

    assert [r.json()["id"] for r in responses] == ids
    assert openai_client.chat.completions.create.call_count == 4
    assert elapsed < 2

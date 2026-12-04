"""Tests for src/evals/runner.py, using fake embedding and chat clients."""

import threading
import time
from pathlib import Path
from unittest.mock import MagicMock

import httpx
import openai
import pytest

from src.evals.questions import load_questions
from src.evals.runner import Pipeline, load_baseline, make_baseline, run_question, run_suite, save_baseline
from src.ingest import Ingestor
from src.rag.generator import CHAT_MODEL
from src.rag.prompts import REFUSAL_SENTENCE, SYSTEM_PROMPT

DATA_DIR = Path(__file__).parent.parent / "data"
QUESTIONS = {q.id: q for q in load_questions()}

RIGHT_ROI = "DataLicensing, MediaMeasurement and ConsumerPanel."
WRONG_ROI = "RetailInsights leads."
REQUEST = httpx.Request("POST", "https://example.invalid")
TIMEOUT = openai.APITimeoutError(request=REQUEST)
RATE_LIMITED = openai.RateLimitError("Rate limited", response=httpx.Response(429, request=REQUEST), body=None)


def _client(answer):
    """Fake OpenAI client. answer is text, an exception, or a function of the user message."""
    def create(**kwargs):
        value = answer(kwargs["messages"][1]["content"]) if callable(answer) else answer
        if isinstance(value, Exception):
            raise value
        completion = MagicMock()
        completion.choices[0].message.content = value
        return completion

    client = MagicMock()
    client.chat.completions.create.side_effect = create
    return client


@pytest.fixture
def pipeline(chroma_collection, stub_embed):
    """Build a pipeline over the named records only, so a test controls what can be retrieved."""
    def _build(answer, records):
        documents = [f"Product: {name}" for name in records]
        chroma_collection.upsert(
            documents=documents,
            embeddings=stub_embed(documents),
            metadatas=[{"doc_type": "product"}] * len(documents),
            ids=list(records),
        )
        return Pipeline(chroma_collection, stub_embed, _client(answer))
    return _build


def _baseline_for(question_id, pipeline, answer):
    """A baseline holding one question's result for the given answer."""
    question = QUESTIONS[question_id]
    recorded = Pipeline(pipeline.collection, pipeline.embed, _client(answer))
    return make_baseline([run_question(question, recorded, None)])


ALL_ROI = ["DataLicensing", "MediaMeasurement", "ConsumerPanel"]


@pytest.mark.parametrize("question_id, answer, records, before, result, change", [
    pytest.param("highest-roi", RIGHT_ROI, ALL_ROI, None, "pass", None, id="correct"),
    pytest.param("highest-roi", RIGHT_ROI, ["RetailInsights"], None, "pass", None, id="correct-despite-retrieval"),
    pytest.param("highest-roi", WRONG_ROI, ["RetailInsights"], None, "known_gap", None, id="known-gap-no-baseline"),
    pytest.param("highest-roi", WRONG_ROI, ["RetailInsights"], WRONG_ROI, "known_gap", None, id="known-gap"),
    pytest.param("highest-roi", WRONG_ROI, ["RetailInsights"], RIGHT_ROI, "fail", "regression", id="aggregate-regression"),
    pytest.param("highest-roi", WRONG_ROI, ALL_ROI, WRONG_ROI, "fail", None, id="aggregate-with-full-retrieval"),
    pytest.param("authservice-owner", "Finance.", ["RetailInsights"], None, "fail", None, id="lookup-never-a-known-gap"),
    pytest.param("highest-roi", RIGHT_ROI, ALL_ROI, WRONG_ROI, "pass", "gap_closed", id="gap-closed"),
    pytest.param("highest-roi", RIGHT_ROI, ALL_ROI, RIGHT_ROI, "pass", None, id="still-passing"),
    pytest.param("highest-roi", TIMEOUT, ALL_ROI, RIGHT_ROI, "error", None, id="timeout-is-not-a-regression"),
    pytest.param("highest-roi", None, ALL_ROI, None, "error", None, id="no-answer"),
    pytest.param("insighthub-region", REFUSAL_SENTENCE, ["RetailInsights"], None, "pass", None, id="refusal"),
])
def test_result_follows_the_answer(pipeline, question_id, answer, records, before, result, change):
    live = pipeline(answer, records)
    baseline = _baseline_for(question_id, live, before) if before else None
    outcome = run_question(QUESTIONS[question_id], live, baseline)
    assert (outcome.result, outcome.change) == (result, change)


def test_embedding_failure_is_an_error(pipeline):
    live = pipeline("unused", ALL_ROI)

    def failing_embed(texts):
        raise RATE_LIMITED

    outcome = run_question(QUESTIONS["highest-roi"], Pipeline(live.collection, failing_embed, live.openai_client), None)
    assert outcome.result == "error"
    assert outcome.error


def test_question_goes_through_the_chat_pipeline(chroma_collection, stub_embed):
    Ingestor(chroma_collection, stub_embed, data_dir=DATA_DIR, pca_path=None, points_path=None).run()
    client = _client("An answer.")
    outcome = run_question(QUESTIONS["authservice-owner"], Pipeline(chroma_collection, stub_embed, client), None)

    assert len(outcome.retrieved) == 16  # chat's top 8 applications and top 8 products
    assert outcome.answer == "An answer."
    sent = client.chat.completions.create.call_args.kwargs
    assert sent["model"] == CHAT_MODEL
    assert sent["messages"][0]["content"] == SYSTEM_PROMPT
    assert sent["messages"][1]["content"].endswith("Question: Who owns AuthService?")


def test_one_error_does_not_stop_the_others(pipeline):
    live = pipeline(lambda message: TIMEOUT if "Who owns" in message else "An answer.", ALL_ROI)
    outcomes = list(run_suite(list(QUESTIONS.values()), live, None))
    assert [o.id for o in outcomes] == list(QUESTIONS)
    assert [o.id for o in outcomes if o.result == "error"] == ["authservice-owner"]


def test_suite_runs_four_at_a_time(pipeline):
    together = threading.Barrier(4)
    lock, running, peak = threading.Lock(), 0, 0

    def answer(_message):
        nonlocal running, peak
        with lock:
            running += 1
            peak = max(peak, running)
        together.wait(timeout=5)  # breaks unless four calls are in flight
        time.sleep(0.05)  # long enough for a fifth call to be counted
        with lock:
            running -= 1
        return "An answer."

    outcomes = list(run_suite(list(QUESTIONS.values()), pipeline(answer, ALL_ROI), None))
    assert len(outcomes) == 24
    assert peak == 4


def test_baseline_round_trips_with_full_answers_and_settings(pipeline, tmp_path):
    path = tmp_path / "baseline.json"
    assert load_baseline(path) is None

    save_baseline(_baseline_for("highest-roi", pipeline("", ["RetailInsights"]), WRONG_ROI), path)

    saved = load_baseline(path)
    assert (saved.chat_model, saved.embedding_model, saved.top_k) == (CHAT_MODEL, "text-embedding-3-small", 8)
    assert saved.date
    assert saved.results[0].answer == WRONG_ROI
    assert saved.results[0].result == "known_gap"


def test_accepted_regression_is_saved_as_a_plain_result(pipeline):
    live = pipeline(WRONG_ROI, ["RetailInsights"])
    regressed = run_question(QUESTIONS["highest-roi"], live, _baseline_for("highest-roi", live, RIGHT_ROI))
    assert regressed.change == "regression"

    saved = make_baseline([regressed]).results[0]
    assert (saved.result, saved.change) == ("known_gap", None)

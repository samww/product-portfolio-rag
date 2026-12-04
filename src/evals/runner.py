"""Run eval questions through the chat pipeline and compare the results with the saved baseline."""

from collections.abc import Callable, Iterable, Iterator
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Literal, get_args

import chromadb
from openai import OpenAI, OpenAIError
from pydantic import BaseModel

from src.evals.questions import Question, QuestionType
from src.evals.scorer import AnswerScore, RetrievalScore, score_answer, score_retrieval
from src.rag.embeddings import EMBEDDING_MODEL, build_embed
from src.rag.generator import CHAT_MODEL, generate_answer
from src.rag.retriever import CHAT_TOP_K, parse_doc_source, retrieve

BASELINE_PATH = Path(__file__).parent / "baseline.json"
_CONCURRENT_TESTS = 4

Result = Literal["pass", "known_gap", "fail", "error"]


@dataclass(frozen=True)
class Pipeline:
    """The same resources chat uses to answer a question."""

    collection: chromadb.Collection
    embed: Callable[[list[str]], list[list[float]]]
    openai_client: OpenAI


def build_pipeline(collection: chromadb.Collection, openai_client: OpenAI, timeout: float) -> Pipeline:
    """Build a pipeline whose OpenAI calls each give up after timeout seconds, leaving openai_client unchanged."""
    limited = openai_client.with_options(timeout=timeout)
    return Pipeline(collection, build_embed(limited), limited)


class EvalResult(BaseModel):
    id: str
    type: QuestionType
    question: str
    result: Result
    change: Literal["regression", "gap_closed"] | None = None  # compared with the baseline
    answer_score: AnswerScore | None = None  # None only for an error
    retrieval_score: RetrievalScore | None = None  # None for an error or an unanswerable question
    retrieved: list[str] = []
    answer: str | None = None
    error: str | None = None


class Baseline(BaseModel):
    date: str
    chat_model: str
    embedding_model: str
    top_k: int
    results: list[EvalResult]

    def passed(self, question_id: str) -> bool | None:
        """Whether the question passed, or None if the baseline doesn't include it."""
        return next((r.result == "pass" for r in self.results if r.id == question_id), None)


def _classify(
    question_type: QuestionType, answer: AnswerScore, retrieval: RetrievalScore | None, passed_before: bool | None
) -> Result:
    if answer.passed:
        return "pass"
    if question_type == "aggregate" and not retrieval.passed and not passed_before:
        return "known_gap"
    return "fail"


def run_question(question: Question, pipeline: Pipeline, baseline: Baseline | None) -> EvalResult:
    identity = {"id": question.id, "type": question.type, "question": question.question}
    try:
        docs = retrieve(question.question, pipeline.collection, pipeline.embed, top_k=CHAT_TOP_K)
        answer = generate_answer(question.question, docs, pipeline.openai_client).answer
    except OpenAIError as exc:
        return EvalResult(**identity, result="error", error=f"{type(exc).__name__}: {exc}")
    if not answer:
        return EvalResult(**identity, result="error", error="The model returned no answer")

    retrieved = [parse_doc_source(doc)[1] for doc in docs]
    answer_score = score_answer(question, answer)
    retrieval_score = score_retrieval(question, retrieved)
    passed_before = baseline.passed(question.id) if baseline else None

    change = None
    if passed_before is True and not answer_score.passed:
        change = "regression"
    elif passed_before is False and answer_score.passed:
        change = "gap_closed"
    return EvalResult(
        **identity,
        result=_classify(question.type, answer_score, retrieval_score, passed_before),
        change=change,
        answer_score=answer_score,
        retrieval_score=retrieval_score,
        retrieved=retrieved,
        answer=answer,
    )


def run_suite(
    questions: Iterable[Question], pipeline: Pipeline, baseline: Baseline | None
) -> Iterator[EvalResult]:
    """Run the questions four at a time, yielding results in question order."""
    with ThreadPoolExecutor(max_workers=_CONCURRENT_TESTS) as pool:
        yield from pool.map(lambda q: run_question(q, pipeline, baseline), questions)


def scores_by_type(results: Iterable[EvalResult]) -> Iterator[tuple[QuestionType, str | None, str]]:
    """Yield each question type present with its retrieval and answer scores, such as "5/9".

    The retrieval score is None for unanswerable questions, which have no required records.
    """
    results = list(results)
    for question_type in get_args(QuestionType):
        rows = [r for r in results if r.type == question_type]
        if not rows:
            continue
        retrieval = None
        if question_type != "unanswerable":
            retrieval = f"{sum(bool(r.retrieval_score and r.retrieval_score.passed) for r in rows)}/{len(rows)}"
        yield question_type, retrieval, f"{sum(r.result == 'pass' for r in rows)}/{len(rows)}"


def make_baseline(results: list[EvalResult]) -> Baseline:
    """Build a baseline from a run without errors. Results stand alone, not relative to the baseline they replace."""
    return Baseline(
        date=datetime.now(UTC).date().isoformat(),
        chat_model=CHAT_MODEL,
        embedding_model=EMBEDDING_MODEL,
        top_k=CHAT_TOP_K,
        results=[
            r.model_copy(update={
                "change": None,
                "result": _classify(r.type, r.answer_score, r.retrieval_score, passed_before=None),
            })
            for r in results
        ],
    )


def load_baseline(path: Path = BASELINE_PATH) -> Baseline | None:
    """Return the saved baseline, or None before the first one has been saved."""
    return Baseline.model_validate_json(path.read_bytes()) if path.exists() else None


def save_baseline(baseline: Baseline, path: Path = BASELINE_PATH) -> None:
    path.write_text(baseline.model_dump_json(indent=2, exclude_none=True) + "\n", encoding="utf-8", newline="\n")

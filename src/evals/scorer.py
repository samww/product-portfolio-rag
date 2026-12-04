"""Score an answer and its retrieved records against a question. Deterministic; no network calls."""

import re
from decimal import ROUND_HALF_UP, Decimal

from pydantic import BaseModel

from src.evals.questions import Question, as_group, record_kinds
from src.rag.prompts import REFUSAL_SENTENCE

_UNITS = {"": 1, "k": 1_000, "m": 1_000_000, "million": 1_000_000}
_FIGURE = re.compile(
    r"(?<!\d)(?<!\d[.,])"  # not part-way through a longer number
    r"(\d{1,3}(?:,\d{3})+|\d+)(\.\d+)?"
    r"(?!\d|[.,]\d)"
    r"(?:\s*(million|k|m)(?![a-z]))?",
    re.IGNORECASE,
)


class AnswerScore(BaseModel):
    passed: bool
    found: int
    total: int
    missing: list[str]
    unexpected: list[str]


class RetrievalScore(BaseModel):
    passed: bool
    met: int
    total: int
    missing: list[str]


def _name_present(name: str, text: str) -> bool:
    return re.search(rf"(?<!\w){re.escape(name)}(?!\w)", text, re.IGNORECASE) is not None


def _figure_present(expected: Decimal, text: str) -> bool:
    """True if text states expected exactly, or rounded to the decimal places it is written with."""
    for whole, fraction, unit in _FIGURE.findall(text):
        written = Decimal(whole.replace(",", "") + fraction)
        target = expected / _UNITS[unit.lower()]
        if written == target:
            return True
        if fraction and written == target.quantize(written, ROUND_HALF_UP):
            return True
    return False


def _figure_label(figure: Decimal) -> str:
    return f"${figure:,}" if figure >= 1000 else str(figure)


def _names_that_must_be_absent(question: Question) -> list[str]:
    if not question.complete_list:
        return []
    kinds = record_kinds()
    required = {name for entry in question.names for name in as_group(entry)}
    required_kinds = {kinds[name] for name in required}
    return [
        name for name, kind in kinds.items()
        if kind in required_kinds
        and name not in required
        and not _name_present(name, question.question)  # the subject is not a claimed member
    ]


def score_answer(question: Question, answer: str) -> AnswerScore:
    if question.type == "unanswerable":
        refused = REFUSAL_SENTENCE in answer
        return AnswerScore(
            passed=refused, found=int(refused), total=1,
            missing=[] if refused else [REFUSAL_SENTENCE], unexpected=[],
        )

    missing = [
        " / ".join(as_group(entry)) for entry in question.names
        if not all(_name_present(name, answer) for name in as_group(entry))
    ]
    missing += [_figure_label(f) for f in question.figures if not _figure_present(f, answer)]
    unexpected = [name for name in _names_that_must_be_absent(question) if _name_present(name, answer)]

    total = len(question.names) + len(question.figures)
    return AnswerScore(
        passed=not missing and not unexpected,
        found=total - len(missing),
        total=total,
        missing=missing,
        unexpected=unexpected,
    )


def score_retrieval(question: Question, retrieved: list[str]) -> RetrievalScore | None:
    """Score the names of the retrieved records; None for unanswerable questions, which need none."""
    if question.type == "unanswerable":
        return None
    missing = [
        " / ".join(as_group(entry)) for entry in question.records
        if not any(name in retrieved for name in as_group(entry))
    ]
    total = len(question.records)
    return RetrievalScore(passed=not missing, met=total - len(missing), total=total, missing=missing)

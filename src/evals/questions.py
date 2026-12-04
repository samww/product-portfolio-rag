"""The fixed eval questions and what a correct answer to each must contain."""

import json
from decimal import Decimal
from functools import cache
from pathlib import Path
from typing import Literal, Self

from pydantic import BaseModel, ConfigDict, TypeAdapter, model_validator

QUESTIONS_PATH = Path(__file__).parent / "questions.json"
_DATA_DIR = Path(__file__).parents[2] / "data"

QuestionType = Literal["lookup", "dependency", "aggregate", "unanswerable"]


def as_group(entry: str | list[str]) -> list[str]:
    return [entry] if isinstance(entry, str) else entry


@cache
def record_kinds() -> dict[str, str]:
    """Map every record name in the portfolio data to "application" or "product"."""
    return {
        record["name"]: kind
        for kind in ("application", "product")
        for record in json.loads((_DATA_DIR / f"{kind}s.json").read_text(encoding="utf-8"))
    }


class Question(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str
    type: QuestionType
    question: str
    names: list[str | list[str]] = []  # a nested list counts only if every name in it appears
    figures: list[Decimal] = []  # amounts in whole dollars, or ratios
    complete_list: bool = False  # naming any other record of the same kind is wrong
    records: list[str | list[str]] = []  # documents needed; a nested list is met by any one of its names

    @model_validator(mode="after")
    def _check(self) -> Self:
        if self.type == "unanswerable":
            if self.names or self.figures or self.records or self.complete_list:
                raise ValueError("an unanswerable question has no expected answer or records")
            return self
        if not (self.names or self.figures) or not self.records:
            raise ValueError("an answerable question needs an expected answer and required records")
        must_be_records = self.records + (self.names if self.complete_list else [])
        unknown = {name for entry in must_be_records for name in as_group(entry)} - record_kinds().keys()
        if unknown:
            raise ValueError(f"not in the portfolio data: {sorted(unknown)}")
        return self


def load_questions(path: Path = QUESTIONS_PATH) -> list[Question]:
    questions = TypeAdapter(list[Question]).validate_json(path.read_bytes())
    if len({q.id for q in questions}) != len(questions):
        raise ValueError(f"duplicate question ids in {path}")
    return questions

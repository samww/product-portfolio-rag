"""Command line for the evals: run tests, report against the baseline, and optionally replace it."""

import argparse
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import get_args

from src.evals.questions import QuestionType, load_questions
from src.evals.runner import (
    BASELINE_PATH,
    EvalResult,
    Pipeline,
    load_baseline,
    make_baseline,
    run_suite,
    save_baseline,
)

_LABELS = {"pass": "Pass", "known_gap": "Known gap", "fail": "Fail", "error": "Error"}


def _print_result(result: EvalResult, show_answer: bool) -> None:
    if result.result == "error":
        print(f"{_LABELS['error']:<10} {result.id}\n    {result.error}")
        return
    answer, retrieval = result.answer_score, result.retrieval_score
    line = f"{_LABELS[result.result]:<10} {result.id:<38} answer {answer.found} of {answer.total}"
    if retrieval:
        line += f", retrieval {retrieval.met} of {retrieval.total}"
    print(line)
    if answer.missing:
        print(f"    missing: {', '.join(answer.missing)}")
    if answer.unexpected:
        print(f"    should not be named: {', '.join(answer.unexpected)}")
    if retrieval and retrieval.missing:
        print(f"    not retrieved: {', '.join(retrieval.missing)}")
    if show_answer:
        print("    " + result.answer.replace("\n", "\n    "))


def _print_scores(results: list[EvalResult]) -> None:
    print(f"\n{'':<14}{'Retrieval':<12}Answers")
    for question_type in get_args(QuestionType):
        rows = [r for r in results if r.type == question_type]
        if not rows:
            continue
        retrieval = "-"
        if question_type != "unanswerable":
            passed = sum(bool(r.retrieval_score and r.retrieval_score.passed) for r in rows)
            retrieval = f"{passed}/{len(rows)}"
        print(f"{question_type:<14}{retrieval:<12}{sum(r.result == 'pass' for r in rows)}/{len(rows)}")


def _print_ids(label: str, results: list[EvalResult]) -> None:
    if results:
        print(f"{label}: {', '.join(r.id for r in results)}")


def main(
    argv: Sequence[str], build_pipeline: Callable[[], Pipeline], baseline_path: Path = BASELINE_PATH
) -> int:
    """Run the command and return its exit code. The pipeline is built only once the arguments are valid."""
    parser = argparse.ArgumentParser(
        prog="eval.py", description="Run the evals against the live pipeline. A full run costs about 7 cents."
    )
    parser.add_argument("ids", nargs="*", metavar="ID", help="test IDs to run (default: the whole suite)")
    parser.add_argument("--update-baseline", action="store_true", help="save this full run as the new baseline")
    args = parser.parse_args(argv)

    questions = load_questions()
    unknown = set(args.ids) - {q.id for q in questions}
    if unknown:
        parser.error(f"unknown test IDs: {', '.join(sorted(unknown))}")
    if args.ids and args.update_baseline:
        parser.error("--update-baseline needs a full run, so it can't be used with test IDs")
    if args.ids:
        questions = [q for q in questions if q.id in args.ids]

    baseline = load_baseline(baseline_path)
    pipeline = build_pipeline()
    if pipeline.collection.count() == 0:
        print("The index is empty. Run: uv run python scripts/ingest.py --reset")
        return 1

    results = []
    for result in run_suite(questions, pipeline, baseline):
        _print_result(result, show_answer=bool(args.ids) or result.result == "fail")
        results.append(result)

    errors = [r for r in results if r.result == "error"]
    regressions = [r for r in results if r.change == "regression"]
    _print_scores(results)
    print()
    if baseline is None:
        print("No baseline saved yet, so nothing to compare with.")
    _print_ids("Gaps closed", [r for r in results if r.change == "gap_closed"])
    _print_ids("Regressions", regressions)
    _print_ids("Errors", errors)

    if args.update_baseline:
        if errors:
            print("Baseline not saved, because some tests ended in Error.")
            return 1
        save_baseline(make_baseline(results), baseline_path)
        print(f"Baseline saved to {baseline_path}")
        return 0
    return 1 if errors or regressions else 0

"""Checks the committed baseline in src/evals/baseline.json."""

from src.evals.questions import load_questions
from src.evals.runner import load_baseline, make_baseline
from src.evals.scorer import score_answer, score_retrieval


def test_baseline_covers_exactly_the_question_set():
    baseline = load_baseline()
    assert baseline is not None, "no baseline saved: run scripts/eval.py --update-baseline"
    assert [(r.id, r.type, r.question) for r in baseline.results] == [
        (q.id, q.type, q.question) for q in load_questions()
    ]


def test_baseline_scores_are_what_the_scorer_gives_its_saved_answers():
    baseline = load_baseline()
    assert baseline is not None, "no baseline saved: run scripts/eval.py --update-baseline"
    questions = {q.id: q for q in load_questions()}
    for saved in baseline.results:
        question = questions[saved.id]
        assert saved.answer_score == score_answer(question, saved.answer), saved.id
        assert saved.retrieval_score == score_retrieval(question, saved.retrieved), saved.id
    assert baseline.results == make_baseline(baseline.results).results  # each Pass, Known gap or Fail follows

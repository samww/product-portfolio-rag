"""Generates the README's example queries and scores table from the evals baseline, and checks the README has them."""

from pathlib import Path

from src.evals.runner import Baseline, EvalResult, load_baseline, scores_by_type
from src.evals.scorer import RetrievalScore

EXAMPLE_IDS = [
    "critical-or-high-risk",
    "datalicensing-revenue-at-risk",
    "highest-roi",
    "no-named-owner",
    "recently-modernised",
    "overlapping-capabilities",
]


def example_queries(baseline: Baseline) -> str:
    results = {r.id: r for r in baseline.results}
    return "\n".join(
        f"- {results[id].question}" + (" *(known gap)*" if results[id].result == "known_gap" else "")
        for id in EXAMPLE_IDS
    )


def scores_table(baseline: Baseline) -> str:
    lines = ["| Question type | Retrieval | Answers |", "|---|---|---|"]
    for question_type, retrieval, answers in scores_by_type(baseline.results):
        lines.append(f"| {question_type.capitalize()} | {retrieval or 'Not scored'} | {answers} |")
    return "\n".join(lines)


def _result(id: str, type: str, result: str, retrieved: bool | None = None) -> EvalResult:
    retrieval = None if retrieved is None else RetrievalScore(passed=retrieved, met=int(retrieved), total=1, missing=[])
    return EvalResult(id=id, type=type, question=f"{id}?", result=result, retrieval_score=retrieval)


def _baseline(*results: EvalResult) -> Baseline:
    return Baseline(date="2026-01-01", chat_model="chat", embedding_model="embed", top_k=8, results=list(results))


def test_scores_table_counts_passes_for_each_question_type():
    baseline = _baseline(
        _result("a", "lookup", "pass", retrieved=True),
        _result("b", "dependency", "fail", retrieved=True),
        _result("c", "aggregate", "pass", retrieved=False),
        _result("d", "aggregate", "known_gap", retrieved=False),
        _result("e", "aggregate", "pass", retrieved=True),
        _result("f", "unanswerable", "pass"),
    )
    assert scores_table(baseline).splitlines() == [
        "| Question type | Retrieval | Answers |",
        "|---|---|---|",
        "| Lookup | 1/1 | 1/1 |",
        "| Dependency | 1/1 | 0/1 |",
        "| Aggregate | 1/3 | 2/3 |",
        "| Unanswerable | Not scored | 1/1 |",
    ]


def test_example_queries_mark_only_known_gaps():
    results = ["known_gap", "pass", "fail", "pass", "pass", "known_gap"]
    baseline = _baseline(
        _result("not-an-example", "aggregate", "known_gap"),
        *(_result(id, "aggregate", result) for id, result in zip(EXAMPLE_IDS, results, strict=True)),
    )
    assert example_queries(baseline).splitlines() == [
        f"- {id}?" + (" *(known gap)*" if result == "known_gap" else "")
        for id, result in zip(EXAMPLE_IDS, results, strict=True)
    ]


def _readme_sections() -> list[list[str]]:
    """Return the lines of each level-2 section in the README, in order, starting with its heading."""
    sections = [[]]
    for line in (Path(__file__).parents[1] / "README.md").read_text(encoding="utf-8").splitlines():
        if line.startswith("## "):
            sections.append([])
        sections[-1].append(line)
    return sections


def test_readme_lists_exactly_the_generated_example_queries():
    section = next(s for s in _readme_sections() if s[0] == "## Example queries")
    _, _intro, *queries = [line for line in section if line]
    expected = example_queries(load_baseline())
    assert queries == expected.splitlines(), f"""The list under "Example queries" in README.md should be:

{expected}
"""


def test_readme_has_the_generated_scores_straight_after_the_example_queries():
    sections = _readme_sections()
    section = sections[[s[0] for s in sections].index("## Example queries") + 1]
    assert section[0] == "## Evaluation and a deliberate limitation"
    table = [line for line in section if line.startswith("|")]
    expected = scores_table(load_baseline())
    assert table == expected.splitlines(), f"""The scores table in README.md should be:

{expected}
"""

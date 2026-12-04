"""Tests for the eval command line, using fake embedding and chat clients."""

from pathlib import Path
from unittest.mock import MagicMock

import httpx
import openai
import pytest

from src.evals.cli import main
from src.evals.questions import load_questions
from src.evals.runner import Pipeline, load_baseline
from src.ingest import Ingestor
from src.rag.prompts import REFUSAL_SENTENCE

DATA_DIR = Path(__file__).parent.parent / "data"
TIMEOUT = openai.APITimeoutError(request=httpx.Request("POST", "https://example.invalid"))


def _right_answer(question):
    if question.type == "unanswerable":
        return REFUSAL_SENTENCE
    names = [n for entry in question.names for n in ([entry] if isinstance(entry, str) else entry)]
    return "; ".join(names + [str(f) for f in question.figures])


RIGHT = {q.question: _right_answer(q) for q in load_questions()}
QUESTION_TEXT = {q.id: q.question for q in load_questions()}


@pytest.fixture
def run(chroma_collection, stub_embed, tmp_path):
    """Run the command. Every answer is right except the overrides, given as {test id: answer or exception}."""
    Ingestor(chroma_collection, stub_embed, data_dir=DATA_DIR, pca_path=None, points_path=None).run()

    def _run(*argv, **overrides):
        answers = RIGHT | {QUESTION_TEXT[key.replace("_", "-")]: value for key, value in overrides.items()}

        def create(**kwargs):
            value = answers[kwargs["messages"][1]["content"].rsplit("Question: ", 1)[1]]
            if isinstance(value, Exception):
                raise value
            completion = MagicMock()
            completion.choices[0].message.content = value
            return completion

        _run.client = MagicMock()
        _run.client.chat.completions.create.side_effect = create
        return main(argv, lambda: Pipeline(chroma_collection, stub_embed, _run.client), _run.baseline_path)

    _run.baseline_path = tmp_path / "baseline.json"
    return _run


def _calls(run):
    return run.client.chat.completions.create.call_count


def test_runs_the_whole_suite_without_saving_anything(run, capsys):
    assert run() == 0
    assert _calls(run) == 24
    assert not run.baseline_path.exists()
    assert "aggregate" in capsys.readouterr().out


def test_runs_only_the_given_ids(run, capsys):
    assert run("authservice-owner", "highest-roi") == 0
    assert _calls(run) == 2
    assert RIGHT[QUESTION_TEXT["authservice-owner"]] in capsys.readouterr().out  # so a recheck can be read


def test_scores_table_shows_only_the_question_types_that_ran(run, capsys):
    assert run("mediameasurement-churn") == 0
    lines = [line.split() for line in capsys.readouterr().out.splitlines()]
    start = lines.index(["Retrieval", "Answers"])
    assert lines[start + 1 : start + 3] == [["unanswerable", "-", "1/1"], []]


def test_unknown_id_is_refused_before_any_call(chroma_collection, tmp_path, capsys):
    build = MagicMock()
    with pytest.raises(SystemExit) as exit_info:
        main(["no-such-test"], build, tmp_path / "baseline.json")
    assert exit_info.value.code != 0
    assert "no-such-test" in capsys.readouterr().err
    build.assert_not_called()


def test_baseline_update_is_refused_for_a_partial_run(tmp_path):
    build = MagicMock()
    with pytest.raises(SystemExit) as exit_info:
        main(["authservice-owner", "--update-baseline"], build, tmp_path / "baseline.json")
    assert exit_info.value.code != 0
    build.assert_not_called()


def test_empty_index_is_refused_before_any_call(chroma_collection, stub_embed, tmp_path, capsys):
    client = MagicMock()
    assert main([], lambda: Pipeline(chroma_collection, stub_embed, client), tmp_path / "baseline.json") == 1
    client.chat.completions.create.assert_not_called()
    assert "ingest.py" in capsys.readouterr().out


def test_regression_exits_with_an_error(run, capsys):
    assert run("--update-baseline") == 0
    assert run(authservice_owner="Finance.") == 1
    out = capsys.readouterr().out
    assert "Regressions: authservice-owner" in out
    assert "Errors:" not in out


def test_failures_already_in_the_baseline_do_not_fail_the_run(run):
    known = {"authservice_owner": "Finance.", "highest_roi": "RetailInsights."}
    assert run("--update-baseline", **known) == 0
    assert run(**known) == 0


def test_errors_are_reported_separately_from_regressions(run, capsys):
    run("--update-baseline")
    assert run(authservice_owner="Finance.", highest_roi=TIMEOUT) == 1
    out = capsys.readouterr().out
    assert "Regressions: authservice-owner" in out
    assert "Errors: highest-roi" in out


def test_closed_gap_is_reported(run, capsys):
    run("--update-baseline", highest_roi="RetailInsights.")
    assert run() == 0
    assert "Gaps closed: highest-roi" in capsys.readouterr().out


def test_updating_accepts_regressions(run, capsys):
    run("--update-baseline")
    assert run("--update-baseline", authservice_owner="Finance.") == 0
    assert "Regressions: authservice-owner" in capsys.readouterr().out
    assert load_baseline(run.baseline_path).passed("authservice-owner") is False


def test_nothing_is_saved_if_any_test_ends_in_error(run):
    run("--update-baseline")
    before = run.baseline_path.read_bytes()
    assert run("--update-baseline", highest_roi=TIMEOUT) == 1
    assert run.baseline_path.read_bytes() == before


def test_errors_alone_exit_with_an_error_and_leave_the_baseline_unchanged(run):
    run("--update-baseline")
    before = run.baseline_path.read_bytes()
    assert run(**{key.replace("-", "_"): TIMEOUT for key in QUESTION_TEXT}) == 1
    assert run.baseline_path.read_bytes() == before

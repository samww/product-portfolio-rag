"""Tests for src/evals/scorer.py: answer and retrieval scoring, with no network calls."""

import pytest

from src.evals.questions import Question
from src.evals.scorer import score_answer, score_retrieval
from src.rag.prompts import REFUSAL_SENTENCE, SYSTEM_PROMPT


def _question(**fields) -> Question:
    question = {"id": "q", "type": "lookup", "question": "A question?", **fields}
    if question["type"] != "unanswerable":
        question = {"names": [] if "figures" in fields else ["AuthService"], "records": ["AuthService"], **question}
    return Question(**question)


@pytest.mark.parametrize("text, matches", [
    ("$43.8m", True),
    ("$43.8 million", True),
    ("$43,800k", True),
    ("$43,800,000", True),
    ("$43,800", False),
    ("43,800", False),
    ("$43.8k", False),
    ("$143.8m", False),
    ("$44m", False),
])
def test_amount_matches_by_value_in_whole_dollars(text, matches):
    question = _question(figures=[43_800_000])
    assert score_answer(question, f"The total is **{text}**.").passed is matches


@pytest.mark.parametrize("text, matches", [
    ("2.9", True),
    ("2.90", True),
    ("2.904", True),
    ("3", False),
    ("12.90", False),
])
def test_ratio_matches_when_rounded_to_the_places_written(text, matches):
    question = _question(figures=["2.904"])
    assert score_answer(question, f"Its ROI ratio is {text}.").passed is matches


def test_figures_round_half_up():
    question = _question(figures=["2.345"])
    assert score_answer(question, "Its ROI ratio is 2.35.").passed
    assert not score_answer(question, "Its ROI ratio is 2.34.").passed


def test_required_names_give_a_partial_count_but_no_partial_credit():
    question = _question(names=["AuthService", "CallCentre Suite", "ForecastTool"])

    partial = score_answer(question, "**AuthService** is Critical; CallCentre Suite's rating is High.")
    assert (partial.found, partial.total, partial.passed) == (2, 3, False)
    assert partial.missing == ["ForecastTool"]

    full = score_answer(question, "AuthService, CallCentre Suite and ForecastTool.")
    assert (full.found, full.total, full.passed) == (3, 3, True)


def test_names_only_match_whole_names():
    question = _question(names=["ReportFactory"])
    assert not score_answer(question, "ReportFactoryPlus does this.").passed


def test_a_pair_counts_only_if_both_names_appear():
    question = _question(names=[["PanelIQ", "SegmentBuilder"], ["ForecastTool", "WorkforceModel"]])
    score = score_answer(question, "PanelIQ and SegmentBuilder overlap. ForecastTool is unowned.")
    assert (score.found, score.total, score.passed) == (1, 2, False)
    assert score.missing == ["ForecastTool / WorkforceModel"]


def test_wrong_extra_of_the_same_kind_fails_a_complete_list():
    question = _question(names=["ContractVault", "ForecastTool"], complete_list=True)
    assert score_answer(question, "ContractVault and ForecastTool.").passed

    score = score_answer(question, "ContractVault, ForecastTool and BillingEngine.")
    assert (score.found, score.total, score.passed) == (2, 2, False)
    assert score.unexpected == ["BillingEngine"]


def test_records_of_the_other_kind_are_not_extras():
    question = _question(names=["FieldworkServices"], complete_list=True)
    assert score_answer(question, "FieldworkServices, through CallCentre Suite.").passed


def test_a_record_named_in_the_question_is_not_an_extra():
    question = _question(
        question="Which applications does ClientPortal depend on?",
        names=["ReportFactory", "AuthService", "APIGateway"],
        complete_list=True,
    )
    assert score_answer(question, "ClientPortal depends on ReportFactory, AuthService and APIGateway.").passed


def test_wrong_extra_does_not_fail_highest_roi():
    question = _question(names=["DataLicensing", "MediaMeasurement", "ConsumerPanel"])
    assert score_answer(question, "DataLicensing, MediaMeasurement, ConsumerPanel, then RetailInsights.").passed


def test_unanswerable_question_passes_only_on_the_refusal_sentence():
    question = _question(type="unanswerable")
    assert score_answer(question, "I cannot determine this from the portfolio data.").passed
    assert score_answer(question, "No churn is recorded. I cannot determine this from the portfolio data.").passed

    declined = score_answer(question, "The context does not mention churn.")
    assert (declined.found, declined.total, declined.passed) == (0, 1, False)


def test_refusal_sentence_is_the_one_the_prompt_asks_for():
    assert f'respond with:\n  "{REFUSAL_SENTENCE}"' in SYSTEM_PROMPT


OVERLAP_RECORDS = [["PanelIQ", "SegmentBuilder"], ["InsightHub", "ClientPortal"], ["ForecastTool", "WorkforceModel"]]


@pytest.mark.parametrize("records, retrieved, met, total", [
    pytest.param(
        OVERLAP_RECORDS,
        ["FieldOps", "CallCentre Suite", "SegmentBuilder", "PanelIQ", "InsightHub", "CoreDataWarehouse",
         "SampleRouter", "QuotaManager"],
        2, 3, id="overlapping-capabilities",
    ),
    pytest.param(
        ["DataLicensing", "MediaMeasurement", "ConsumerPanel"],
        ["CompetitiveIntelligence", "RetailInsights", "BrandTracking Platform", "FieldworkServices",
         "CorporateReporting", "HealthcareResearch", "TechnologyAdoption", "PublicAffairsResearch"],
        0, 3, id="highest-roi",
    ),
    pytest.param(
        ["AuthService"],
        ["AuthService", "ProcurementHub", "InsightHub", "ClientPortal", "LearningPortal", "APIGateway",
         "BillingEngine", "OffboardingFlow"],
        1, 1, id="authservice-revenue-at-risk",
    ),
])
def test_retrieval_counts_for_measured_results(records, retrieved, met, total):
    score = score_retrieval(_question(records=records), retrieved)
    assert (score.met, score.total, score.passed) == (met, total, met == total)


def test_retrieval_score_lists_the_unmet_requirements():
    score = score_retrieval(_question(records=OVERLAP_RECORDS), ["PanelIQ", "ClientPortal"])
    assert score.missing == ["ForecastTool / WorkforceModel"]


def test_unanswerable_question_has_no_retrieval_score():
    assert score_retrieval(_question(type="unanswerable"), ["AuthService"]) is None

"""Checks the eval question set against the portfolio data, so expected answers can't go stale.

DERIVED recomputes every expected answer from data/*.json, without using the ingest code.
"""

import json
import re
from collections import Counter
from decimal import ROUND_HALF_UP, Decimal
from itertools import product as combinations
from pathlib import Path

import pytest
from pydantic import ValidationError

from src.evals.questions import load_questions
from src.evals.scorer import score_answer
from src.ingest import Ingestor

DATA_DIR = Path(__file__).parent.parent / "data"
APPS = {a["name"]: a for a in json.loads((DATA_DIR / "applications.json").read_text(encoding="utf-8"))}
PRODUCTS = {p["name"]: p for p in json.loads((DATA_DIR / "products.json").read_text(encoding="utf-8"))}
QUESTIONS = {q.id: q for q in load_questions()}


def _apps_where(condition):
    return {name for name, app in APPS.items() if condition(app)}


def _products_where(condition):
    return {name for name, product in PRODUCTS.items() if condition(product)}


def _app_cost(product):
    return sum(APPS[name]["annual_cost_total"] for name in product["dependent_applications"])


def _roi(product):
    return (Decimal(product["arr"]) / _app_cost(product)).quantize(Decimal("0.001"), ROUND_HALF_UP)


def _all_apps_behind(product):
    """Every application the product reaches through any number of dependencies."""
    reached, pending = set(), list(product["dependent_applications"])
    while pending:
        name = pending.pop()
        if name not in reached:
            reached.add(name)
            pending += APPS[name]["dependencies"]
    return reached


def _in_notes(app, phrase):
    assert phrase in APPS[app]["notes"], f"{app}'s notes no longer say {phrase!r}"
    return phrase


def _recorded_overlaps():
    """Pairs of applications whose notes each record a capability overlap with the other."""
    claims = {
        (name, other)
        for name, app in APPS.items()
        for other in re.findall(r"[Cc]apability overlap with (\w+)", app["notes"])
    }
    assert all((b, a) in claims for a, b in claims)
    return {frozenset(pair) for pair in claims}


def _path_to_authservice(product):
    """The direct dependencies of the product that themselves depend directly on AuthService."""
    return {a for a in PRODUCTS[product]["dependent_applications"] if "AuthService" in APPS[a]["dependencies"]}


# id -> (names, figures); a frozenset is a pair that must be named together
DERIVED = {
    "authservice-owner": lambda: ({APPS["AuthService"]["owner"]}, []),
    "coredatawarehouse-cost": lambda: (set(), [APPS["CoreDataWarehouse"]["annual_cost_total"]]),
    "billingengine-technology": lambda: (
        {t.removesuffix(" API") for t in APPS["BillingEngine"]["technology_stack"].split(", ")}, []),
    "mediameasurement-arr": lambda: (set(), [PRODUCTS["MediaMeasurement"]["arr"]]),
    "callcentre-contract-end": lambda: (
        {_in_notes("CallCentre Suite", "expires December 2026").removeprefix("expires ")}, []),
    "consumerpanel-roi": lambda: (set(), [_roi(PRODUCTS["ConsumerPanel"])]),

    # ClientPortal also links DataLicensing to AuthService; the answer must trace the CoreDataWarehouse route
    "datalicensing-revenue-at-risk": lambda: (
        _path_to_authservice("DataLicensing") & {"CoreDataWarehouse"}
        | {a for a in _all_apps_behind(PRODUCTS["DataLicensing"]) if APPS[a]["risk_rating"] in ("High", "Critical")},
        [PRODUCTS["DataLicensing"]["arr"]]),
    "authservice-revenue-at-risk": lambda: (
        set(), [sum(p["arr"] for p in PRODUCTS.values() if "AuthService" in _all_apps_behind(p))]),
    "callcentre-products": lambda: (
        _products_where(lambda p: "CallCentre Suite" in _all_apps_behind(p)),
        [sum(p["arr"] for p in PRODUCTS.values() if "CallCentre Suite" in _all_apps_behind(p))]),
    "clientportal-dependencies": lambda: (set(APPS["ClientPortal"]["dependencies"]), []),
    "samplerouter-dependents": lambda: (_apps_where(lambda a: "SampleRouter" in a["dependencies"]), []),
    "longitudinalstudies-authservice-link": lambda: (_path_to_authservice("LongitudinalStudies"), []),

    "critical-or-high-risk": lambda: (_apps_where(lambda a: a["risk_rating"] in ("Critical", "High")), []),
    "highest-roi": lambda: (set(sorted(PRODUCTS, key=lambda n: _roi(PRODUCTS[n]), reverse=True)[:3]), []),
    "costs-exceed-revenue": lambda: (_products_where(lambda p: _app_cost(p) > p["arr"]), []),
    "no-named-owner": lambda: (_apps_where(lambda a: not a["owner"].strip()), []),
    "approaching-end-of-life": lambda: (_apps_where(lambda a: "end-of-life" in a["status"].lower()), []),
    "recently-modernised": lambda: (
        _apps_where(lambda a: "Migrated in 2024" in a["notes"]),
        [1000 * int(re.search(r"Net annual saving: \$(\d+)k", APPS["ReportFactory"]["notes"])[1])]),
    "overlapping-capabilities": lambda: (_recorded_overlaps(), []),
    "coredatawarehouse-products": lambda: (
        _products_where(lambda p: "CoreDataWarehouse" in p["dependent_applications"]), []),
    "hr-applications": lambda: (_apps_where(lambda a: a["division"] == "HR"), []),
}

# id -> a pattern the data would have to contain for the question to be answerable
ABSENT_FACTS = {
    "mediameasurement-churn": r"churn|attrition|retention rate",
    "datalicensing-arr-2023": r"2023|prior year|previous year|last year",
    "insighthub-region": r"\bregions?\b|\b(us|eu|uk|ap)-(north|south|east|west|central)",
}


def test_question_set_has_the_agreed_mix():
    assert Counter(q.type for q in QUESTIONS.values()) == {
        "lookup": 6, "dependency": 6, "aggregate": 9, "unanswerable": 3,
    }


def test_every_question_is_checked_against_the_data():
    unanswerable = {q.id for q in QUESTIONS.values() if q.type == "unanswerable"}
    assert set(ABSENT_FACTS) == unanswerable
    assert set(DERIVED) == set(QUESTIONS) - unanswerable


@pytest.mark.parametrize("question_id", DERIVED)
def test_expected_answer_matches_the_data(question_id):
    question = QUESTIONS[question_id]
    names, figures = DERIVED[question_id]()
    assert {n if isinstance(n, str) else frozenset(n) for n in question.names} == names
    assert question.figures == figures


@pytest.mark.parametrize("question_id, pattern", ABSENT_FACTS.items())
def test_unanswerable_fact_is_not_in_the_data(question_id, pattern):
    for path in DATA_DIR.glob("*.json"):
        assert not re.search(pattern, path.read_text(encoding="utf-8"), re.IGNORECASE)


@pytest.fixture
def documents(chroma_collection, stub_embed):
    """The text the model is given for each record, by record name."""
    Ingestor(chroma_collection, stub_embed, data_dir=DATA_DIR, pca_path=None, points_path=None).run()
    texts = chroma_collection.get(include=["documents"])["documents"]
    return {text.split("\n")[0].split(": ", 1)[1]: text for text in texts}


@pytest.mark.parametrize("question_id", DERIVED)
def test_required_records_are_enough_to_support_the_answer(question_id, documents):
    question = QUESTIONS[question_id]
    requirements = [[r] if isinstance(r, str) else r for r in question.records]
    for chosen in combinations(*requirements):
        assert score_answer(question, "\n".join(documents[name] for name in chosen)).missing == []


_VALID = {"id": "q", "type": "lookup", "question": "Who owns it?", "names": ["AuthService"], "records": ["AuthService"]}


@pytest.mark.parametrize("changes", [
    pytest.param({"names": []}, id="nothing to look for"),
    pytest.param({"records": []}, id="no required records"),
    pytest.param({"records": ["AuthServce"]}, id="unknown record"),
    pytest.param({"type": "unanswerable"}, id="unanswerable with an expected answer"),
    pytest.param({"names": ["Platform Engineering"], "complete_list": True}, id="complete list of non-records"),
    pytest.param({"complete": True}, id="misspelt field"),
])
def test_invalid_question_is_rejected(tmp_path, changes):
    path = tmp_path / "questions.json"
    path.write_text(json.dumps([_VALID]), encoding="utf-8")
    assert load_questions(path)[0].id == "q"

    path.write_text(json.dumps([{**_VALID, **changes}]), encoding="utf-8")
    with pytest.raises(ValidationError):
        load_questions(path)


def test_duplicate_ids_are_rejected(tmp_path):
    path = tmp_path / "questions.json"
    path.write_text(json.dumps([_VALID, _VALID]), encoding="utf-8")
    with pytest.raises(ValueError, match="duplicate"):
        load_questions(path)

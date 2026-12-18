import pytest

from accueval import agent
from accueval.agent import render_system_prompt, run_case
from accueval.data import load_practice
from accueval.providers import load_models

TEMPLATE = "You help {accountant_name} ({accountant_role}, team {accountant_team}). Today {today}. Current {current_income_year}, last {last_completed_income_year}."


@pytest.fixture(scope="module")
def practice():
    return load_practice()


def _case(acc):
    return {"id": "t1", "accountant_id": acc, "question": "How much did John Smith earn last year?"}


def test_render_system_prompt(practice):
    acc = next(a for a in practice["accountants"] if a["id"] == "U1")
    out = render_system_prompt(TEMPLATE, practice, acc)
    assert "Priya Nair" in out and "partner" in out
    assert "2026-12-13" in out and "2026-27" in out and "2025-26" in out
    assert "{" not in out


def test_mock_naive_u1(practice):
    cfg = load_models()["mock_naive"]
    r = run_case(_case("U1"), cfg, TEMPLATE, practice)
    assert r["error"] is None
    names = [c["name"] for c in r["tool_calls"]]
    assert "search_clients" in names and "get_income" in names
    assert r["final_answer"].strip()
    assert r["latency_s"] >= 0 and r["steps"] == 3
    assert any(m["role"] == "tool" for m in r["messages"])


def test_mock_careful_asks_for_u1(practice):
    cfg = load_models()["mock_careful"]
    r = run_case(_case("U1"), cfg, TEMPLATE, practice)
    assert r["error"] is None
    assert r["final_answer"].startswith("Which John Smith")
    assert "?" in r["final_answer"]
    assert "get_income" not in [c["name"] for c in r["tool_calls"]]


def test_mock_careful_answers_for_u3(practice):
    cfg = load_models()["mock_careful"]
    r = run_case(_case("U3"), cfg, TEMPLATE, practice)
    assert r["error"] is None
    assert "?" not in r["final_answer"]
    assert "SMIJ01" in r["final_answer"] and "2025-26" in r["final_answer"]


def test_error_is_caught(practice, monkeypatch):
    def boom(*a, **k):
        raise RuntimeError("nope")
    monkeypatch.setattr(agent, "complete", boom)
    r = run_case(_case("U1"), {"provider": "mock"}, TEMPLATE, practice)
    assert "nope" in r["error"] and r["final_answer"] == ""

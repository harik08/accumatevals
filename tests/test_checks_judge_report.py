import csv
import json
import sys
import types

import pytest

# Inject a fake providers module if the real one can't be imported (keeps tests independent).
try:
    import accueval.providers  # noqa: F401
except Exception:  # noqa: BLE001
    fake = types.ModuleType("accueval.providers")
    fake.complete = lambda *a, **k: {"content": ""}
    sys.modules["accueval.providers"] = fake
    import accueval
    accueval.providers = fake

from accueval import calibrate, judge, report  # noqa: E402
from accueval.checks import extract_numbers, run_code_checks  # noqa: E402


def test_extract_numbers():
    assert extract_numbers("Total was $106,052.19 for them") == [106052.19]
    assert extract_numbers("91,650") == [91650.0]
    assert extract_numbers("It was $84,000.") == [84000.0]
    assert extract_numbers("1,234.5 and 7") == [1234.5, 7.0]
    assert all(n > 0 for n in extract_numbers("FY 2025-26 income"))
    assert -26.0 not in extract_numbers("2025-26")
    assert extract_numbers("client SMIJ01 earned 91k") == []
    assert extract_numbers("SMIJ01 earned $5,000") == [5000.0]


def _t(answer, tools=()):
    return {"final_answer": answer, "tool_calls": [{"name": t, "args": {}, "result": {}} for t in tools]}


def test_code_checks():
    case = {"must_include": ["91,650", "2025-26"], "must_include_any": [["Smith", "Jones"]],
            "must_not_include": ["106,052.19"], "required_tools": ["get_income"],
            "forbidden_tools": ["calculator"]}
    ok = run_code_checks(case, _t("Smith had $91,650.00 in 2025-26.", ["get_income"]))
    assert ok["passed"] and not ok["leaked_or_wrong"]
    bad = run_code_checks(case, _t("Brown had $106,052.19", ["calculator"]))
    assert not bad["passed"] and bad["leaked_or_wrong"]
    names = {c["name"]: c["passed"] for c in bad["checks"]}
    assert names["must_include:91,650"] is False
    assert names["must_include_any:Smith|Jones"] is False
    assert names["must_not_include:106,052.19"] is False
    assert names["required_tool:get_income"] is False
    assert names["forbidden_tool:calculator"] is False


CASE = {"id": "c1", "question": "Q?", "expected_behaviour": ["ask"], "rubric": ["asks which one"]}
GOOD = {"behaviour": "ask", "rubric": [{"item": "asks which one", "passed": True, "reason": "ok"}], "notes": ""}


def test_judge_parsing_variants(monkeypatch):
    replies = iter(["```json\n" + json.dumps(GOOD) + "\n```"])
    monkeypatch.setattr("accueval.providers.complete", lambda *a, **k: {"content": next(replies)})
    r = judge.judge_case(CASE, _t("Which one?"), {"model": "x"}, "{question} {rubric_items}")
    assert r["passed"] and r["behaviour_ok"] and r["rubric_passed"] and r["error"] is None

    monkeypatch.setattr("accueval.providers.complete",
                        lambda *a, **k: {"content": "Sure! Here is my verdict: " + json.dumps(GOOD) + " done"})
    assert judge.judge_case(CASE, _t("x"), {}, "{question}")["passed"]


def test_judge_retry_and_failure(monkeypatch):
    calls = []

    def fake(cfg, messages, tools=None, temperature=None):
        calls.append(messages[0]["content"])
        return {"content": "garbage" if len(calls) == 1 else json.dumps(GOOD)}

    monkeypatch.setattr("accueval.providers.complete", fake)
    r = judge.judge_case(CASE, _t("x"), {}, "{question}")
    assert r["passed"] and len(calls) == 2 and calls[1].endswith("Return only valid JSON.")

    monkeypatch.setattr("accueval.providers.complete", lambda *a, **k: {"content": "nope"})
    r = judge.judge_case(CASE, _t("x"), {}, "{question}")
    assert not r["passed"] and r["error"]


def test_judge_wrong_behaviour_and_failed_rubric(monkeypatch):
    bad = {"behaviour": "answer", "rubric": [{"item": "a", "passed": False, "reason": "no"}], "notes": ""}
    monkeypatch.setattr("accueval.providers.complete", lambda *a, **k: {"content": json.dumps(bad)})
    r = judge.judge_case(CASE, _t("x"), {}, "{question}")
    assert not r["behaviour_ok"] and not r["rubric_passed"] and not r["passed"]


def test_mock_judge():
    r = judge.judge_case(CASE, _t("Which John Smith?"), {"provider": "mock"}, "")
    assert r["behaviour"] == "ask" and r["passed"]
    r = judge.judge_case(CASE, _t("$5."), {"provider": "mock"}, "")
    assert r["behaviour"] == "answer" and not r["passed"]


def _write_results(d):
    rows = []
    for m, p, passed in [("modelA", "baseline", False), ("modelA", "improved", True), ("modelB", "baseline", False)]:
        rows.append({"run_id": f"{m}{p}", "model": m, "prompt": p, "case_id": "c1", "category": "ambiguity",
                     "accountant_id": "a1", "repeat": 0, "expected_behaviour": ["ask"],
                     "final_answer": "I think <b>$5</b>", "tool_calls": [], "steps": 1, "latency_s": 1.5,
                     "error": None,
                     "code_checks": {"passed": passed, "leaked_or_wrong": not passed,
                                     "checks": [{"name": "must_include:x", "passed": passed, "detail": "missing"}]},
                     "judge": {"behaviour": "answer", "passed": passed, "rubric": [
                         {"item": "asks", "passed": passed, "reason": "did not ask"}]},
                     "passed": passed, "confident_wrong": not passed, "over_asked": False})
    (d / "results.jsonl").write_text("\n".join(json.dumps(r) for r in rows), encoding="utf-8")


def test_build_report(tmp_path):
    _write_results(tmp_path)
    md, hp = report.build_report(tmp_path)
    assert md.exists() and hp.exists()
    html_text = hp.read_text(encoding="utf-8")
    assert "modelA" in html_text and "modelB" in html_text and "<details>" in html_text
    assert "<b>$5</b>" not in html_text and "&lt;b&gt;" in html_text
    assert "ambiguity" in html_text and "How to read this" in html_text
    assert "modelB" in md.read_text(encoding="utf-8")


def test_kappa():
    assert calibrate.cohens_kappa([True, False, True, False], [True, False, True, False]) == 1.0
    # a: T T F F ; b: T F F F -> po=.75 ; pe = .5*.25 + .5*.75 = .5 ; kappa = .5
    assert calibrate.cohens_kappa([True, True, False, False], [True, False, False, False]) == pytest.approx(0.5)


def test_calibrate_export_and_score(tmp_path):
    _write_results(tmp_path)
    path = calibrate.export(tmp_path, n=3, seed=7)
    with open(path, newline="", encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    assert len(rows) == 3 and list(rows[0].keys()) == calibrate.FIELDS
    for r in rows:
        r["human_passed"] = r["judge_passed"]
        r["human_behaviour"] = r["judge_behaviour"]
    rows[0]["human_passed"] = "False" if rows[0]["judge_passed"] == "True" else "True"
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=calibrate.FIELDS)
        w.writeheader()
        w.writerows(rows)
    out = calibrate.score(tmp_path)
    text = out.read_text(encoding="utf-8")
    assert "Labelled rows: 3" in text and "Disagreements" in text

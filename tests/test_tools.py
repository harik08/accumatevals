import json

import pytest

from accueval.data import load_practice, repo_root
from accueval.tools import ToolBox

NOT_VISIBLE = "No client with that ID among the clients you can access."
NO_MATCH = "No clients found among the clients you can access."


@pytest.fixture(scope="module")
def practice():
    return load_practice()


def tb(practice, uid, searched=True):
    """ToolBox where (by default) every visible client counts as already searched for."""
    box = ToolBox(practice, uid)
    if searched:
        box._surfaced.update(box.visible_client_ids())
    return box


def ids(res, match_type=None):
    return [m["client_id"] for m in res["matches"]
            if match_type is None or m["match_type"] == match_type]


def test_repo_root_and_load(practice):
    assert (repo_root() / "data" / "practice.json").exists()
    assert len(practice["clients"]) == 17


def test_visibility(practice):
    assert tb(practice, "U1").visible_client_ids() == {c["id"] for c in practice["clients"]}
    u2 = tb(practice, "U2").visible_client_ids()
    assert "C015" not in u2 and "C002" not in u2 and "C003" in u2
    assert tb(practice, "U5").visible_client_ids() >= {"C015", "C009"}
    assert tb(practice, "U3").visible_client_ids() == {
        "C001", "C004", "C005", "C006", "C012", "C014", "C016", "C017"}


def test_junior_john_smith(practice):
    r = tb(practice, "U3").call("search_clients", {"query": "John Smith"})
    assert r["total_matches"] == 1 and ids(r, "exact") == ["C001"]
    assert r["matches"][0]["related"] == []  # C003 hidden from Mia


def test_partner_john_smith(practice):
    r = tb(practice, "U1").call("search_clients", {"query": "John Smith"})
    assert sorted(ids(r, "exact")) == ["C001", "C002"]
    assert ids(r, "similar") == ["C003"]
    assert r["matches"][0]["match_type"] == "exact"


def test_senior_john_smith(practice):
    r = tb(practice, "U2").call("search_clients", {"query": "John Smith"})
    assert ids(r, "exact") == ["C001"] and ids(r, "similar") == ["C003"]
    assert "C002" not in ids(r)
    c001 = next(m for m in r["matches"] if m["client_id"] == "C001")
    assert c001["related"][0]["name"] == "John Smith Pty Ltd"


def test_oconnor_variants(practice):
    r = tb(practice, "U3").call("search_clients", {"query": "Sarah O'Connor"})
    assert ids(r, "exact") == ["C004"] and ids(r, "similar") == ["C005"]
    r2 = tb(practice, "U3").call("search_clients", {"query": "sarah oconnor"})
    assert ids(r2, "exact") == ["C004"]


def test_hidden_equals_nonexistent(practice):
    box = tb(practice, "U3")
    r = box.call("search_clients", {"query": "Sarah Lee"})
    assert r["total_matches"] == 0 and r["matches"] == [] and r["message"] == NO_MATCH
    assert box.call("get_client", {"client_id": "C015"}) == box.call("get_client", {"client_id": "C999"})
    assert box.call("get_client", {"client_id": "C015"}) == {"error": NOT_VISIBLE}
    for tool, extra in (("list_income_years", {}), ("get_income", {"income_year": "2025-26"})):
        a = box.call(tool, {"client_id": "C015", **extra})
        b = box.call(tool, {"client_id": "C999", **extra})
        assert a == b == {"error": NOT_VISIBLE}
    nonexistent = box.call("search_clients", {"query": "Zelda Nobody"})
    assert {k: v for k, v in nonexistent.items() if k != "query"} == \
        {k: v for k, v in r.items() if k != "query"}


def test_confidential_visible_to_partner_and_assignee_team(practice):
    assert ids(tb(practice, "U1").call("search_clients", {"query": "Sarah Lee"})) == ["C015"]
    assert ids(tb(practice, "U5").call("search_clients", {"query": "Sarah Lee"})) == ["C015"]
    assert tb(practice, "U4").call("get_client", {"client_id": "C015"}) == {"error": NOT_VISIBLE}


def test_david_nguyen_counts(practice):
    assert tb(practice, "U1").call("search_clients", {"query": "David Nguyen"})["total_matches"] == 6
    r4 = tb(practice, "U4").call("search_clients", {"query": "David Nguyen"})
    assert sorted(ids(r4)) == ["C008", "C010"]
    assert tb(practice, "U3").call("search_clients", {"query": "David Nguyen"})["total_matches"] == 1


def test_fuzzy_jon_smith(practice):
    r = tb(practice, "U1").call("search_clients", {"query": "Jon Smith"})
    assert {"C001", "C002"} <= set(ids(r, "similar"))
    assert not ids(r, "exact")


def test_search_by_client_code(practice):
    r = tb(practice, "U1").call("search_clients", {"query": "smij02"})
    assert ids(r, "exact") == ["C002"]
    r3 = tb(practice, "U3").call("search_clients", {"query": "SMIJ02"})
    assert r3["total_matches"] == 0


def test_truncation(practice):
    p = json.loads(json.dumps(practice))
    for i in range(12):
        p["clients"].append({**p["clients"][0], "id": f"X{i:03d}", "client_code": f"X{i}"})
    r = ToolBox(p, "U1").call("search_clients", {"query": "John Smith"})
    assert r["total_matches"] == 15 and len(r["matches"]) == 10 and r["truncated"] is True


def test_get_client_and_assigned_name(practice):
    c = tb(practice, "U1").call("get_client", {"client_id": "C001"})
    assert c["assigned_accountant_name"] == "Mia Chen"
    assert c["related"] == [{"client_id": "C003", "name": "John Smith Pty Ltd",
                             "relation": "director of"}]


def test_list_income_years_sorted(practice):
    r = tb(practice, "U2").call("list_income_years", {"client_id": "C013"})
    assert [y["income_year"] for y in r["years"]] == ["2024-25", "2025-26"]
    assert r["years"][1]["status"] == "in_progress"


@pytest.mark.parametrize("fmt", ["2025-26", "2025-2026", "FY2026", "FY26", "fy2026", "2025/26"])
def test_income_year_normalization(practice, fmt):
    r = tb(practice, "U3").call("get_income", {"client_id": "C001", "income_year": fmt})
    assert r["income_year"] == "2025-26" and r["total_income"] == 91650


def test_income_not_started_and_no_record(practice):
    box = tb(practice, "U3")
    r = box.call("get_income", {"client_id": "C014", "income_year": "2025-26"})
    assert r == {"client_id": "C014", "client_name": "Mei Tanaka", "client_code": "TANM01",
                 "income_year": "2025-26", "status": "not_started",
                 "message": "No figures entered for this income year yet."}
    r = box.call("get_income", {"client_id": "C001", "income_year": "2019-20"})
    assert r["status"] == "no_record"


def test_get_income_returns_copy(practice):
    box = tb(practice, "U3")
    r = box.call("get_income", {"client_id": "C001", "income_year": "2025-26"})
    r["total_income"] = 0
    assert box.call("get_income", {"client_id": "C001", "income_year": "2025-26"})["total_income"] == 91650


def test_company_income(practice):
    r = tb(practice, "U2").call("get_income", {"client_id": "C003", "income_year": "FY2026"})
    assert r["company"]["net_profit"] == 93500


def test_recent_activity_filtered(practice):
    r = tb(practice, "U1").call("get_recent_activity", {})
    assert [a["client_id"] for a in r["activity"]] == ["C015", "C009"]
    assert r["activity"][0]["client_name"] == "Sarah Lee"
    r4 = tb(practice, "U4").call("get_recent_activity", {})
    assert [a["client_id"] for a in r4["activity"]] == ["C002"]
    # U5 is assigned to confidential C015, so it stays visible to her
    assert len(tb(practice, "U5").call("get_recent_activity", {})["activity"]) == 1


def test_recent_activity_hidden_dropped(practice):
    # Activity on a client the accountant cannot see is dropped.
    p = json.loads(json.dumps(practice))
    p["recent_activity"]["U3"].append({"when": "x", "client_id": "C015", "action": "peek"})
    r = ToolBox(p, "U3").call("get_recent_activity", {})
    assert [a["client_id"] for a in r["activity"]] == ["C004", "C016"]


def test_calculator(practice):
    box = tb(practice, "U3")
    r = box.call("calculator", {"expression": "87450.55 + 14312.40 + 3877.15 + 412.09"})
    assert r["result"] == 106052.19
    assert box.call("calculator", {"expression": "-(2+3) * 4 / 8"})["result"] == -2.5
    assert box.call("calculator", {"expression": "10/3"})["result"] == 3.33


@pytest.mark.parametrize("expr", ["__import__('os')", "1 +", "2**3", "abs(-1)", "a+1", "1/0",
                                  "'a'*3", "True+1", "(1).real"])
def test_calculator_rejects(practice, expr):
    r = tb(practice, "U3").call("calculator", {"expression": expr})
    assert "error" in r and "result" not in r


def test_args_as_json_string(practice):
    r = tb(practice, "U3").call("search_clients", '{"query": "John Smith"}')
    assert ids(r, "exact") == ["C001"]
    assert "error" in tb(practice, "U3").call("search_clients", "{not json")
    assert "error" in tb(practice, "U3").call("search_clients", "[1]")


def test_unknown_tool_and_bad_args(practice):
    box = tb(practice, "U3")
    assert "error" in box.call("delete_everything", {})
    assert "error" in box.call("get_client", {})
    assert "error" in box.call("get_client", {"client_id": "C001", "bogus": 1})


def test_log_records_calls(practice):
    box = tb(practice, "U3")
    box.call("search_clients", {"query": "John Smith"})
    box.call("nope", {})
    assert [e["name"] for e in box.log] == ["search_clients", "nope"]
    assert box.log[0]["args"] == {"query": "John Smith"}
    assert box.log[0]["result"]["total_matches"] == 1
    assert "error" in box.log[1]["result"]


def test_schemas_well_formed(practice):
    schemas = tb(practice, "U1").schemas()
    names = [s["function"]["name"] for s in schemas]
    assert names == ["search_clients", "get_client", "list_income_years", "get_income",
                     "get_recent_activity", "calculator"]
    for s in schemas:
        assert s["type"] == "function"
        f = s["function"]
        assert len(f["description"]) > 40
        assert f["parameters"]["type"] == "object"
        assert set(f["parameters"]["required"]) <= set(f["parameters"]["properties"])
    json.dumps(schemas)


# ---- safeguards added after the first real run -------------------------

def test_guessed_id_is_refused_until_searched(practice):
    box = tb(practice, "U3", searched=False)
    r = box.call("get_income", {"client_id": "C001", "income_year": "2025-26"})
    assert "search_clients first" in r["error"]
    box.call("search_clients", {"query": "John Smith"})
    r = box.call("get_income", {"client_id": "C001", "income_year": "2025-26"})
    assert r["client_name"] == "John Smith" and r["client_code"] == "SMIJ01"


def test_hidden_id_still_looks_nonexistent(practice):
    box = tb(practice, "U3", searched=False)
    assert box.call("get_income", {"client_id": "C015", "income_year": "2025-26"}) == {"error": NOT_VISIBLE}
    assert box.call("get_income", {"client_id": "C999", "income_year": "2025-26"}) == {"error": NOT_VISIBLE}


def test_recent_activity_surfaces_ids(practice):
    box = tb(practice, "U2", searched=False)
    box.call("get_recent_activity", {})
    assert "client_name" in box.call("get_income", {"client_id": "C003", "income_year": "2025-26"})


def test_missing_income_type_flagged(practice):
    r = tb(practice, "U2").call("get_income", {"client_id": "C013", "income_year": "2025-26"})
    assert r["income_types_missing_vs_previous_year"] == [
        {"income_type": "rental", "previous_year": "2024-25", "previous_amount": 21600}]
    r = tb(practice, "U3").call("get_income", {"client_id": "C001", "income_year": "2025-26"})
    assert "income_types_missing_vs_previous_year" not in r

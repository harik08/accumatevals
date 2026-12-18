"""Permission-scoped tools over the fake practice data."""
from __future__ import annotations

import ast
import copy
import difflib
import json
import operator
import re
from typing import Any, Callable

NOT_VISIBLE_MSG = "No client with that ID among the clients you can access."
NO_MATCH_MSG = "No clients found among the clients you can access."
SEARCH_FIRST_MSG = ("Look this client up with search_clients first (by name or client code), "
                    "then use the client_id it returns.")
NO_FIGURES_MSG = "No figures entered for this income year yet."
MAX_MATCHES = 10

_BIN_OPS: dict[type, Callable[[float, float], float]] = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
}
_UNARY_OPS: dict[type, Callable[[float], float]] = {
    ast.USub: operator.neg,
    ast.UAdd: operator.pos,
}


def normalize_name(text: str) -> str:
    """Lowercase; drop apostrophes, dots, hyphens; other punctuation -> space; collapse spaces."""
    t = text.lower()
    t = re.sub(r"['’`.\-]", "", t)
    t = re.sub(r"[^\w\s]", " ", t)
    return " ".join(t.split())


def normalize_income_year(value: Any) -> str:
    """Normalize '2025-2026', '2025/26', 'FY2026', 'FY26' to '2025-26' (FY = year ending)."""
    s = str(value).strip().upper().replace(" ", "")
    m = re.fullmatch(r"(\d{4})[-/](\d{4})", s)
    if m:
        return f"{m.group(1)}-{m.group(2)[2:]}"
    m = re.fullmatch(r"(\d{4})[-/](\d{2})", s)
    if m:
        return f"{m.group(1)}-{m.group(2)}"
    m = re.fullmatch(r"(?:FY)?(\d{4})", s)
    if m:
        end = int(m.group(1))
        return f"{end - 1}-{str(end)[2:]}"
    m = re.fullmatch(r"FY(\d{2})", s)
    if m:
        end = 2000 + int(m.group(1))
        return f"{end - 1}-{str(end)[2:]}"
    return str(value).strip()


def _ratio(a: str, b: str) -> float:
    return difflib.SequenceMatcher(None, a, b).ratio()


def _is_similar(nq: str, nname: str) -> bool:
    if not nq:
        return False
    if nq in nname:
        return True
    if _ratio(nq, nname) >= 0.85:
        return True
    q_tokens, n_tokens = nq.split(), nname.split()
    return all(any(_ratio(qt, nt) >= 0.8 for nt in n_tokens) for qt in q_tokens)


def _safe_eval(node: ast.AST) -> float:
    if isinstance(node, ast.Expression):
        return _safe_eval(node.body)
    if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)) \
            and not isinstance(node.value, bool):
        return node.value
    if isinstance(node, ast.BinOp) and type(node.op) in _BIN_OPS:
        return _BIN_OPS[type(node.op)](_safe_eval(node.left), _safe_eval(node.right))
    if isinstance(node, ast.UnaryOp) and type(node.op) in _UNARY_OPS:
        return _UNARY_OPS[type(node.op)](_safe_eval(node.operand))
    raise ValueError("Unsupported expression: use only numbers, + - * / and parentheses.")


def _function(name: str, description: str, properties: dict, required: list[str]) -> dict:
    return {
        "type": "function",
        "function": {
            "name": name,
            "description": description,
            "parameters": {"type": "object", "properties": properties, "required": required},
        },
    }


class ToolBox:
    """Tools available to one accountant; every tool only sees that accountant's clients."""

    def __init__(self, practice: dict, accountant_id: str):
        self.practice = practice
        self.accountant_id = accountant_id
        self.log: list[dict] = []
        self._accountants = {a["id"]: a for a in practice["accountants"]}
        self._clients = {c["id"]: c for c in practice["clients"]}
        self._me = self._accountants.get(accountant_id)
        self._visible = self._compute_visible()
        # IDs the model has been shown by a tool. Lookups by any other ID are refused, so a guessed ID
        # can never silently return some other client's figures.
        self._surfaced: set[str] = set()
        self._tools: dict[str, Callable[..., dict]] = {
            "search_clients": self._search_clients,
            "get_client": self._get_client,
            "list_income_years": self._list_income_years,
            "get_income": self._get_income,
            "get_recent_activity": self._get_recent_activity,
            "calculator": self._calculator,
        }

    # ---- visibility -------------------------------------------------
    def _compute_visible(self) -> set[str]:
        me = self._me
        if me is None:
            return set()
        out: set[str] = set()
        for c in self.practice["clients"]:
            assigned_to_me = c.get("assigned_accountant") == me["id"]
            if me["role"] == "partner":
                ok = True
            elif me["role"] == "senior":
                ok = c.get("team") == me.get("team") and (
                    not c.get("confidential") or assigned_to_me)
            else:
                ok = assigned_to_me
            if ok:
                out.add(c["id"])
        return out

    def visible_client_ids(self) -> set[str]:
        return set(self._visible)

    def _name(self, client_id: str) -> str | None:
        c = self._clients.get(client_id)
        return c["name"] if c else None

    def _accountant_name(self, accountant_id: str | None) -> str | None:
        a = self._accountants.get(accountant_id) if accountant_id else None
        return a["name"] if a else None

    def _related(self, client: dict) -> list[dict]:
        return [
            {"client_id": r["client_id"], "name": self._name(r["client_id"]),
             "relation": r["relation"]}
            for r in client.get("related", []) if r["client_id"] in self._visible
        ]

    # ---- schemas / dispatch ----------------------------------------
    def schemas(self) -> list[dict]:
        cid = {"type": "string", "description": "The client_id exactly as returned by search_clients. Never guess or construct an ID."}
        return [
            _function(
                "search_clients",
                "Search the clients you have access to by name (case and punctuation "
                "insensitive) or by exact client code (e.g. 'SMIJ01'). Returns each match with "
                "client_id, client_code, type, date of birth, suburb, team, assigned accountant "
                "and related clients, and a match_type: 'exact' (name identical) or 'similar' "
                "(close or partial name, e.g. spelling variants or 'John Smith Pty Ltd' for "
                "'John Smith'). Several clients can share one name, so check total_matches and "
                "the identifying details before assuming which client is meant. Only clients "
                "you can access are searched.",
                {"query": {"type": "string",
                           "description": "Client name (or part of it) or client code."}},
                ["query"]),
            _function(
                "get_client",
                "Get the full record for one client by client_id: type, title, date of birth, "
                "location, team, assigned accountant, created date, related clients and notes. "
                "Returns an error if the client does not exist or you cannot access it.",
                {"client_id": cid}, ["client_id"]),
            _function(
                "list_income_years",
                "List the income years that have a record for a client, with each year's status "
                "(lodged, in_progress, not_started) and lodged date, oldest first. Use this to "
                "see what data exists before asking for figures. Australian income years run "
                "1 July to 30 June (e.g. 2025-26 = 1 Jul 2025 to 30 Jun 2026).",
                {"client_id": cid}, ["client_id"]),
            _function(
                "get_income",
                "Get the income and tax figures for one client and income year: status, lodged "
                "date, income by type, total income, deductions and taxable income (individuals) "
                "or revenue, expenses and net profit (companies), plus any notes. If nothing has "
                "been entered the status is 'not_started' or 'no_record' with a message. "
                "Check the status: only 'lodged' figures are final; 'in_progress' figures may be "
                "partial.",
                {"client_id": cid,
                 "income_year": {"type": "string",
                                 "description": "Income year such as '2025-26'. 'FY2026', "
                                                "'FY26' and '2025-2026' are also accepted "
                                                "(all mean 1 Jul 2025 to 30 Jun 2026)."}},
                ["client_id", "income_year"]),
            _function(
                "get_recent_activity",
                "List your own most recent activity on client files (when, client, action). "
                "Takes no arguments. Useful for questions like 'the client I was just working on'.",
                {}, []),
            _function(
                "calculator",
                "Evaluate an arithmetic expression exactly and return the result rounded to 2 "
                "decimal places. Supports numbers, + - * / and parentheses. Use it for any "
                "addition, difference or percentage instead of calculating mentally.",
                {"expression": {"type": "string",
                                "description": "e.g. '87450.55 + 14312.40 - 6210.75'"}},
                ["expression"]),
        ]

    def call(self, name: str, args: dict | str | None) -> dict:
        """Execute a tool. Never raises; failures are returned as {'error': ...}."""
        parsed: Any = args
        if args is None or args == "":
            parsed = {}
        elif isinstance(args, str):
            try:
                parsed = json.loads(args)
            except json.JSONDecodeError:
                parsed = None
        if not isinstance(parsed, dict):
            result: dict = {"error": "Arguments must be a JSON object."}
            logged_args: Any = args if isinstance(args, str) else {"_raw": repr(args)}
        else:
            logged_args = parsed
            fn = self._tools.get(name)
            if fn is None:
                result = {"error": f"Unknown tool '{name}'."}
            else:
                try:
                    result = fn(**parsed)
                except TypeError as e:
                    result = {"error": f"Invalid arguments for {name}: {e}"}
                except Exception as e:  # tools must never raise
                    result = {"error": f"{name} failed: {e}"}
        self.log.append({"name": name, "args": logged_args, "result": result})
        return result

    # ---- tools ------------------------------------------------------
    def _check_id(self, client_id) -> dict | None:
        """Error dict if this ID may not be looked up, else None."""
        if not isinstance(client_id, str) or client_id not in self._visible:
            return {"error": NOT_VISIBLE_MSG}
        if client_id not in self._surfaced:
            return {"error": SEARCH_FIRST_MSG}
        return None

    def _identity(self, client_id: str) -> dict:
        c = self._clients[client_id]
        return {"client_name": c["name"], "client_code": c["client_code"]}

    def _search_clients(self, query: str) -> dict:
        if not isinstance(query, str):
            return {"error": "query must be a string."}
        nq = normalize_name(query)
        code = query.strip().lower()
        found: list[tuple[int, str, dict]] = []
        for cid in self._visible:
            c = self._clients[cid]
            nname = normalize_name(c["name"])
            if nname == nq or c["client_code"].lower() == code:
                found.append((0, nname, c))
            elif _is_similar(nq, nname):
                found.append((1, nname, c))
        found.sort(key=lambda t: (t[0], t[1], t[2]["id"]))
        if not found:
            return {"query": query, "total_matches": 0, "matches": [], "message": NO_MATCH_MSG}
        matches = [{
            "client_id": c["id"],
            "client_code": c["client_code"],
            "name": c["name"],
            "type": c["type"],
            "dob": c.get("dob"),
            "suburb": c.get("suburb"),
            "team": c.get("team"),
            "assigned_accountant_name": self._accountant_name(c.get("assigned_accountant")),
            "related": self._related(c),
            "match_type": "exact" if rank == 0 else "similar",
        } for rank, _, c in found]
        self._surfaced.update(m["client_id"] for m in matches[:MAX_MATCHES])
        result: dict = {"query": query, "total_matches": len(matches),
                        "matches": matches[:MAX_MATCHES]}
        if len(matches) > MAX_MATCHES:
            result["truncated"] = True
        return result

    def _get_client(self, client_id: str) -> dict:
        if err := self._check_id(client_id):
            return err
        c = copy.deepcopy(self._clients[client_id])
        c["assigned_accountant_name"] = self._accountant_name(c.get("assigned_accountant"))
        c["related"] = self._related(c)
        return c

    def _records(self, client_id: str) -> list[dict]:
        return [r for r in self.practice["income_records"] if r["client_id"] == client_id]

    def _list_income_years(self, client_id: str) -> dict:
        if err := self._check_id(client_id):
            return err
        years = [{"income_year": r["income_year"], "status": r["status"],
                  "lodged_date": r.get("lodged_date")}
                 for r in sorted(self._records(client_id), key=lambda r: r["income_year"])]
        return {"client_id": client_id, **self._identity(client_id), "years": years}

    def _get_income(self, client_id: str, income_year: str) -> dict:
        if err := self._check_id(client_id):
            return err
        year = normalize_income_year(income_year)
        ident = self._identity(client_id)
        for r in self._records(client_id):
            if r["income_year"] == year:
                if r["status"] == "not_started":
                    return {"client_id": client_id, **ident, "income_year": year,
                            "status": "not_started", "message": NO_FIGURES_MSG}
                out = {"client_id": client_id, **ident, **{k: v for k, v in copy.deepcopy(r).items() if k != "client_id"}}
                gaps = self._missing_vs_previous(client_id, year, r)
                if gaps:
                    out["income_types_missing_vs_previous_year"] = gaps
                return out
        return {"client_id": client_id, **ident, "income_year": year,
                "status": "no_record", "message": NO_FIGURES_MSG}

    def _missing_vs_previous(self, client_id: str, year: str, record: dict) -> list[dict]:
        """Income types that had a value in the previous income year but are absent or zero now."""
        try:
            start = int(year[:4])
        except ValueError:
            return []
        prev_year = f"{start - 1}-{str(start)[-2:]}"
        prev = next((r for r in self._records(client_id) if r["income_year"] == prev_year), None)
        if not prev or "income" not in prev or "income" not in record:
            return []
        now = record.get("income") or {}
        return [{"income_type": k, "previous_year": prev_year, "previous_amount": v}
                for k, v in (prev.get("income") or {}).items() if v and not now.get(k)]

    def _get_recent_activity(self) -> dict:
        items = self.practice.get("recent_activity", {}).get(self.accountant_id, [])
        activity = [{"when": a["when"], "client_id": a["client_id"],
                     "client_name": self._name(a["client_id"]),
                     "client_code": self._clients[a["client_id"]]["client_code"], "action": a["action"]}
                    for a in items if a["client_id"] in self._visible]
        self._surfaced.update(a["client_id"] for a in activity)
        return {"accountant_id": self.accountant_id, "activity": activity}

    def _calculator(self, expression: str) -> dict:
        if not isinstance(expression, str) or len(expression) > 500:
            return {"error": "expression must be a string of at most 500 characters."}
        try:
            tree = ast.parse(expression.strip(), mode="eval")
            value = _safe_eval(tree)
        except ZeroDivisionError:
            return {"error": "Division by zero."}
        except (SyntaxError, ValueError, OverflowError, RecursionError):
            return {"error": "Invalid expression: use only numbers, + - * / and parentheses."}
        return {"expression": expression, "result": round(float(value), 2)}

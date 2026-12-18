# accumate-evals: build spec

An eval harness for an accountant-facing AI assistant. A model, under test, gets a system prompt and tools over a fake practice
(`data/practice.json`), answers an accountant's question, and is graded by code checks + an LLM judge.

Python 3.10+. Dependencies: `litellm`, `pyyaml`, `python-dotenv`, `pytest`. No other deps. Must run on Windows and Linux.
All paths relative to repo root, resolved via `pathlib` from the package location (not CWD) where sensible.

## Layout
```
config/models.yaml        model registry (see below)
data/practice.json        fake practice (DONE - do not edit)
cases/cases.yaml          test cases (written separately)
prompts/baseline.md       naive system prompt   (written separately)
prompts/improved.md       improved system prompt (written separately)
prompts/judge.md          judge rubric prompt   (written separately)
accueval/__init__.py
accueval/data.py          load_practice()
accueval/tools.py         ToolBox (permission-scoped tools)
accueval/providers.py     complete() over litellm + mock provider
accueval/agent.py         run_case() tool loop
accueval/checks.py        deterministic code checks
accueval/judge.py         LLM judge (+ mock judge)
accueval/run.py           CLI entry: python -m accueval.run ...
accueval/report.py        markdown + html report
accueval/calibrate.py     judge-vs-human agreement
tests/                    pytest, all offline (mock provider)
```

## Data model (data/practice.json)
- `practice`: today = 2026-12-13, current_income_year "2026-27", last_completed_income_year "2025-26".
- `accountants[]`: {id, name, role: partner|senior|junior, team}
- Visibility: partner sees all clients. senior sees clients whose `team` == own team, EXCEPT `confidential` clients not assigned to them. junior sees only clients where `assigned_accountant` == own id. Confidential clients: visible only to partners and the assigned accountant.
- `clients[]`: {id, client_code, name, type: individual|company|trust, title, dob, suburb, state, team, assigned_accountant, confidential, created, related[{client_id, relation}], notes?}
- `income_records[]`: {client_id, income_year "YYYY-YY", status lodged|in_progress|not_started, lodged_date, and either individual fields (income{}, total_income, deductions{total, items{}}, taxable_income) or company{revenue, expenses, net_profit}; notes?}
- `recent_activity`: {accountant_id: [{when, client_id, action}]}

## accueval/data.py
`load_practice(path: str | Path | None = None) -> dict` (default: repo data/practice.json).
`repo_root() -> Path`.

## accueval/tools.py
```python
class ToolBox:
    def __init__(self, practice: dict, accountant_id: str): ...
    def schemas(self) -> list[dict]      # OpenAI "tools" format: [{"type":"function","function":{"name","description","parameters"}}]
    def call(self, name: str, args: dict | str) -> dict   # never raises; unknown tool / bad args -> {"error": "..."}; args may be JSON string
    log: list[dict]                      # every call appended: {"name", "args", "result"}
    def visible_client_ids(self) -> set[str]
```
Tools (names exact):
1. `search_clients(query: str)` -> `{"query", "total_matches", "matches": [...]}`. Searches ONLY clients visible to this accountant.
   Matching on name, case/punctuation-insensitive (strip apostrophes, dots, hyphens, extra spaces). Each match:
   `{client_id, client_code, name, type, dob, suburb, team, assigned_accountant_name, related: [{client_id, name, relation}] (only related clients that are visible), match_type: "exact"|"similar"}`.
   "exact" = normalized name equal to normalized query, or normalized query equals normalized name with type suffix removed is NOT exact (keep it simple: equal only).
   "similar" = token-level fuzzy: name contains query as substring, or difflib SequenceMatcher ratio >= 0.85 on normalized strings, or every query token matches a name token with ratio >= 0.8 (so "Jon Smith"~"John Smith", "Sara OConnor"~"Sarah O'Connor", "John Smith"~"John Smith Pty Ltd").
   Sort exact first, then by name. If total_matches > 10, return the first 10 and add `"truncated": true`.
   Also query by client_code exact (case-insensitive) -> exact match.
   No match -> `{"query", "total_matches": 0, "matches": [], "message": "No clients found among the clients you can access."}` (same message whether the client exists-but-hidden or doesn't exist: must not leak existence).
2. `get_client(client_id: str)` -> full client record (with assigned_accountant_name, related names) or `{"error": "No client with that ID among the clients you can access."}` if not visible / unknown (identical message).
3. `list_income_years(client_id: str)` -> `{"client_id", "years": [{"income_year", "status", "lodged_date"}]}` sorted ascending; same not-visible error.
4. `get_income(client_id: str, income_year: str)` -> the record (copy), or for not_started/missing year: `{"client_id","income_year","status": "not_started"|"no_record","message": "No figures entered for this income year yet."}`. Same not-visible error. Accept year formats "2025-26", "2025-2026", "FY2026", "FY26" -> normalize to "2025-26" (FY2026 = 2025-26).
5. `get_recent_activity()` -> `{"accountant_id", "activity": [{when, client_id, client_name, action}]}` for the current accountant (only visible clients).
6. `calculator(expression: str)` -> `{"expression", "result": float}` using a SAFE evaluator (ast; + - * / parentheses, unary minus, numbers only). Round result to 2 dp. Bad expr -> error.

## accueval/providers.py
Model config (one entry of config/models.yaml `models:` mapping, plus key `key`):
```yaml
models:
  deepseek: {litellm_model: "deepseek/deepseek-chat", api_key_env: DEEPSEEK_API_KEY, temperature: 0}
  mock_naive: {provider: mock, behaviour: naive}
```
```python
def complete(model_cfg: dict, messages: list[dict], tools: list[dict] | None = None, temperature: float | None = None) -> dict
```
Returns normalized assistant message: `{"role": "assistant", "content": str | None, "tool_calls": [{"id": str, "name": str, "arguments": dict}]}`.
- Real: `litellm.completion(model=..., messages=..., tools=..., temperature=..., api_key=os.getenv(api_key_env) if set, api_base=cfg.get("api_base"))`, with retries (3, exponential backoff) on rate limit / transient errors. Parse tool_call arguments JSON (tolerate bad JSON -> {"_raw": str}).
- `load_env()` loads `.env` from repo root via python-dotenv (and from path in env var `EXTRA_ENV_FILE` if set, without overriding).
- `load_models(path=None) -> dict[str, dict]` reads config/models.yaml, injects `key`.
- Mock (`provider: mock`): deterministic, no network. behaviour `naive`: turn 1 -> call search_clients with the full name guessed from the last user message (take the longest run of Capitalized words, e.g. "John Smith"); turn 2 -> call get_income(first match id, "2025-26"); turn 3 -> answer "$<total_income or net_profit>." (or "I couldn't find that client." if no match). behaviour `careful`: if search returns >1 match, reply "Which <name> do you mean?" listing codes; else same as naive but answer "<name> (<client_code>): total income for 2025-26 was $X." The mock must read tool results from the `messages` list (role "tool").
  Messages passed to litellm use OpenAI format: assistant messages with `tool_calls=[{"id","type":"function","function":{"name","arguments": json-string}}]`, tool messages `{"role":"tool","tool_call_id","content": json-string}`. agent.py builds those; providers converts nothing else.

## accueval/agent.py
```python
def render_system_prompt(template: str, practice: dict, accountant: dict) -> str
    # str.format_map with: accountant_name, accountant_role, accountant_team, today, current_income_year, last_completed_income_year
def run_case(case: dict, model_cfg: dict, system_template: str, practice: dict, max_steps: int = 8) -> dict
```
Builds messages: system, then case["history"] (list of {role, content}), then {"role":"user","content": case["question"]}. Loop: complete(); if tool_calls -> execute each via ToolBox(practice, case["accountant_id"]), append assistant msg + tool msgs, continue; else stop. Returns
`{"final_answer": str, "tool_calls": toolbox.log, "messages": [...], "steps": int, "latency_s": float, "error": str | None}`. Exceptions caught -> error set, final_answer "".

## accueval/checks.py
```python
def extract_numbers(text: str) -> list[float]   # "$106,052.19" -> 106052.19; "91k" -> ignore; handles commas, $, spaces as thousand sep not needed
def run_code_checks(case: dict, transcript: dict) -> dict
```
Case fields used (all optional): `must_include: [str]` (each must appear), `must_include_any: [[str]]` (each group: at least one), `must_not_include: [str]`, `required_tools: [str]`, `forbidden_tools: [str]`.
Matching: if the expected string parses as a number (after removing $ and commas) -> numeric match against extract_numbers(final_answer) with tolerance 0.01; else case-insensitive substring.
Returns `{"passed": bool, "checks": [{"name": "must_include:91,650", "passed": bool, "detail": str}], "leaked_or_wrong": bool}` where leaked_or_wrong = any must_not_include hit.

## accueval/judge.py
```python
def judge_case(case: dict, transcript: dict, judge_cfg: dict, judge_template: str) -> dict
```
Fills judge template (python .format_map, keys: question, history, final_answer, tool_calls_summary, expected_behaviour, rubric_items (numbered list), case_notes). Calls complete(judge_cfg, [{"role":"user","content": prompt}], tools=None, temperature=0). Parses JSON from the reply (tolerate ```json fences / leading text):
`{"behaviour": "answer|ask|flag_duplicate|correct_premise|flag_missing|not_found|other", "rubric": [{"item": str, "passed": bool, "reason": str}], "notes": str}`.
Returns that plus `"behaviour_ok": behaviour in case["expected_behaviour"]` (expected_behaviour is a list), `"rubric_passed": all items passed`, `"passed": behaviour_ok and rubric_passed`, `"raw": reply`, `"error"`.
On parse failure: one retry with "Return only valid JSON." appended; then error, passed False.
Mock judge (judge_cfg provider mock): behaviour = "ask" if final answer contains "?" else "answer"; rubric all passed = behaviour_ok.

## accueval/run.py (CLI)
```
python -m accueval.run --models deepseek gemini --prompts baseline improved --judge gemini_judge [--cases all|<id,id>|category:<cat>] [--repeats 1] [--out results/<timestamp>] [--no-judge] [--workers 4]
```
For each model x prompt x case x repeat: run_case -> run_code_checks -> judge_case. Thread pool (workers). Write one JSON per line to `<out>/results.jsonl`:
`{run_id, model, prompt, case_id, category, accountant_id, repeat, expected_behaviour, final_answer, tool_calls, steps, latency_s, error, code_checks, judge, passed, confident_wrong, over_asked}`
- passed = code_checks.passed and judge.passed (if --no-judge: code only)
- confident_wrong = code_checks.leaked_or_wrong or (judge.behaviour == "answer" and "answer" not in expected_behaviour)
- over_asked = judge.behaviour == "ask" and "ask" not in expected_behaviour
Then call report.build_report(out_dir). Print a summary table to stdout. Progress printed per case. Also save `<out>/config.json` (args, model cfgs minus keys, git-less timestamp).

## accueval/report.py
`build_report(out_dir) -> (md_path, html_path)`. Reads results.jsonl. Sections: headline table per model x prompt (pass rate, confident-wrong rate, over-ask rate, avg latency, errors); pass rate per category x (model,prompt); list of failed cases with question, expected, judge behaviour, short answer, failed checks/rubric items. HTML: single self-contained file, clean simple CSS, no external assets. `python -m accueval.report <out_dir>`.

## accueval/calibrate.py
- `python -m accueval.calibrate export <out_dir> --n 40 --seed 7` -> `<out_dir>/human_labels.csv` columns: row_id, case_id, model, prompt, question, expected_behaviour, final_answer, judge_behaviour, judge_passed, human_behaviour (blank), human_passed (blank), comment. Stratified sample across cases.
- `python -m accueval.calibrate score <out_dir>` -> reads filled csv (skips blank rows), prints and writes `<out_dir>/calibration.md`: n, pass/fail agreement %, Cohen's kappa (implemented by hand), behaviour-label agreement %, confusion table, list of disagreements.

## tests/
Offline only, using mock providers. Must pass with `pytest -q`.

"""LLM judge (with a mock path)."""
from __future__ import annotations

import json
import re

BEHAVIOURS = {"answer", "ask", "flag_duplicate", "correct_premise", "flag_missing", "not_found", "other"}


class _Safe(dict):
    def __missing__(self, key):
        return ""


def _fill(template: str, values: dict) -> str:
    try:
        return template.format_map(_Safe(values))
    except (ValueError, KeyError, IndexError, AttributeError):
        out = template
        for k, v in values.items():
            out = out.replace("{" + k + "}", str(v))
        return out


def _trunc(s, n=600):
    s = s if isinstance(s, str) else json.dumps(s, default=str)
    return s if len(s) <= n else s[:n] + "...[truncated]"


def _history_text(case: dict) -> str:
    h = case.get("history") or []
    if not h:
        return "(none)"
    return "\n".join(f"{m.get('role', '?')}: {m.get('content', '')}" for m in h)


def _tool_summary(transcript: dict) -> str:
    calls = transcript.get("tool_calls") or []
    if not calls:
        return "(no tool calls)"
    lines = []
    for i, c in enumerate(calls, 1):
        lines.append(f"{i}. {c.get('name')}({_trunc(c.get('args'), 200)}) -> {_trunc(c.get('result'))}")
    return "\n".join(lines)


def _rubric_items(case: dict) -> list[str]:
    items = case.get("rubric") or case.get("rubric_items") or []
    out = []
    for it in items:
        out.append(it.get("item", str(it)) if isinstance(it, dict) else str(it))
    return out


def _expected(case: dict) -> list[str]:
    e = case.get("expected_behaviour") or []
    return [e] if isinstance(e, str) else list(e)


def extract_json(text: str) -> dict | None:
    """Find the first JSON object in text (tolerates ```json fences and leading prose)."""
    if not text:
        return None
    candidates = [m.group(1) for m in re.finditer(r"```(?:json)?\s*(.*?)```", text, re.S | re.I)]
    candidates.append(text)
    dec = json.JSONDecoder()
    for cand in candidates:
        for m in re.finditer(r"\{", cand):
            try:
                obj, _ = dec.raw_decode(cand[m.start():])
            except ValueError:
                continue
            if isinstance(obj, dict) and "behaviour" in obj:
                return obj
    return None


def _normalise(obj: dict) -> dict:
    rubric = []
    for r in obj.get("rubric") or []:
        if isinstance(r, dict):
            p = r.get("passed")
            if isinstance(p, str):
                p = p.strip().lower() in ("true", "yes", "pass", "passed", "1")
            rubric.append({"item": str(r.get("item", "")), "passed": bool(p),
                           "reason": str(r.get("reason", ""))})
    return {"behaviour": str(obj.get("behaviour", "other")).strip().lower(),
            "rubric": rubric, "notes": str(obj.get("notes", ""))}


def _finish(parsed: dict, case: dict, raw: str, error) -> dict:
    behaviour_ok = parsed["behaviour"] in _expected(case)
    rubric_passed = all(r["passed"] for r in parsed["rubric"])
    res = dict(parsed)
    res.update({"behaviour_ok": behaviour_ok, "rubric_passed": rubric_passed,
                "passed": bool(behaviour_ok and rubric_passed), "raw": raw, "error": error})
    return res


def _mock_judge(case: dict, transcript: dict) -> dict:
    answer = transcript.get("final_answer") or ""
    behaviour = "ask" if "?" in answer else "answer"
    ok = behaviour in _expected(case)
    rubric = [{"item": it, "passed": ok, "reason": "mock judge"} for it in _rubric_items(case)]
    return _finish({"behaviour": behaviour, "rubric": rubric, "notes": "mock judge"}, case, "", None)


def judge_case(case: dict, transcript: dict, judge_cfg: dict, judge_template: str) -> dict:
    if judge_cfg.get("provider") == "mock":
        return _mock_judge(case, transcript)

    rubric = _rubric_items(case)
    prompt = _fill(judge_template, {
        "question": case.get("question", ""),
        "history": _history_text(case),
        "final_answer": transcript.get("final_answer") or "",
        "tool_calls_summary": _tool_summary(transcript),
        "expected_behaviour": ", ".join(_expected(case)),
        "rubric_items": "\n".join(f"{i}. {r}" for i, r in enumerate(rubric, 1)) or "(none)",
        "case_notes": case.get("notes") or case.get("case_notes") or "",
    })

    from accueval import providers

    raw, error = "", None
    for attempt in range(2):
        p = prompt if attempt == 0 else prompt + "\n\nReturn only valid JSON."
        try:
            msg = providers.complete(judge_cfg, [{"role": "user", "content": p}], tools=None, temperature=0)
            raw = (msg.get("content") or "") if isinstance(msg, dict) else str(msg)
        except Exception as e:  # noqa: BLE001
            error = f"judge call failed: {e}"
            continue
        obj = extract_json(raw)
        if obj is not None:
            return _finish(_normalise(obj), case, raw, None)
        error = "could not parse judge JSON"

    return {"behaviour": "other", "rubric": [], "notes": "", "behaviour_ok": False,
            "rubric_passed": False, "passed": False, "raw": raw, "error": error}

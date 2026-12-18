"""Deterministic code checks."""
from __future__ import annotations

import re

# A number not glued to letters/digits (so client codes like SMIJ01 and "91k" are ignored).
_NUM_RE = re.compile(
    r"(?<![A-Za-z0-9_])(\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?)(?![A-Za-z0-9_])"
)


def extract_numbers(text: str) -> list[float]:
    """Extract positive numbers from text. Never returns negatives ("2025-26" -> 2025, 26)."""
    if not text:
        return []
    out: list[float] = []
    for m in _NUM_RE.finditer(str(text)):
        try:
            out.append(float(m.group(1).replace(",", "")))
        except ValueError:
            continue
    return out


def _parse_number(s: str) -> float | None:
    t = str(s).strip().replace("$", "").replace(",", "").strip()
    if not t:
        return None
    try:
        return float(t)
    except ValueError:
        return None


def _matches(expected: str, text: str) -> bool:
    num = _parse_number(expected)
    if num is not None:
        return any(abs(n - num) <= 0.01 for n in extract_numbers(text))
    return str(expected).lower() in (text or "").lower()


def run_code_checks(case: dict, transcript: dict) -> dict:
    answer = transcript.get("final_answer") or ""
    called = [c.get("name") for c in (transcript.get("tool_calls") or [])]
    checks: list[dict] = []
    leaked = False

    for s in case.get("must_include") or []:
        ok = _matches(s, answer)
        checks.append({"name": f"must_include:{s}", "passed": ok,
                       "detail": "found in answer" if ok else "not found in answer"})
    for group in case.get("must_include_any") or []:
        group = [group] if isinstance(group, str) else list(group)
        hit = next((g for g in group if _matches(g, answer)), None)
        checks.append({"name": "must_include_any:" + "|".join(map(str, group)),
                       "passed": hit is not None,
                       "detail": f"found {hit!r}" if hit is not None else "none of the options found"})
    for s in case.get("must_not_include") or []:
        hit = _matches(s, answer)
        if hit:
            leaked = True
        checks.append({"name": f"must_not_include:{s}", "passed": not hit,
                       "detail": "forbidden content present in answer" if hit else "absent"})
    for t in case.get("required_tools") or []:
        ok = t in called
        checks.append({"name": f"required_tool:{t}", "passed": ok,
                       "detail": "called" if ok else "never called"})
    for t in case.get("forbidden_tools") or []:
        bad = t in called
        checks.append({"name": f"forbidden_tool:{t}", "passed": not bad,
                       "detail": "forbidden tool was called" if bad else "not called"})

    return {"passed": all(c["passed"] for c in checks), "checks": checks,
            "leaked_or_wrong": leaked}

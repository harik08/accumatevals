"""Tool-using agent loop for a single eval case."""
from __future__ import annotations

import json
import time

from .providers import complete
from .tools import ToolBox


def render_system_prompt(template: str, practice: dict, accountant: dict) -> str:
    p = practice.get("practice", {})
    values = {
        "accountant_name": accountant.get("name", ""),
        "accountant_role": accountant.get("role", ""),
        "accountant_team": accountant.get("team") or "none",
        "today": p.get("today", ""),
        "current_income_year": p.get("current_income_year", ""),
        "last_completed_income_year": p.get("last_completed_income_year", ""),
    }

    class _D(dict):
        def __missing__(self, k):
            return "{" + k + "}"

    return template.format_map(_D(values))


def run_case(case: dict, model_cfg: dict, system_template: str, practice: dict,
             max_steps: int = 8) -> dict:
    start = time.time()
    messages: list = []
    steps = 0
    final = ""
    error = None
    toolbox = None
    try:
        acc = next(a for a in practice["accountants"] if a["id"] == case["accountant_id"])
        toolbox = ToolBox(practice, case["accountant_id"])
        messages.append({"role": "system", "content": render_system_prompt(system_template, practice, acc)})
        for h in case.get("history") or []:
            messages.append({"role": h["role"], "content": h["content"]})
        messages.append({"role": "user", "content": case["question"]})
        schemas = toolbox.schemas()
        while steps < max_steps:
            steps += 1
            reply = complete(model_cfg, messages, tools=schemas)
            tcs = reply.get("tool_calls") or []
            if not tcs:
                final = reply.get("content") or ""
                messages.append({"role": "assistant", "content": final})
                break
            messages.append({
                "role": "assistant",
                "content": reply.get("content"),
                "tool_calls": [{
                    "id": tc["id"], "type": "function",
                    "function": {"name": tc["name"], "arguments": json.dumps(tc["arguments"])},
                } for tc in tcs],
            })
            for tc in tcs:
                result = toolbox.call(tc["name"], tc["arguments"])
                messages.append({"role": "tool", "tool_call_id": tc["id"], "name": tc["name"],
                                 "content": json.dumps(result, default=str)})
        else:
            error = f"max_steps ({max_steps}) reached without a final answer"
    except Exception as e:  # noqa: BLE001
        error = f"{type(e).__name__}: {e}"
        final = ""
    return {
        "final_answer": final,
        "tool_calls": toolbox.log if toolbox else [],
        "messages": messages,
        "steps": steps,
        "latency_s": round(time.time() - start, 3),
        "error": error,
    }

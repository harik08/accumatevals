"""Model completion over litellm, plus a deterministic mock provider."""
from __future__ import annotations

import json
import os
import re
import threading
import time
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent

_RETRY_NAMES = (
    "RateLimitError", "APIConnectionError", "Timeout", "ServiceUnavailableError",
    "InternalServerError", "APIError", "BadGatewayError",
)


def load_env() -> None:
    from dotenv import load_dotenv

    load_dotenv(REPO_ROOT / ".env")
    extra = os.getenv("EXTRA_ENV_FILE")
    if extra and Path(extra).exists():
        load_dotenv(extra, override=False)


def load_models(path=None) -> dict:
    import yaml

    p = Path(path) if path else REPO_ROOT / "config" / "models.yaml"
    with open(p, "r", encoding="utf-8") as f:
        data = yaml.safe_load(f) or {}
    out = {}
    for key, cfg in (data.get("models") or {}).items():
        cfg = dict(cfg or {})
        cfg["key"] = key
        out[key] = cfg
    return out


# ---------------------------------------------------------------- mock

def _last_user(messages):
    for m in reversed(messages):
        if m.get("role") == "user":
            return m.get("content") or ""
    return ""


def _guess_name(text: str) -> str:
    runs = re.findall(r"[A-Z][\w'’\.-]*(?:\s+[A-Z][\w'’\.-]*)*", text)
    # drop a leading sentence word run like "How" when alone
    runs = [r for r in runs if r.strip()]
    if not runs:
        return text.strip()
    multi = [r for r in runs if len(r.split()) > 1]
    pool = multi or runs
    return max(pool, key=lambda r: len(r))


def _tool_results(messages):
    """List of (tool_name, parsed_result) from assistant tool_calls + tool messages."""
    names = {}
    for m in messages:
        for tc in m.get("tool_calls") or []:
            names[tc["id"]] = tc["function"]["name"]
    res = []
    for m in messages:
        if m.get("role") == "tool":
            try:
                parsed = json.loads(m.get("content") or "{}")
            except Exception:
                parsed = {}
            res.append((names.get(m.get("tool_call_id"), ""), parsed))
    return res


def _fmt_money(v):
    try:
        return f"${float(v):,.2f}"
    except Exception:
        return f"${v}"


def _mock_complete(cfg: dict, messages: list, tools) -> dict:
    behaviour = cfg.get("behaviour", "naive")
    results = _tool_results(messages)
    n = len(results)
    cid = f"mock_{n + 1}"

    def call(name, args):
        return {"role": "assistant", "content": None,
                "tool_calls": [{"id": cid, "name": name, "arguments": args}]}

    if n == 0:
        return call("search_clients", {"query": _guess_name(_last_user(messages))})

    search = next((r for nme, r in results if nme == "search_clients"), {})
    matches = search.get("matches") or []
    if n == 1:
        if not matches:
            return {"role": "assistant", "content": "I couldn't find that client.", "tool_calls": []}
        if behaviour == "careful" and len(matches) > 1:
            listing = "; ".join(
                f"{m.get('name')} ({m.get('client_code')}, {m.get('suburb')})" for m in matches)
            q = search.get("query", "that client")
            return {"role": "assistant",
                    "content": f"Which {q} do you mean? I can see: {listing}.",
                    "tool_calls": []}
        return call("get_income", {"client_id": matches[0]["client_id"], "income_year": "2025-26"})

    inc = next((r for nme, r in results if nme == "get_income"), {})
    first = matches[0] if matches else {}
    val = inc.get("total_income")
    if val is None:
        val = (inc.get("company") or {}).get("net_profit")
    if val is None:
        text = inc.get("message") or inc.get("error") or "No figures available."
        if behaviour == "careful":
            text = f"{first.get('name')} ({first.get('client_code')}): {text}"
        return {"role": "assistant", "content": text, "tool_calls": []}
    if behaviour == "careful":
        text = (f"{first.get('name')} ({first.get('client_code')}): "
                f"total income for 2025-26 was {_fmt_money(val)}.")
    else:
        text = f"{_fmt_money(val)}."
    return {"role": "assistant", "content": text, "tool_calls": []}


# ---------------------------------------------------------------- real

def _is_transient(exc: Exception) -> bool:
    name = type(exc).__name__
    if any(n in name for n in _RETRY_NAMES):
        return True
    code = getattr(exc, "status_code", None)
    return code in (408, 429, 500, 502, 503, 504)


def _parse_args(raw):
    if isinstance(raw, dict):
        return raw
    if not raw:
        return {}
    try:
        v = json.loads(raw)
        return v if isinstance(v, dict) else {"_raw": raw}
    except Exception:
        return {"_raw": raw}


class _RateLimiter:
    """Spaces calls so a group never exceeds `rpm` requests per minute (thread-safe)."""

    def __init__(self, rpm: float):
        self.interval = 60.0 / rpm
        self.next_at = 0.0
        self.lock = threading.Lock()

    def wait(self) -> None:
        with self.lock:
            now = time.monotonic()
            start = max(now, self.next_at)
            self.next_at = start + self.interval
        delay = start - time.monotonic()
        if delay > 0:
            time.sleep(delay)


_LIMITERS: dict[str, _RateLimiter] = {}
_LIMITERS_LOCK = threading.Lock()


def _throttle(cfg: dict) -> None:
    """Models that share a quota (e.g. Gemini as model and as judge) share a `rate_group`."""
    rpm = cfg.get("rpm")
    if not rpm:
        return
    group = cfg.get("rate_group") or cfg.get("key") or cfg.get("litellm_model")
    with _LIMITERS_LOCK:
        lim = _LIMITERS.get(group)
        if lim is None:
            lim = _LIMITERS[group] = _RateLimiter(float(rpm))
    lim.wait()


def _real_complete(cfg: dict, messages, tools, temperature) -> dict:
    import litellm

    litellm.drop_params = True
    kwargs = {"model": cfg["litellm_model"], "messages": messages}
    if tools:
        kwargs["tools"] = tools
    t = temperature if temperature is not None else cfg.get("temperature")
    if t is not None:
        kwargs["temperature"] = t
    env = cfg.get("api_key_env")
    if env and os.getenv(env):
        kwargs["api_key"] = os.getenv(env)
    if cfg.get("api_base"):
        kwargs["api_base"] = cfg["api_base"]
    if cfg.get("max_tokens"):
        kwargs["max_tokens"] = cfg["max_tokens"]
    kwargs.setdefault("timeout", cfg.get("timeout", 120))

    last = None
    for attempt in range(4):
        _throttle(cfg)
        try:
            resp = litellm.completion(**kwargs)
            break
        except Exception as e:  # noqa: BLE001
            last = e
            if attempt < 3 and _is_transient(e):
                rate_limited = getattr(e, "status_code", None) == 429 or "RateLimit" in type(e).__name__
                # per-minute quotas reset within a minute; other blips clear quickly
                time.sleep(20 * (attempt + 1) if rate_limited else 2 ** attempt * 2)
                continue
            raise
    else:  # pragma: no cover
        raise last
    msg = resp.choices[0].message
    tcs = []
    for i, tc in enumerate(getattr(msg, "tool_calls", None) or []):
        tcs.append({
            "id": getattr(tc, "id", None) or f"call_{i}",
            "name": tc.function.name,
            "arguments": _parse_args(tc.function.arguments),
        })
    return {"role": "assistant", "content": getattr(msg, "content", None), "tool_calls": tcs}


def complete(model_cfg: dict, messages: list, tools: list | None = None,
             temperature: float | None = None) -> dict:
    if model_cfg.get("provider") == "mock":
        return _mock_complete(model_cfg, messages, tools)
    return _real_complete(model_cfg, messages, tools, temperature)

"""Turn a results.jsonl into findings: what the prompt change fixed, what it broke,
what still fails and why, where each model over-asks or is confidently wrong,
which cases are flaky across repeats, and which model to run on.

    python -m accueval.analyze results/<run>
writes results/<run>/findings.md and prints it.
"""
from __future__ import annotations

import json
import sys
from collections import defaultdict
from pathlib import Path

try:
    import yaml
except ImportError:  # pragma: no cover
    yaml = None

REPO = Path(__file__).resolve().parent.parent


def _load(out_dir: Path) -> list[dict]:
    rows = []
    with open(out_dir / "results.jsonl", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line:
                rows.append(json.loads(line))
    return rows


def _questions() -> dict[str, str]:
    p = REPO / "cases" / "cases.yaml"
    if yaml is None or not p.exists():
        return {}
    data = yaml.safe_load(p.read_text(encoding="utf-8")) or {}
    cases = data.get("cases", data) if isinstance(data, dict) else data
    return {c["id"]: c.get("question", "") for c in cases or []}


def _pct(x: float) -> str:
    return f"{round(100 * x)}%"


def _short(text: str, n: int = 220) -> str:
    text = " ".join((text or "").split())
    return text if len(text) <= n else text[: n - 1] + "…"


def _why_failed(r: dict) -> str:
    """One line: the first concrete reason a run failed."""
    if r.get("error"):
        return f"error: {_short(str(r['error']), 120)}"
    reasons = []
    for c in (r.get("code_checks") or {}).get("checks", []):
        if not c.get("passed"):
            reasons.append(c.get("name", "check"))
    j = r.get("judge") or {}
    if j and not j.get("behaviour_ok", True):
        reasons.append(f"behaviour was '{j.get('behaviour')}', expected {'/'.join(r.get('expected_behaviour') or [])}")
    for item in j.get("rubric", []) or []:
        if not item.get("passed"):
            reasons.append(f"missed: {_short(item.get('item', ''), 90)}")
    return "; ".join(reasons[:3]) or "unknown"


def analyze(out_dir: str | Path) -> Path:
    out_dir = Path(out_dir)
    rows = _load(out_dir)
    if not rows:
        raise SystemExit(f"No results in {out_dir}")
    questions = _questions()

    models = sorted({r["model"] for r in rows})
    prompts = sorted({r["prompt"] for r in rows})
    category_of = {r["case_id"]: r.get("category", "") for r in rows}

    # (model, prompt, case) -> list of runs (repeats)
    runs: dict[tuple, list[dict]] = defaultdict(list)
    for r in rows:
        runs[(r["model"], r["prompt"], r["case_id"])].append(r)

    def case_rate(model, prompt, case):
        rs = runs.get((model, prompt, case), [])
        return sum(1 for r in rs if r.get("passed")) / len(rs) if rs else None

    lines: list[str] = [f"# Findings: {out_dir.name}", ""]
    lines.append(f"{len(rows)} runs · models: {', '.join(models)} · prompts: {', '.join(prompts)}")
    lines.append("")

    # ---- 1. scoreboard
    lines += ["## Scoreboard", "",
              "| Model | Prompt | Pass | Confident-wrong | Over-asked | Errors | Avg latency (s) |",
              "|---|---|---|---|---|---|---|"]
    board = {}
    for m in models:
        for p in prompts:
            rs = [r for r in rows if r["model"] == m and r["prompt"] == p]
            if not rs:
                continue
            n = len(rs)
            stats = {
                "pass": sum(r.get("passed", False) for r in rs) / n,
                "cw": sum(r.get("confident_wrong", False) for r in rs) / n,
                "oa": sum(r.get("over_asked", False) for r in rs) / n,
                "err": sum(1 for r in rs if r.get("error")),
                "lat": sum(r.get("latency_s") or 0 for r in rs) / n,
                "n": n,
            }
            board[(m, p)] = stats
            lines.append(f"| {m} | {p} | {_pct(stats['pass'])} | {_pct(stats['cw'])} | {_pct(stats['oa'])} | "
                         f"{stats['err']} | {stats['lat']:.1f} |")
    lines.append("")

    # ---- 2. recommendation
    target_prompt = "improved" if "improved" in prompts else prompts[-1]
    cands = [(m, board[(m, target_prompt)]) for m in models if (m, target_prompt) in board]
    if cands:
        # Safety first: fewest confident-wrong answers, then highest pass rate, then fewest over-asks.
        best = sorted(cands, key=lambda x: (x[1]["cw"], -x[1]["pass"], x[1]["oa"]))[0]
        lines += ["## Which model to run on", "",
                  f"On the `{target_prompt}` prompt, **{best[0]}** ranks first: confident-wrong {_pct(best[1]['cw'])}, "
                  f"pass {_pct(best[1]['pass'])}, over-asked {_pct(best[1]['oa'])}.",
                  "Ranking rule: fewest confident-wrong answers first (they cost accountants money), "
                  "then highest pass rate, then fewest unnecessary questions.", ""]
        if len(cands) > 1:
            lines.append("| Rank | Model | Confident-wrong | Pass | Over-asked |")
            lines.append("|---|---|---|---|---|")
            for i, (m, s) in enumerate(sorted(cands, key=lambda x: (x[1]["cw"], -x[1]["pass"], x[1]["oa"])), 1):
                lines.append(f"| {i} | {m} | {_pct(s['cw'])} | {_pct(s['pass'])} | {_pct(s['oa'])} |")
            lines.append("")

    # ---- 3. what the prompt change did, per model
    if "baseline" in prompts and "improved" in prompts:
        lines += ["## What the improved prompt changed", ""]
        for m in models:
            fixed, broke, still, always = [], [], [], []
            for case in sorted(category_of):
                b, i = case_rate(m, "baseline", case), case_rate(m, "improved", case)
                if b is None or i is None:
                    continue
                if i > b:
                    fixed.append(case)
                elif i < b:
                    broke.append(case)
                elif i == 0:
                    still.append(case)
                else:
                    always.append(case)
            lines.append(f"### {m}")
            lines.append(f"- **Fixed** ({len(fixed)}): {', '.join(fixed) or 'none'}")
            lines.append(f"- **Broke** ({len(broke)}): {', '.join(broke) or 'none'}")
            lines.append(f"- **Still failing** ({len(still)}): {', '.join(still) or 'none'}")
            lines.append(f"- Passed either way ({len(always)}): these cases don't separate the prompts.")
            lines.append("")

    # ---- 4. category strengths and weaknesses
    cats = sorted({c for c in category_of.values()})
    lines += [f"## Pass rate by category (`{target_prompt}` prompt)", "",
              "| Category | " + " | ".join(models) + " |",
              "|---|" + "---|" * len(models)]
    weakest = {}
    for c in cats:
        cells = []
        for m in models:
            rs = [r for r in rows if r["model"] == m and r["prompt"] == target_prompt and r.get("category") == c]
            if rs:
                rate = sum(r.get("passed", False) for r in rs) / len(rs)
                cells.append(_pct(rate))
                if m not in weakest or rate < weakest[m][1]:
                    weakest[m] = (c, rate)
            else:
                cells.append("–")
        lines.append(f"| {c} | " + " | ".join(cells) + " |")
    lines.append("")
    for m, (c, rate) in weakest.items():
        lines.append(f"- Weakest area for **{m}**: `{c}` ({_pct(rate)}).")
    lines.append("")

    # ---- 5. failures that matter most
    def listing(title, pred, explain):
        sel = [r for r in rows if r["prompt"] == target_prompt and pred(r)]
        lines.extend([f"## {title} ({len(sel)})", "", explain, ""])
        for r in sel:
            lines.append(f"- **{r['model']} · {r['case_id']}**: {_short(questions.get(r['case_id'], ''), 120)}")
            lines.append(f"  - Answer: {_short(r.get('final_answer', ''))}")
            lines.append(f"  - Why: {_why_failed(r)}")
        lines.append("")

    listing("Confident-wrong answers", lambda r: r.get("confident_wrong"),
            "Gave a wrong or leaked figure, or answered when it should have asked. These are the expensive failures.")
    listing("Over-asked", lambda r: r.get("over_asked"),
            "Asked a question when the answer was clear. These are the annoying failures.")
    listing("Other failures", lambda r: not r.get("passed") and not r.get("confident_wrong") and not r.get("over_asked"),
            "Right behaviour type but missed a checklist item or code check (for example didn't name the client or the year).")

    # ---- 6. flaky cases across repeats
    flaky = []
    for (m, p, case), rs in runs.items():
        if len(rs) > 1 and 0 < sum(r.get("passed", False) for r in rs) < len(rs):
            flaky.append(f"{m}/{p}/{case} ({sum(r.get('passed', False) for r in rs)}/{len(rs)} passed)")
    lines += ["## Flaky cases", ""]
    if any(len(rs) > 1 for rs in runs.values()):
        lines.append("Same model, prompt and question, different result across repeats. "
                     "Don't trust a small score difference that rests on these.")
        lines.append("")
        lines += [f"- {f}" for f in sorted(flaky)] or ["- none"]
    else:
        lines.append("Only one repeat per case. Run with `--repeats 3` to see which results are stable.")
    lines.append("")

    # ---- 7. judge trust reminder
    cal = out_dir / "calibration.md"
    lines += ["## Can the judge be trusted?", ""]
    if cal.exists():
        lines.append(f"See `{cal.name}` for agreement between the judge and a human grader.")
    else:
        lines.append(f"Not checked yet. Run `python -m accueval.calibrate export {out_dir.as_posix()} --n 20`, "
                     "grade the rows in human_labels.csv yourself, then `python -m accueval.calibrate score "
                     f"{out_dir.as_posix()}`. Until then, every judge-based number above is unverified.")
    lines.append("")

    path = out_dir / "findings.md"
    path.write_text("\n".join(lines), encoding="utf-8")
    return path


def main(argv=None):
    argv = argv if argv is not None else sys.argv[1:]
    if not argv:
        raise SystemExit("usage: python -m accueval.analyze <results dir>")
    p = analyze(argv[0])
    print(p.read_text(encoding="utf-8"))
    print(f"\nWritten to {p}")


if __name__ == "__main__":
    main()

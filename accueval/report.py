"""Markdown + HTML report from results.jsonl."""
from __future__ import annotations

import html
import json
import sys
from collections import defaultdict
from pathlib import Path


def _load(out_dir: Path) -> list[dict]:
    rows = []
    with open(out_dir / "results.jsonl", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line:
                rows.append(json.loads(line))
    return rows


def _questions() -> dict[str, dict]:
    try:
        import yaml

        p = Path(__file__).resolve().parent.parent / "cases" / "cases.yaml"
        data = yaml.safe_load(p.read_text(encoding="utf-8"))
        cases = data.get("cases", data) if isinstance(data, dict) else data
        return {c["id"]: c for c in cases if isinstance(c, dict) and "id" in c}
    except Exception:  # noqa: BLE001
        return {}


def _stats(rows: list[dict]) -> dict:
    n = len(rows) or 1
    lat = [r.get("latency_s") or 0 for r in rows]
    return {
        "n": len(rows),
        "pass": sum(1 for r in rows if r.get("passed")) / n,
        "cw": sum(1 for r in rows if r.get("confident_wrong")) / n,
        "oa": sum(1 for r in rows if r.get("over_asked")) / n,
        "lat": sum(lat) / n,
        "err": sum(1 for r in rows if r.get("error")),
    }


def _pct(x: float) -> str:
    return f"{x * 100:.0f}%"


def _failed_checks(r: dict) -> list[str]:
    return [f"{c['name']}: {c.get('detail', '')}" for c in (r.get("code_checks") or {}).get("checks", [])
            if not c.get("passed")]


def _failed_rubric(r: dict) -> list[str]:
    j = r.get("judge") or {}
    return [f"{x.get('item', '')} -- {x.get('reason', '')}" for x in j.get("rubric", []) if not x.get("passed")]


def _color(rate: float) -> str:
    rate = max(0.0, min(1.0, rate))
    hue = int(120 * rate)  # 0 red .. 120 green
    return f"hsl({hue}, 65%, 82%)"


def build_report(out_dir) -> tuple[Path, Path]:
    out_dir = Path(out_dir)
    rows = _load(out_dir)
    qs = _questions()
    groups: dict[tuple, list[dict]] = defaultdict(list)
    for r in rows:
        groups[(r["model"], r["prompt"])].append(r)
    keys = sorted(groups)
    cats = sorted({r.get("category") or "uncategorised" for r in rows})
    failed = [r for r in rows if not r.get("passed")]

    def qinfo(r):
        c = qs.get(r.get("case_id"), {})
        return r.get("question") or c.get("question") or "(question not available)"

    # ---------- markdown ----------
    md = ["# Eval report", "", f"{len(rows)} runs, {len(keys)} model/prompt combinations.", "",
          "## Headline", "",
          "| Model | Prompt | Runs | Pass | Confident-wrong | Over-asked | Avg latency (s) | Errors |",
          "|---|---|---|---|---|---|---|---|"]
    for k in keys:
        s = _stats(groups[k])
        md.append(f"| {k[0]} | {k[1]} | {s['n']} | {_pct(s['pass'])} | {_pct(s['cw'])} | {_pct(s['oa'])} "
                  f"| {s['lat']:.1f} | {s['err']} |")
    md += ["", "## Pass rate by category", "",
           "| Category | " + " | ".join(f"{m}/{p}" for m, p in keys) + " |",
           "|---|" + "---|" * len(keys)]
    for c in cats:
        cells = []
        for k in keys:
            sub = [r for r in groups[k] if (r.get("category") or "uncategorised") == c]
            cells.append(_pct(_stats(sub)["pass"]) + f" ({len(sub)})" if sub else "-")
        md.append(f"| {c} | " + " | ".join(cells) + " |")
    md += ["", f"## Failed cases ({len(failed)})", ""]
    for r in failed:
        j = r.get("judge") or {}
        ans = (r.get("final_answer") or "").strip().replace("\n", " ")
        md += [f"### {r['case_id']} - {r['model']} / {r['prompt']} (repeat {r.get('repeat', 0)})", "",
               f"- Question: {qinfo(r)}",
               f"- Expected: {', '.join(r.get('expected_behaviour') or [])}",
               f"- Judge behaviour: {j.get('behaviour', 'n/a')}",
               f"- Answer: {ans[:400]}"]
        if r.get("error"):
            md.append(f"- Error: {r['error']}")
        for x in _failed_checks(r):
            md.append(f"- Failed check: {x}")
        for x in _failed_rubric(r):
            md.append(f"- Failed rubric: {x}")
        md.append("")
    md_path = out_dir / "report.md"
    md_path.write_text("\n".join(md), encoding="utf-8")

    # ---------- html ----------
    e = html.escape
    h = ["<!DOCTYPE html><html lang='en'><head><meta charset='utf-8'><title>Eval report</title><style>",
         "body{font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,Helvetica,Arial,sans-serif;"
         "max-width:1100px;margin:2em auto;padding:0 1em;color:#1f2933;line-height:1.5}",
         "h1{margin-bottom:.2em}h2{margin-top:2em;border-bottom:1px solid #d9dee3;padding-bottom:.2em}",
         "table{border-collapse:collapse;width:100%;margin:1em 0;font-size:.92em}",
         "th,td{border:1px solid #d9dee3;padding:6px 10px;text-align:left}th{background:#f3f5f7}",
         "td.n{text-align:right;font-variant-numeric:tabular-nums}",
         ".how{background:#f3f7fb;border-left:4px solid #5b8def;padding:.6em 1em;border-radius:4px}",
         "details{border:1px solid #d9dee3;border-radius:6px;margin:.6em 0;padding:.4em .8em;background:#fff}",
         "summary{cursor:pointer;font-weight:600}",
         "pre{white-space:pre-wrap;word-wrap:break-word;background:#f6f8fa;padding:.6em;border-radius:4px}",
         ".tag{display:inline-block;font-size:.8em;padding:1px 7px;border-radius:9px;background:#fde2e2;"
         "color:#8a1c1c;margin-left:6px;font-weight:500}",
         ".lbl{font-weight:600;margin-top:.7em}",
         "</style></head><body>",
         "<h1>Eval report</h1>",
         f"<p>{len(rows)} runs across {len(keys)} model/prompt combinations.</p>",
         "<p class='how'><strong>How to read this.</strong> A run <em>passes</em> when the code checks and the "
         "judge both passed. <em>Confident-wrong</em> means a wrong or leaked number, or the assistant answered "
         "when it should have asked. <em>Over-asked</em> means it asked a question when it should have just "
         "answered.</p>",
         "<h2>Headline</h2><table><tr><th>Model</th><th>Prompt</th><th>Runs</th><th>Pass</th>"
         "<th>Confident-wrong</th><th>Over-asked</th><th>Avg latency (s)</th><th>Errors</th></tr>"]
    for k in keys:
        s = _stats(groups[k])
        h.append(f"<tr><td>{e(k[0])}</td><td>{e(k[1])}</td><td class='n'>{s['n']}</td>"
                 f"<td class='n' style='background:{_color(s['pass'])}'>{_pct(s['pass'])}</td>"
                 f"<td class='n' style='background:{_color(1 - s['cw'])}'>{_pct(s['cw'])}</td>"
                 f"<td class='n' style='background:{_color(1 - s['oa'])}'>{_pct(s['oa'])}</td>"
                 f"<td class='n'>{s['lat']:.1f}</td><td class='n'>{s['err']}</td></tr>")
    h.append("</table><h2>Pass rate by category</h2><table><tr><th>Category</th>" +
             "".join(f"<th>{e(m)}<br>{e(p)}</th>" for m, p in keys) + "</tr>")
    for c in cats:
        h.append(f"<tr><td>{e(c)}</td>")
        for k in keys:
            sub = [r for r in groups[k] if (r.get("category") or "uncategorised") == c]
            if sub:
                rate = _stats(sub)["pass"]
                h.append(f"<td class='n' style='background:{_color(rate)}'>{_pct(rate)} ({len(sub)})</td>")
            else:
                h.append("<td class='n'>-</td>")
        h.append("</tr>")
    h.append(f"</table><h2>Failed cases ({len(failed)})</h2>")
    for r in failed:
        j = r.get("judge") or {}
        tags = ""
        if r.get("confident_wrong"):
            tags += "<span class='tag'>confident-wrong</span>"
        if r.get("over_asked"):
            tags += "<span class='tag'>over-asked</span>"
        h.append(f"<details><summary>{e(str(r['case_id']))} &middot; {e(r['model'])} / {e(r['prompt'])}"
                 f" (repeat {e(str(r.get('repeat', 0)))}){tags}</summary>")
        h.append(f"<div class='lbl'>Question</div><pre>{e(qinfo(r))}</pre>")
        h.append(f"<div class='lbl'>Expected behaviour</div><p>{e(', '.join(r.get('expected_behaviour') or []))}</p>")
        h.append(f"<div class='lbl'>Judge behaviour</div><p>{e(str(j.get('behaviour', 'n/a')))}</p>")
        h.append(f"<div class='lbl'>Model answer</div><pre>{e(r.get('final_answer') or '')}</pre>")
        if r.get("error"):
            h.append(f"<div class='lbl'>Error</div><pre>{e(str(r['error']))}</pre>")
        fc, fr = _failed_checks(r), _failed_rubric(r)
        if fc:
            h.append("<div class='lbl'>Failed checks</div><ul>" + "".join(f"<li>{e(x)}</li>" for x in fc) + "</ul>")
        if fr:
            h.append("<div class='lbl'>Failed rubric items</div><ul>" + "".join(f"<li>{e(x)}</li>" for x in fr) + "</ul>")
        h.append("</details>")
    h.append("</body></html>")
    html_path = out_dir / "report.html"
    html_path.write_text("\n".join(h), encoding="utf-8")
    return md_path, html_path


def main(argv=None) -> None:
    argv = sys.argv[1:] if argv is None else argv
    if not argv:
        print("usage: python -m accueval.report <out_dir>")
        raise SystemExit(2)
    md, hp = build_report(argv[0])
    print(md)
    print(hp)


if __name__ == "__main__":
    main()

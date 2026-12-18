"""Judge-vs-human calibration: export a labelling sheet, then score agreement."""
from __future__ import annotations

import argparse
import csv
import json
import random
from collections import Counter, defaultdict
from pathlib import Path

FIELDS = ["row_id", "case_id", "model", "prompt", "question", "expected_behaviour", "final_answer",
          "judge_behaviour", "judge_passed", "human_behaviour", "human_passed", "comment"]


def _load(out_dir: Path) -> list[dict]:
    with open(out_dir / "results.jsonl", encoding="utf-8") as f:
        return [json.loads(l) for l in f if l.strip()]


def export(out_dir, n: int = 40, seed: int = 7) -> Path:
    out_dir = Path(out_dir)
    rows = _load(out_dir)
    try:
        from accueval.report import _questions
        qs = _questions()
    except Exception:  # noqa: BLE001
        qs = {}
    by_case = defaultdict(list)
    for r in rows:
        by_case[r["case_id"]].append(r)
    rng = random.Random(seed)
    for v in by_case.values():
        rng.shuffle(v)
    case_ids = sorted(by_case)
    rng.shuffle(case_ids)
    picked: list[dict] = []
    while len(picked) < n and any(by_case.values()):  # round-robin across cases
        for cid in case_ids:
            if by_case[cid] and len(picked) < n:
                picked.append(by_case[cid].pop())
    rng.shuffle(picked)
    path = out_dir / "human_labels.csv"
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=FIELDS)
        w.writeheader()
        for i, r in enumerate(picked, 1):
            j = r.get("judge") or {}
            w.writerow({
                "row_id": i, "case_id": r["case_id"], "model": r["model"], "prompt": r["prompt"],
                "question": r.get("question") or qs.get(r["case_id"], {}).get("question", ""),
                "expected_behaviour": "|".join(r.get("expected_behaviour") or []),
                "final_answer": r.get("final_answer", ""),
                "judge_behaviour": j.get("behaviour", ""),
                "judge_passed": j.get("passed", ""),
                "human_behaviour": "", "human_passed": "", "comment": ""})
    return path


def _bool(v) -> bool | None:
    s = str(v).strip().lower()
    if s in ("true", "1", "yes", "y", "pass", "passed", "t"):
        return True
    if s in ("false", "0", "no", "n", "fail", "failed", "f"):
        return False
    return None


def cohens_kappa(a: list, b: list) -> float:
    n = len(a)
    if n == 0:
        return float("nan")
    po = sum(1 for x, y in zip(a, b) if x == y) / n
    ca, cb = Counter(a), Counter(b)
    pe = sum((ca[l] / n) * (cb[l] / n) for l in set(ca) | set(cb))
    if pe == 1:
        return 1.0 if po == 1 else 0.0
    return (po - pe) / (1 - pe)


def score(out_dir) -> Path:
    out_dir = Path(out_dir)
    with open(out_dir / "human_labels.csv", newline="", encoding="utf-8") as f:
        rows = [r for r in csv.DictReader(f) if _bool(r.get("human_passed", "")) is not None]
    n = len(rows)
    jp = [_bool(r["judge_passed"]) for r in rows]
    hp = [_bool(r["human_passed"]) for r in rows]
    agree = sum(1 for x, y in zip(jp, hp) if x == y)
    kappa = cohens_kappa(jp, hp)
    brows = [r for r in rows if r.get("human_behaviour", "").strip()]
    bagree = sum(1 for r in brows if r["judge_behaviour"].strip().lower() == r["human_behaviour"].strip().lower())

    tp = sum(1 for x, y in zip(jp, hp) if x and y)
    fp = sum(1 for x, y in zip(jp, hp) if x and not y)
    fn = sum(1 for x, y in zip(jp, hp) if not x and y)
    tn = sum(1 for x, y in zip(jp, hp) if not x and not y)
    lines = ["# Judge calibration", "", f"- Labelled rows: {n}"]
    if n:
        lines += [f"- Pass/fail agreement: {agree}/{n} ({agree / n * 100:.1f}%)",
                  f"- Cohen's kappa (pass/fail): {kappa:.3f}"]
    if brows:
        lines.append(f"- Behaviour-label agreement: {bagree}/{len(brows)} ({bagree / len(brows) * 100:.1f}%)")
    lines += ["", "## Confusion (rows = judge, cols = human)", "",
              "| | human pass | human fail |", "|---|---|---|",
              f"| judge pass | {tp} | {fp} |", f"| judge fail | {fn} | {tn} |", "",
              "## Disagreements", ""]
    dis = [r for r, x, y in zip(rows, jp, hp) if x != y]
    if not dis:
        lines.append("None.")
    for r in dis:
        lines.append(f"- row {r['row_id']} ({r['case_id']}, {r['model']}/{r['prompt']}): judge "
                     f"{r['judge_behaviour']}/{'pass' if _bool(r['judge_passed']) else 'fail'}, human "
                     f"{r.get('human_behaviour') or '?'}/{'pass' if _bool(r['human_passed']) else 'fail'}. "
                     f"{r.get('comment', '')}")
    text = "\n".join(lines) + "\n"
    print(text)
    path = out_dir / "calibration.md"
    path.write_text(text, encoding="utf-8")
    return path


def main(argv=None) -> None:
    ap = argparse.ArgumentParser(prog="accueval.calibrate")
    sub = ap.add_subparsers(dest="cmd", required=True)
    e = sub.add_parser("export")
    e.add_argument("out_dir")
    e.add_argument("--n", type=int, default=40)
    e.add_argument("--seed", type=int, default=7)
    s = sub.add_parser("score")
    s.add_argument("out_dir")
    a = ap.parse_args(argv)
    if a.cmd == "export":
        print(export(a.out_dir, a.n, a.seed))
    else:
        score(a.out_dir)


if __name__ == "__main__":
    main()

"""CLI: python -m accueval.run --models a b --prompts baseline improved --judge gemini_judge"""
from __future__ import annotations

import argparse
import json
import os
import sys
import threading
import traceback
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime
from pathlib import Path

from .providers import REPO_ROOT, load_env, load_models


def load_cases(path=None) -> list:
    import yaml

    p = Path(path) if path else REPO_ROOT / "cases" / "cases.yaml"
    with open(p, "r", encoding="utf-8") as f:
        data = yaml.safe_load(f) or {}
    return data["cases"] if isinstance(data, dict) else data


def select_cases(cases: list, spec: str) -> list:
    spec = (spec or "all").strip()
    if spec == "all":
        return cases
    if spec.startswith("category:"):
        cat = spec.split(":", 1)[1]
        out = [c for c in cases if c.get("category") == cat]
        if not out:
            raise SystemExit(f"No cases in category '{cat}'")
        return out
    ids = [s.strip() for s in spec.split(",") if s.strip()]
    by_id = {c["id"]: c for c in cases}
    missing = [i for i in ids if i not in by_id]
    if missing:
        raise SystemExit(f"Unknown case ids: {', '.join(missing)}")
    return [by_id[i] for i in ids]


def _missing_key(cfg: dict):
    env = cfg.get("api_key_env")
    if cfg.get("provider") != "mock" and env and not os.getenv(env):
        return env
    return None


def _safe_cfg(cfg: dict) -> dict:
    return {k: v for k, v in cfg.items() if "key" not in k.lower() or k in ("key", "api_key_env")}


def execute_one(job: dict, practice: dict, templates: dict, judge_template: str,
                judge_cfg, no_judge: bool) -> dict:
    from .agent import run_case
    from .checks import run_code_checks

    case = job["case"]
    model_cfg = job["model_cfg"]
    tr = run_case(case, model_cfg, templates[job["prompt"]], practice)
    cc = run_code_checks(case, tr)
    judge = None
    if not no_judge and judge_cfg is not None:
        try:
            from .judge import judge_case
            judge = judge_case(case, tr, judge_cfg, judge_template)
        except Exception as e:  # noqa: BLE001
            judge = {"behaviour": None, "passed": False, "error": f"{type(e).__name__}: {e}"}
    expected = case.get("expected_behaviour") or []
    if isinstance(expected, str):
        expected = [expected]
    passed = bool(cc.get("passed")) and (True if judge is None else bool(judge.get("passed")))
    if tr.get("error"):
        passed = False
    jb = judge.get("behaviour") if judge else None
    return {
        "run_id": job["run_id"],
        "model": job["model"],
        "judge_model": (judge_cfg or {}).get("key"),
        "prompt": job["prompt"],
        "case_id": case["id"],
        "category": case.get("category"),
        "accountant_id": case.get("accountant_id"),
        "repeat": job["repeat"],
        "question": case.get("question"),
        "expected_behaviour": expected,
        "final_answer": tr["final_answer"],
        "tool_calls": tr["tool_calls"],
        "steps": tr["steps"],
        "latency_s": tr["latency_s"],
        "error": tr["error"],
        "code_checks": cc,
        "judge": judge,
        "passed": passed,
        "confident_wrong": bool(cc.get("leaked_or_wrong")) or (jb == "answer" and "answer" not in expected),
        "over_asked": jb == "ask" and "ask" not in expected,
    }


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="accueval.run")
    ap.add_argument("--models", nargs="+", required=True)
    ap.add_argument("--prompts", nargs="+", default=["baseline"])
    ap.add_argument("--judge", default=None, help="judge model key from config/models.yaml")
    ap.add_argument("--cases", default="all")
    ap.add_argument("--repeats", type=int, default=1)
    ap.add_argument("--out", default=None)
    ap.add_argument("--no-judge", action="store_true")
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--models-file", default=None)
    ap.add_argument("--cases-file", default=None)
    ap.add_argument("--resume", action="store_true",
                    help="with --out: skip runs already completed there; re-run ones that errored")
    args = ap.parse_args(argv)

    load_env()
    from .data import load_practice

    practice = load_practice()
    registry = load_models(args.models_file)
    cases = select_cases(load_cases(args.cases_file), args.cases)

    models = {}
    for m in args.models:
        if m not in registry:
            print(f"[skip] unknown model '{m}' (not in config/models.yaml)", file=sys.stderr)
            continue
        miss = _missing_key(registry[m])
        if miss:
            print(f"[skip] model '{m}': environment variable {miss} is not set "
                  f"(add it to .env); skipping this model.", file=sys.stderr)
            continue
        models[m] = registry[m]
    if not models:
        print("No runnable models. Nothing to do.", file=sys.stderr)
        return 1

    templates = {}
    for p in args.prompts:
        f = REPO_ROOT / "prompts" / f"{p}.md"
        if not f.exists():
            print(f"Prompt file not found: {f}", file=sys.stderr)
            return 1
        templates[p] = f.read_text(encoding="utf-8")

    judge_cfg = None
    judge_template = ""
    if not args.no_judge:
        if not args.judge:
            print("--judge is required unless --no-judge is given.", file=sys.stderr)
            return 1
        if args.judge not in registry:
            print(f"Unknown judge model '{args.judge}'.", file=sys.stderr)
            return 1
        miss = _missing_key(registry[args.judge])
        if miss:
            print(f"Judge '{args.judge}': environment variable {miss} is not set. "
                  f"Set it or use --no-judge.", file=sys.stderr)
            return 1
        judge_cfg = registry[args.judge]
        judge_template = (REPO_ROOT / "prompts" / "judge.md").read_text(encoding="utf-8")

    now = datetime.now()
    out_dir = Path(args.out) if args.out else REPO_ROOT / "results" / now.strftime("%Y%m%d-%H%M%S")
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "config.json").write_text(json.dumps({
        "timestamp": now.isoformat(timespec="seconds"),
        "args": vars(args),
        "models": {k: _safe_cfg(v) for k, v in models.items()},
        "judge": _safe_cfg(judge_cfg) if judge_cfg else None,
        "n_cases": len(cases),
    }, indent=2, default=str), encoding="utf-8")

    jobs = []
    n = 0
    for m, mcfg in models.items():
        for p in args.prompts:
            for case in cases:
                for r in range(args.repeats):
                    n += 1
                    jobs.append({"run_id": f"r{n:05d}", "model": m, "model_cfg": mcfg,
                                 "prompt": p, "case": case, "repeat": r})
    results_path = out_dir / "results.jsonl"
    if args.resume and results_path.exists():
        kept, done_keys = [], set()
        for line in results_path.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            row = json.loads(line)
            if row.get("error") or (row.get("judge") or {}).get("error"):
                continue  # failed for a technical reason: run it again
            kept.append(line)
            done_keys.add((row["model"], row["prompt"], row["case_id"], row.get("repeat", 0)))
        results_path.write_text("".join(l + "\n" for l in kept), encoding="utf-8")
        before = len(jobs)
        jobs = [j for j in jobs if (j["model"], j["prompt"], j["case"]["id"], j["repeat"]) not in done_keys]
        print(f"Resuming: {before - len(jobs)} already done, {len(jobs)} to run.")
    total = len(jobs)
    print(f"Running {total} jobs ({len(models)} models x {len(args.prompts)} prompts x "
          f"{len(cases)} cases x {args.repeats} repeats) -> {out_dir}")

    lock = threading.Lock()
    results = []
    done = 0
    with open(results_path, "a", encoding="utf-8") as fh, \
            ThreadPoolExecutor(max_workers=max(1, args.workers)) as ex:
        futs = {ex.submit(execute_one, j, practice, templates, judge_template,
                          judge_cfg, args.no_judge): j for j in jobs}
        for fut in as_completed(futs):
            j = futs[fut]
            try:
                res = fut.result()
            except Exception as e:  # noqa: BLE001
                traceback.print_exc()
                res = {"run_id": j["run_id"], "model": j["model"], "prompt": j["prompt"],
                       "case_id": j["case"]["id"], "category": j["case"].get("category"),
                       "accountant_id": j["case"].get("accountant_id"), "repeat": j["repeat"],
                       "expected_behaviour": j["case"].get("expected_behaviour") or [],
                       "final_answer": "", "tool_calls": [], "steps": 0, "latency_s": 0.0,
                       "error": f"{type(e).__name__}: {e}", "code_checks": {"passed": False, "checks": []},
                       "judge": None, "passed": False, "confident_wrong": False, "over_asked": False}
            with lock:
                fh.write(json.dumps(res, default=str) + "\n")
                fh.flush()
                results.append(res)
                done += 1
                status = "PASS" if res["passed"] else ("ERR " if res["error"] else "FAIL")
                print(f"[{done}/{total}] {status} {res['model']}/{res['prompt']} {res['case_id']}"
                      f" ({res['latency_s']}s)", flush=True)

    _print_summary(results)
    try:
        from .report import build_report
        md, html = build_report(out_dir)
        print(f"Report: {md}\n        {html}")
    except Exception as e:  # noqa: BLE001
        print(f"[warn] report generation failed ({type(e).__name__}: {e}); "
              f"results are saved in {results_path}", file=sys.stderr)
    try:
        from .analyze import analyze
        print(f"Findings: {analyze(out_dir)}")
    except Exception as e:  # noqa: BLE001
        print(f"[warn] findings generation failed ({type(e).__name__}: {e})", file=sys.stderr)
    return 0


def _print_summary(results: list) -> None:
    groups: dict = {}
    for r in results:
        groups.setdefault((r["model"], r["prompt"]), []).append(r)
    hdr = f"{'model':<16}{'prompt':<12}{'n':>5}{'pass%':>8}{'conf-wrong%':>13}{'over-ask%':>11}{'avg s':>8}{'err':>5}"
    print("\n" + hdr)
    print("-" * len(hdr))
    for (m, p), rs in sorted(groups.items()):
        k = len(rs)
        pct = lambda f: 100.0 * sum(1 for r in rs if r.get(f)) / k  # noqa: E731
        lat = sum(r.get("latency_s") or 0 for r in rs) / k
        errs = sum(1 for r in rs if r.get("error"))
        print(f"{m:<16}{p:<12}{k:>5}{pct('passed'):>8.1f}{pct('confident_wrong'):>13.1f}"
              f"{pct('over_asked'):>11.1f}{lat:>8.2f}{errs:>5}")


if __name__ == "__main__":
    sys.exit(main())

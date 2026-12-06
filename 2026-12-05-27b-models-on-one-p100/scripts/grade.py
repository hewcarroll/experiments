#!/usr/bin/env python3
"""Grade saved replies: BFCL with Berkeley's unmodified AST checker, GSM8K by final number.

Usage:
  grade.py bfcl TASKS.jsonl ANSWERS_DIR RUN.jsonl [RUN.jsonl ...] --out SUMMARY.json
  grade.py gsm8k TASKS.jsonl RUN.jsonl [RUN.jsonl ...] --out SUMMARY.json
Each run file's label is its file name without .jsonl. Writes per-item verdicts next to
each run (RUN.graded.jsonl) and a summary with Wilson 95% intervals and exact McNemar
p-values for every pair of runs on the same items.
"""
import argparse
import itertools
import json
import math
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE / "bfcl_shim"))
from bfcl_eval.constants.enums import Language  # noqa: E402
from bfcl_eval.eval_checker.ast_eval.ast_checker import ast_checker  # noqa: E402


def wilson(k, n, z=1.96):
    if n == 0:
        return (0.0, 0.0)
    p = k / n
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return (round(100 * (c - h), 1), round(100 * (c + h), 1))


def mcnemar_exact(b, c):
    """Two-sided exact binomial test on the discordant pairs."""
    n = b + c
    if n == 0:
        return 1.0
    k = min(b, c)
    p = sum(math.comb(n, i) for i in range(k + 1)) / 2 ** n
    return min(1.0, 2 * p)


def load(path):
    return {r["id"]: r for r in map(json.loads, open(path))}


def tool_calls(rec):
    """Return (calls, problem). calls = [{name: args}] like BFCL's FC decode_ast."""
    if rec.get("error") or not rec.get("response"):
        return None, f"request failed: {rec.get('error')}"
    msg = rec["response"]["choices"][0]["message"]
    out = []
    for tc in msg.get("tool_calls") or []:
        fn = tc.get("function", {})
        try:
            args = json.loads(fn.get("arguments") or "{}")
        except json.JSONDecodeError as e:
            return None, f"arguments not JSON: {e}"
        out.append({fn.get("name"): args})
    return out, None


def grade_bfcl(task, rec, answers):
    calls, problem = tool_calls(rec)
    cat = task["category"]
    if cat == "irrelevance":
        ok = problem is None and len(calls) == 0
        return ok, None if ok else (problem or "called a function when none fit")
    if problem:
        return False, problem
    if not calls:
        return False, "no function call"
    res = ast_checker(task["function"], calls, answers[task["id"]]["ground_truth"],
                      Language.PYTHON, cat, "local-model")
    return bool(res["valid"]), None if res["valid"] else res.get("error_type")


NUM = re.compile(r"-?\d[\d,]*(?:\.\d+)?")


def final_number(text):
    m = re.findall(r"####\s*\$?\s*(-?[\d,]*\.?\d+)", text)
    if m:
        return m[-1].replace(",", "")
    nums = NUM.findall(text)
    return nums[-1].replace(",", "") if nums else None


def grade_gsm8k(task, rec):
    if rec.get("error") or not rec.get("response"):
        return False, "request failed"
    ch = rec["response"]["choices"][0]
    text = ch["message"].get("content") or ""
    got = final_number(text)
    if got is None:
        return False, "no number" + (" (cut off)" if ch.get("finish_reason") == "length" else "")
    try:
        ok = abs(float(got) - float(task["gold"])) < 1e-6
    except ValueError:
        return False, "unparsable"
    return ok, None if ok else f"wrong ({got} vs {task['gold']})"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("kind", choices=["bfcl", "gsm8k"])
    ap.add_argument("tasks")
    ap.add_argument("rest", nargs="+")
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    tasks = [json.loads(l) for l in open(a.tasks)]
    if a.kind == "bfcl":
        adir = Path(a.rest[0])
        answers = {}
        for p in adir.glob("BFCL_v4_*.json"):
            answers.update({r["id"]: r for r in map(json.loads, open(p))})
        runs = a.rest[1:]
    else:
        runs = a.rest
    verdicts, summary = {}, {"kind": a.kind, "n_tasks": len(tasks), "runs": {}, "pairs": []}
    for run in runs:
        label = Path(run).name.removesuffix(".jsonl")
        recs = load(run)
        v = {}
        with open(Path(run).with_suffix(".graded.jsonl"), "w") as g:
            for t in tasks:
                rec = recs.get(t["id"])
                if rec is None:
                    continue
                ok, why = grade_bfcl(t, rec, answers) if a.kind == "bfcl" else grade_gsm8k(t, rec)
                v[t["id"]] = ok
                g.write(json.dumps({"id": t["id"], "ok": ok, "why": why}) + "\n")
        verdicts[label] = v
        s = {"n": len(v), "passed": sum(v.values())}
        s["pct"] = round(100 * s["passed"] / s["n"], 1) if s["n"] else 0
        s["ci95"] = wilson(s["passed"], s["n"])
        if a.kind == "bfcl":
            s["by_category"] = {}
            for cat in sorted({t["category"] for t in tasks}):
                ids = [t["id"] for t in tasks if t["category"] == cat and t["id"] in v]
                k = sum(v[i] for i in ids)
                s["by_category"][cat] = {"n": len(ids), "passed": k,
                                         "pct": round(100 * k / len(ids), 1) if ids else 0,
                                         "ci95": wilson(k, len(ids))}
        summary["runs"][label] = s
    for x, y in itertools.combinations(verdicts, 2):
        common = set(verdicts[x]) & set(verdicts[y])
        b = sum(verdicts[x][i] and not verdicts[y][i] for i in common)
        c = sum(verdicts[y][i] and not verdicts[x][i] for i in common)
        summary["pairs"].append({"a": x, "b": y, "n": len(common), "a_only": b, "b_only": c,
                                 "mcnemar_p": round(mcnemar_exact(b, c), 4)})
    json.dump(summary, open(a.out, "w"), indent=1)
    for label, s in summary["runs"].items():
        print(f"{label:45s} {s['passed']:4d}/{s['n']:<4d} {s['pct']:5.1f}%  CI {s['ci95']}")
        for cat, c in s.get("by_category", {}).items():
            print(f"    {cat:20s} {c['passed']:3d}/{c['n']:<3d} {c['pct']:5.1f}%")
    for p in summary["pairs"]:
        print(f"{p['a']} vs {p['b']}: {p['a_only']} vs {p['b_only']} discordant, McNemar p={p['mcnemar_p']}")


if __name__ == "__main__":
    main()

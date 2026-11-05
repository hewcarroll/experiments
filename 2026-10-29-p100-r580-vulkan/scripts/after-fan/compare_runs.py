#!/usr/bin/env python3
"""Put the same test's before and after results side by side: per config and workload, prompt and generation
tok/s on both dates, the change, and whether the reply is byte-identical across the two dates (sha of the reply).
Works for chatload.py results (engine-3b, engine-14b) and loadtest.py results (settings-3b), averaging repeats.
Usage: compare_runs.py BEFORE.jsonl AFTER.jsonl"""
import collections
import json
import sys


def load(path):
    rows = collections.defaultdict(list)
    for line in open(path):
        if not line.strip():
            continue
        r = json.loads(line)
        if r.get("aggregate"):
            rows[(r["label"], r.get("workload", "-"), "agg")].append(r)
        else:
            rows[(r["label"], r.get("workload", "-"), "req")].append(r)
    return rows


def mean(xs):
    xs = [x for x in xs if x is not None]
    return sum(xs) / len(xs) if xs else None


def pct(a, b):
    return f"{(b - a) / a * 100:+.1f}%" if a and b else ""


before, after = load(sys.argv[1]), load(sys.argv[2])
print(f"{'config':15} {'workload':16} {'pp before':>9} {'pp after':>9} {'chg':>7}  {'tg before':>9} {'tg after':>9} {'chg':>7}  same reply")
for key in sorted(set(before) | set(after), key=lambda k: (list(after).index(k) if k in after else 999)):
    label, wl, kind = key
    b, a = before.get(key, []), after.get(key, [])
    if kind == "agg":
        if a and a[0].get("conc", 1) > 1:
            bb, aa = mean([r["agg_tok_s"] for r in b]), mean([r["agg_tok_s"] for r in a])
            print(f"{label:15} {wl:16} {'':>9} {'':>9} {'':>7}  {bb or 0:9.2f} {aa or 0:9.2f} {pct(bb, aa):>7}  (combined, {a[0]['conc']} at once)")
        continue
    bp, ap = mean([r["pp_tok_s"] for r in b]), mean([r["pp_tok_s"] for r in a])
    bt, at = mean([r["tg_tok_s"] for r in b]), mean([r["tg_tok_s"] for r in a])
    bs, as_ = sorted(r["sha"] for r in b if r.get("sha")), sorted(r["sha"] for r in a if r.get("sha"))
    same = "" if not bs else ("yes" if bs == as_ else "NO")
    print(f"{label:15} {wl:16} {bp or 0:9.1f} {ap or 0:9.1f} {pct(bp, ap):>7}  {bt or 0:9.2f} {at or 0:9.2f} {pct(bt, at):>7}  {same}")

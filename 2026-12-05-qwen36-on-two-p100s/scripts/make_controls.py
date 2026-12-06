#!/usr/bin/env python3
"""Negative and positive controls for grade.py: replies built from BFCL's own answer key
must pass, replies with one argument corrupted must fail, and empty replies may pass only
the irrelevance tasks. Usage: make_controls.py TASKS.jsonl ANSWERS_DIR OUT_DIR"""
import glob, json, re, sys
tasks = [json.loads(l) for l in open(sys.argv[1])]
ans = {}
for p in glob.glob(f"{sys.argv[2]}/BFCL_v4_*.json"):
    for l in open(p):
        r = json.loads(l); ans[r["id"]] = r["ground_truth"]
OMIT = object()
def pick(options):
    if "" in options:
        return OMIT          # optional parameter: leaving it out is always accepted
    v = options[0]
    if isinstance(v, dict):  # nested dicts list options per inner key
        return {k: pick(o) for k, o in v.items() if pick(o) is not OMIT}
    if isinstance(v, list):
        return [({k: pick(o) for k, o in x.items() if pick(o) is not OMIT} if isinstance(x, dict) else x) for x in v]
    return v
def rec(i, calls):
    tc = [{"type": "function", "function": {"name": re.sub(r"\.", "_", n), "arguments": json.dumps(a)}}
          for c in calls for n, a in c.items()]
    return {"id": i, "error": None, "response": {"choices": [{"message": {"content": "", "tool_calls": tc}, "finish_reason": "stop"}]}}
out = {"ctrl_gold": [], "ctrl_wrong": [], "ctrl_nocall": []}
for t in tasks:
    i = t["id"]
    out["ctrl_nocall"].append(rec(i, []))
    if t["category"] == "irrelevance":
        f = t["function"][0]
        out["ctrl_gold"].append(rec(i, []))
        out["ctrl_wrong"].append(rec(i, [{f["name"]: {k: "x" for k in f["parameters"].get("required", [])}}]))
        continue
    req = {f["name"]: set(f["parameters"].get("required", [])) for f in t["function"]}
    def top(n, k, o):  # a required parameter is never omitted, even where the key also allows ""
        if k in req.get(n, ()) and "" in o:
            o = [x for x in o if x != ""]
        return pick(o)
    calls = [{n: {k: v for k, o in a.items() if (v := top(n, k, o)) is not OMIT} for n, a in c.items()} for c in ans[i]]
    out["ctrl_gold"].append(rec(i, calls))
    bad = json.loads(json.dumps(calls))
    for c in bad:
        for n, a in c.items():
            req = [k for k in a]
            if req: a[req[0]] = "__wrong__"
            else: a["__extra__"] = 1
    out["ctrl_wrong"].append(rec(i, bad))
for name, rows in out.items():
    with open(f"{sys.argv[3]}/{name}.jsonl", "w") as f:
        for r in rows: f.write(json.dumps(r) + "\n")
print("controls written")

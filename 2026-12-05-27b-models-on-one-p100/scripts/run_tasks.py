#!/usr/bin/env python3
"""Send a task file to an OpenAI-compatible llama-server and save every raw reply.

Standard library only, so it runs on the test box as-is. One request at a time.
Resumable: task ids already in OUT are skipped.

Task file lines carry: id, messages, and optionally tools.
Usage: run_tasks.py URL TASKS.jsonl OUT.jsonl [--max-tokens N] [--temperature T]
       [--thinking on|off] [--extra JSON]
"""
import argparse
import json
import time
import urllib.request


def post(url, body, timeout):
    req = urllib.request.Request(url, data=json.dumps(body).encode(),
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read())


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("url")
    ap.add_argument("tasks")
    ap.add_argument("out")
    ap.add_argument("--max-tokens", type=int, default=1024)
    ap.add_argument("--temperature", type=float, default=0.0)
    ap.add_argument("--thinking", choices=["on", "off", "default"], default="off")
    ap.add_argument("--extra", default="{}", help="JSON merged into every request body")
    ap.add_argument("--timeout", type=int, default=900)
    a = ap.parse_args()

    done = set()
    try:
        for line in open(a.out):
            done.add(json.loads(line)["id"])
    except FileNotFoundError:
        pass
    tasks = [json.loads(l) for l in open(a.tasks)]
    todo = [t for t in tasks if t["id"] not in done]
    print(f"{len(tasks)} tasks, {len(done)} done, {len(todo)} to run", flush=True)
    url = a.url.rstrip("/") + "/v1/chat/completions"
    extra = json.loads(a.extra)
    with open(a.out, "a") as out:
        for k, t in enumerate(todo, 1):
            body = {"messages": t["messages"], "max_tokens": a.max_tokens,
                    "temperature": a.temperature, "seed": 1}
            if t.get("tools"):
                body["tools"] = t["tools"]
            if a.thinking != "default":
                body["chat_template_kwargs"] = {"enable_thinking": a.thinking == "on"}
            body.update(extra)
            t0 = time.time()
            try:
                resp = post(url, body, a.timeout)
                err = None
            except Exception as e:  # keep going; record the failure
                resp, err = None, f"{type(e).__name__}: {e}"
            rec = {"id": t["id"], "wall_s": round(time.time() - t0, 3), "error": err, "response": resp}
            out.write(json.dumps(rec) + "\n")
            out.flush()
            if k % 10 == 0 or k == len(todo):
                tm = (resp or {}).get("timings", {})
                print(f"{k}/{len(todo)} last {rec['wall_s']}s gen {tm.get('predicted_per_second', 0):.1f} tok/s", flush=True)


if __name__ == "__main__":
    main()

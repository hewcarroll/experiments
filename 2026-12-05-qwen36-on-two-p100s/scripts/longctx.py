#!/usr/bin/env python3
"""Long-context retrieval test: plant short facts in a long real document (WikiText-2 train), ask about them after
the document, and score every answer by exact match. Standard library only.

One request per context length carries all eleven questions, so each long prompt is read once.
Per length (values re-drawn for every length from the seed, so nothing carries over between lengths):
  single  5 passphrases, one per differently named lift station, at depths 5/25/50/75/95 %; all 5 asked
          (the other four stations are look-alike distractors for each question)
  valve   12 "the <colour> valve in sector <n> is set to <k> turns" facts spread through the document; 3 asked
  twohop  3 pairs "crew X is assigned to reservoir Y" and "reservoir Y's gate log number is Z", the two halves far
          apart; asked "gate log number of the reservoir crew X is assigned to" (needs both facts)
The prompt is sized with the server's own /tokenize, so each model gets the length in its own tokens.

Usage: longctx.py URL HAYSTACK.txt OUT.jsonl --targets 8000,31000,... [--seed N] [--max-minutes M]
       [--thinking on|off] [--max-tokens N]
       longctx.py --self-test        (no server: builds prompts with a rough tokenizer and checks the scorer)
"""
import argparse
import json
import random
import re
import sys
import time
import urllib.request

STATIONS = ["Marrowfield", "Quillhaven", "Brackenridge", "Lowenmoor", "Tarrowgate", "Ashcombe", "Kelderby",
            "Pellingford"]
WORDS = ["KESTREL", "LANTERN", "OSPREY", "CINDER", "HARBOR", "JUNIPER", "MERIDIAN", "TALON", "VESPER", "QUARRY",
         "BRAMBLE", "COPPER"]
COLOURS = ["amber", "cobalt", "crimson", "ivory", "jade", "slate"]
CREWS = ["Basalt", "Sorrel", "Wexley", "Cairn", "Thistle", "Larkspur"]
RESERVOIRS = ["Holloway", "Pennick", "Draymoor", "Silverbeck", "Otterburn", "Galloway"]
SINGLE_DEPTHS = [0.05, 0.25, 0.50, 0.75, 0.95]
TWOHOP_DEPTHS = [(0.10, 0.62), (0.88, 0.35), (0.45, 0.97)]   # (crew fact, reservoir fact)


def clean_paragraphs(text):
    text = text.replace(" @-@ ", "-").replace(" @,@ ", ",").replace(" @.@ ", ".")
    return [p.strip() for p in text.split("\n") if p.strip()]


def make_facts(rng):
    """The planted facts: [(depth, sentence)], and the questions: [{kind, question, expected, depths}]."""
    facts, qs = [], []
    for st, d in zip(rng.sample(STATIONS, 5), SINGLE_DEPTHS):
        code = f"{rng.choice(WORDS)}-{rng.randint(1000, 9999)}"
        facts.append((d, f"Maintenance record: the passphrase for the {st} lift station is {code}."))
        qs.append({"kind": "single", "question": f"What is the passphrase for the {st} lift station?",
                   "expected": code, "depths": [d]})
    combos = rng.sample([(c, s) for c in COLOURS for s in range(1, 10)], 12)
    valves = []
    for c, s in combos:
        d = round(rng.uniform(0.02, 0.98), 3)
        k = rng.randint(100, 999)
        facts.append((d, f"Valve log: the {c} valve in sector {s} is set to {k} turns."))
        valves.append((c, s, k, d))
    for c, s, k, d in rng.sample(valves, 3):
        qs.append({"kind": "valve", "question": f"How many turns is the {c} valve in sector {s} set to?",
                   "expected": str(k), "depths": [d]})
    for crew, res, (d1, d2) in zip(rng.sample(CREWS, 3), rng.sample(RESERVOIRS, 3), TWOHOP_DEPTHS):
        gl = f"GL-{rng.randint(10000, 99999)}"
        facts.append((d1, f"Roster note: crew {crew} is assigned to the {res} reservoir."))
        facts.append((d2, f"Gate record: the {res} reservoir's gate log number is {gl}."))
        qs.append({"kind": "twohop",
                   "question": f"What is the gate log number of the reservoir that crew {crew} is assigned to?",
                   "expected": gl, "depths": [d1, d2]})
    rng.shuffle(qs)
    return facts, qs


def build_prompt(paras, n, facts, qs):
    body = list(paras[:n])
    for d, sentence in sorted(facts, key=lambda f: -f[0]):        # insert from the back so indices stay valid
        body.insert(round(d * len(body)), sentence)
    questions = "\n".join(f"Q{i}: {q['question']}" for i, q in enumerate(qs, 1))
    return ("Below is a long document. A few short records have been added to it. Questions follow the document.\n\n"
            "<document>\n" + "\n".join(body) + "\n</document>\n\n" + questions + "\n\n"
            "Answer every question using only the document. Reply with exactly one line per question, in the form "
            "Q1: <answer>, and nothing else. Each answer is a short code or a number, copied exactly from the "
            "document.")


def norm(s):
    return re.sub(r"[^A-Z0-9-]", "", s.upper())


def score(content, qs):
    got = {}
    for line in (content or "").splitlines():
        m = re.match(r"^\s*[*_`]*Q(\d+)[*_`]*\s*[:.)\-]\s*(.+?)\s*$", line)
        if m:
            got.setdefault(int(m.group(1)), m.group(2))
    out = []
    for i, q in enumerate(qs, 1):
        g = got.get(i)
        if g is None:
            ok = False
        elif q["kind"] == "valve":
            nums = re.findall(r"\d+", g)
            ok = bool(nums) and nums[0] == q["expected"]
        else:
            ok = norm(q["expected"]) in norm(g)
        out.append({**q, "n": i, "got": g, "ok": ok})
    return out


def post(url, body, timeout):
    req = urllib.request.Request(url, data=json.dumps(body).encode(), headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read())


def size_prompt(count, paras, target, facts, qs):
    """Largest paragraph count whose prompt stays at or under target tokens (binary search on the real tokenizer)."""
    lo, hi = 1, len(paras)
    if count(build_prompt(paras, hi, facts, qs)) <= target:
        raise SystemExit(f"haystack too short for {target} tokens")
    while lo < hi:
        mid = (lo + hi + 1) // 2
        if count(build_prompt(paras, mid, facts, qs)) <= target:
            lo = mid
        else:
            hi = mid - 1
    return lo


def self_test():
    paras = clean_paragraphs(" = Heading = \nSome text @-@ here.\n" + "\n".join(f"Para {i} " + "word " * 60
                                                                            for i in range(3000)))
    rng = random.Random(1)
    facts, qs = make_facts(rng)
    count = lambda s: len(s) // 4
    n = size_prompt(count, paras, 20000, facts, qs)
    p = build_prompt(paras, n, facts, qs)
    assert count(p) <= 20000 < count(build_prompt(paras, n + 1, facts, qs))
    assert all(sentence in p for _, sentence in facts), "every fact planted"
    assert "@-@" not in p
    perfect = "\n".join(f"Q{i}: {q['expected']}" for i, q in enumerate(qs, 1))
    assert all(r["ok"] for r in score(perfect, qs)), "perfect answers all pass"
    fancy = "\n".join(f"**Q{i}:** {q['expected']}." for i, q in enumerate(qs, 1))
    assert all(r["ok"] for r in score(fancy, qs)), "markdown-wrapped answers pass"
    wrong = "\n".join(f"Q{i}: {'GL-00000' if q['kind'] == 'twohop' else '0' if q['kind'] == 'valve' else 'KESTREL-0000'}"
                      for i, q in enumerate(qs, 1))
    assert not any(r["ok"] for r in score(wrong, qs)), "wrong answers all fail"
    assert not any(r["ok"] for r in score("", qs)), "empty reply fails"
    shifted = "\n".join(f"Q{i + 1}: {q['expected']}" for i, q in enumerate(qs, 1))
    assert sum(r["ok"] for r in score(shifted, qs)) <= 1, "answers under the wrong numbers fail"
    kinds = sorted(q["kind"] for q in qs)
    assert kinds == ["single"] * 5 + ["twohop"] * 3 + ["valve"] * 3, kinds
    print(f"self-test OK: {len(qs)} questions, {len(facts)} facts, {n} paragraphs, ~{count(p)} tokens")


def main():
    if sys.argv[1:] == ["--self-test"]:
        return self_test()
    ap = argparse.ArgumentParser()
    ap.add_argument("url")
    ap.add_argument("haystack")
    ap.add_argument("out")
    ap.add_argument("--targets", required=True, help="comma list of total prompt sizes in tokens")
    ap.add_argument("--seed", type=int, default=20261205)
    ap.add_argument("--max-minutes", type=float, default=45.0, help="skip a length predicted to take longer")
    ap.add_argument("--thinking", choices=["on", "off"], default="off")
    ap.add_argument("--max-tokens", type=int, default=400)
    a = ap.parse_args()
    base = a.url.rstrip("/")
    paras = clean_paragraphs(open(a.haystack, encoding="utf-8").read())
    count = lambda s: len(post(base + "/tokenize", {"content": s}, 600)["tokens"])
    last_tps = None
    with open(a.out, "a") as out:
        for target in [int(x) for x in a.targets.split(",")]:
            rng = random.Random(a.seed * 1000003 + target)
            facts, qs = make_facts(rng)
            if last_tps:
                est = target / last_tps * 1.3
                if est > a.max_minutes * 60:
                    rec = {"target": target, "skipped": True, "estimate_s": round(est)}
                    out.write(json.dumps(rec) + "\n"); out.flush()
                    print(f"{target}: SKIPPED (estimated {est / 60:.0f} min)", flush=True)
                    continue
            budget = target - 120                                   # room for the chat template's own tokens
            n = size_prompt(count, paras, budget, facts, qs)
            prompt = build_prompt(paras, n, facts, qs)
            body = {"messages": [{"role": "user", "content": prompt}], "max_tokens": a.max_tokens,
                    "temperature": 0.0, "seed": 1, "cache_prompt": False,
                    "chat_template_kwargs": {"enable_thinking": a.thinking == "on"}}
            t0 = time.time()
            rec = {"target": target, "paragraphs": n, "content_tokens": count(prompt)}
            try:
                r = post(base + "/v1/chat/completions", body, 4 * 3600)
                ch = r["choices"][0]
                tm = r.get("timings", {})
                rec.update(wall_s=round(time.time() - t0, 1), finish=ch.get("finish_reason"),
                           content=ch["message"].get("content"), prompt_n=tm.get("prompt_n"),
                           prompt_ms=tm.get("prompt_ms"), prompt_tps=tm.get("prompt_per_second"),
                           gen_n=tm.get("predicted_n"), gen_tps=tm.get("predicted_per_second"))
                rec["items"] = score(rec["content"], qs)
                last_tps = rec["prompt_tps"] or last_tps
            except Exception as e:
                rec.update(wall_s=round(time.time() - t0, 1), error=repr(e), items=score("", qs))
            out.write(json.dumps(rec) + "\n"); out.flush()
            k = sum(i["ok"] for i in rec["items"])
            by = {kind: f"{sum(i['ok'] for i in rec['items'] if i['kind'] == kind)}/"
                        f"{sum(1 for i in rec['items'] if i['kind'] == kind)}" for kind in ("single", "valve", "twohop")}
            print(f"{target}: {k}/{len(rec['items'])} {by} prompt {rec.get('prompt_n')} tok at "
                  f"{(rec.get('prompt_tps') or 0):.1f} tok/s, gen {(rec.get('gen_tps') or 0):.1f} tok/s, "
                  f"wall {rec['wall_s']} s{' ERROR ' + rec['error'] if rec.get('error') else ''}", flush=True)


if __name__ == "__main__":
    main()

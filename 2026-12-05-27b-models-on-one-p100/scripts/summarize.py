#!/usr/bin/env python3
"""Turn runs/<tag>/ folders into one summary: speed, perplexity, telemetry, MTP drafting and
whether drafting changed any text. Scores come from grade.py's summaries.

Usage: summarize.py RUNS_DIR OUT.json
"""
import json
import re
import statistics as st
import sys
from pathlib import Path


def bench(path):
    if not path.exists() or path.stat().st_size == 0:
        return None
    out = {}
    for r in json.load(open(path)):
        key = f'pp{r["n_prompt"]}' if r["n_prompt"] else f'tg{r["n_gen"]}'
        out[key] = {"mean": round(r["avg_ts"], 2), "sd": round(r["stddev_ts"], 2),
                    "samples": [round(x, 2) for x in r.get("samples_ts", [])]}
        out["model_size_gib"] = round(r["model_size"] / 2**30, 2)
        out["n_params"] = r.get("model_n_params")
        out["build"] = f'{r.get("build_number")} {r.get("build_commit")}'
    return out


def ppl(d):
    for f in ("ppl.stderr", "ppl.stdout"):
        p = d / f
        if p.exists():
            m = re.findall(r"Final estimate: PPL = ([0-9.]+) \+/- ([0-9.]+)", p.read_text(errors="replace"))
            if m:
                return {"ppl": float(m[-1][0]), "pm": float(m[-1][1])}
    return None


def replies(path):
    if not path.exists():
        return []
    return [json.loads(l) for l in open(path)]


def timing_stats(rows):
    t = [r["response"]["timings"] for r in rows if r.get("response") and r["response"].get("timings")]
    if not t:
        return None
    out = {
        "n": len(t),
        "prompt_tok_s_median": round(st.median(x["prompt_per_second"] for x in t if x.get("prompt_n", 0) > 0), 1),
        "gen_tok_s_median": round(st.median(x["predicted_per_second"] for x in t if x.get("predicted_n", 0) > 0), 2),
        "prompt_tokens_mean": round(st.mean(x["prompt_n"] for x in t), 1),
        "gen_tokens_mean": round(st.mean(x["predicted_n"] for x in t), 1),
        "wall_s_total": round(sum(r["wall_s"] for r in rows), 1),
        "wall_s_mean": round(st.mean(r["wall_s"] for r in rows), 2),
        "errors": sum(1 for r in rows if r.get("error")),
        "cut_off": sum(1 for r in rows if r.get("response") and r["response"]["choices"][0].get("finish_reason") == "length"),
    }
    dn = sum(x.get("draft_n", 0) or 0 for x in t)
    if dn:
        acc = sum(x.get("draft_n_accepted", 0) or 0 for x in t)
        out["draft_n"], out["draft_accepted"], out["draft_accept_rate"] = dn, acc, round(acc / dn, 3)
    return out


def telemetry(path):
    if not path.exists():
        return None
    rows = []
    for line in path.read_text().splitlines():
        p = [s.strip() for s in line.split(",")]
        if len(p) < 7:
            continue
        try:
            rows.append({"temp": int(p[1]), "clock": int(p[2]), "power": float(p[3]), "util": int(p[4]),
                         "mem": int(p[5]), "reasons": int(p[6], 16)})
        except ValueError:
            continue
    busy = [r for r in rows if r["util"] >= 50]
    # 0x20 = SW thermal slowdown, 0x40 = HW slowdown, 0x4 = SW power cap (NVML clock event reasons)
    therm = sum(1 for r in busy if r["reasons"] & 0x60)
    return {"samples": len(rows), "busy_samples": len(busy),
            "temp_max": max((r["temp"] for r in rows), default=None),
            "clock_median_busy": st.median(r["clock"] for r in busy) if busy else None,
            "power_mean_busy": round(st.mean(r["power"] for r in busy), 1) if busy else None,
            "vram_max_mib": max((r["mem"] for r in rows), default=None),
            "thermal_slowdown_busy_samples": therm}


def text_of(r):
    m = r["response"]["choices"][0]["message"] if r.get("response") else {}
    return (m.get("content") or "") + json.dumps(m.get("tool_calls") or [], sort_keys=True)


def main():
    runs, out = Path(sys.argv[1]), {}
    for d in sorted(p for p in runs.iterdir() if p.is_dir()):
        s = {"config": (d / "config.txt").read_text() if (d / "config.txt").exists() else None,
             "bench": bench(d / "bench.json"), "bench_intdot_on": bench(d / "bench-intdot-on.json"),
             "ppl": ppl(d), "telemetry": telemetry(d / "gpu.csv")}
        for k in ("speed", "bfcl", "gsm8k"):
            s[k] = timing_stats(replies(d / f"{k}.jsonl"))
        out[d.name] = s
    # Does MTP drafting change the words? Compare each drafted run's speed answers with the plain run of the same file.
    pairs = []
    for tag in out:
        m = re.match(r"(.*)-mtp\d$", tag)
        if m and m.group(1) in out:
            a = {r["id"]: text_of(r) for r in replies(runs / m.group(1) / "speed.jsonl")}
            b = {r["id"]: text_of(r) for r in replies(runs / tag / "speed.jsonl")}
            same = sum(1 for i in a if i in b and a[i] == b[i])
            pairs.append({"plain": m.group(1), "drafted": tag, "identical": same, "of": len(set(a) & set(b))})
    out["_mtp_identity"] = pairs
    json.dump(out, open(sys.argv[2], "w"), indent=1)
    for tag, s in out.items():
        if tag.startswith("_"):
            continue
        b, sp = s["bench"] or {}, s["speed"] or {}
        print(f'{tag:30s} pp512 {b.get("pp512", {}).get("mean", "-")} tg128 {b.get("tg128", {}).get("mean", "-")} '
              f'| server gen {sp.get("gen_tok_s_median", "-")} prompt {sp.get("prompt_tok_s_median", "-")} '
              f'draft {sp.get("draft_accept_rate", "-")} | ppl {(s["ppl"] or {}).get("ppl", "-")} '
              f'| vram {(s["telemetry"] or {}).get("vram_max_mib", "-")} temp {(s["telemetry"] or {}).get("temp_max", "-")}')
    for p in pairs:
        print(f'MTP identity {p["drafted"]}: {p["identical"]}/{p["of"]} answers identical to {p["plain"]}')


if __name__ == "__main__":
    main()

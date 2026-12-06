#!/usr/bin/env python3
"""Summarize the two-card window from its raw files: the long-context test, llama-bench (layer and tensor split),
the server timings and both GPUs' telemetry. Standard library only.

Usage: summarize_two_cards.py RUNS_DIR BASELINE_DIR OUT.json      (prints the same tables it saves)
RUNS_DIR is data/runs-2026-12-05b; BASELINE_DIR holds the production 14B's speed/bfcl/gsm8k replies from the
one-card window (data/baseline-14b).
"""
import json
import statistics as st
import sys
from pathlib import Path


def longctx(path):
    out = []
    for line in open(path):
        r = json.loads(line)
        if r.get("skipped"):
            out.append({"target": r["target"], "skipped": True, "estimate_s": r["estimate_s"]})
            continue
        items = r["items"]
        kinds = {}
        for k in ("single", "valve", "twohop"):
            sel = [i for i in items if i["kind"] == k]
            kinds[k] = [sum(i["ok"] for i in sel), len(sel)]
        out.append({"target": r["target"], "prompt_tokens": r.get("prompt_n"), "correct": sum(i["ok"] for i in items),
                    "of": len(items), "by_kind": kinds, "prompt_tok_s": round(r.get("prompt_tps") or 0, 1),
                    "gen_tok_s": round(r.get("gen_tps") or 0, 1), "wall_s": r.get("wall_s"), "finish": r.get("finish"),
                    "error": r.get("error"),
                    "missed": [{"kind": i["kind"], "expected": i["expected"], "got": i["got"], "depths": i["depths"]}
                               for i in items if not i["ok"]]})
    return out


def bench(path):
    try:
        rows = json.load(open(path))
    except (OSError, ValueError):
        return None
    return {(f'pp{r["n_prompt"]}' if r["n_prompt"] else f'tg{r["n_gen"]}'): {
        "mean": round(r["avg_ts"], 2), "sd": round(r["stddev_ts"], 2),
        "samples": [round(x, 2) for x in r.get("samples_ts", [])]} for r in rows}


def timings(path):
    rows = [json.loads(l) for l in open(path)]
    t = [r["response"]["timings"] for r in rows if r.get("response") and r["response"].get("timings")]
    return {"n": len(rows),
            "gen_tok_s_median": round(st.median(x["predicted_per_second"] for x in t if x.get("predicted_n")), 1),
            "prompt_tok_s_median": round(st.median(x["prompt_per_second"] for x in t if x.get("prompt_n")), 1),
            "wall_min_total": round(sum(r["wall_s"] for r in rows) / 60, 1),
            "cut_off": sum(1 for r in rows if r.get("response") and r["response"]["choices"][0].get("finish_reason") == "length"),
            "errors": sum(1 for r in rows if r.get("error"))}


def telemetry(path):
    g = {}
    for line in open(path):
        p = [x.strip() for x in line.split(",")]
        try:
            g.setdefault(int(p[1]), []).append((int(p[2]), int(p[3]), float(p[4]), int(p[5]), int(p[6]), int(p[7], 16)))
        except (ValueError, IndexError):
            continue
    out = {}
    for i, rows in sorted(g.items()):
        busy = [r for r in rows if r[3] >= 50]
        out[f"gpu{i}"] = {"seconds": len(rows), "busy_seconds": len(busy), "temp_max": max(r[0] for r in rows),
                          "temp_busy_median": st.median(r[0] for r in busy) if busy else None,
                          "clock_busy_median": st.median(r[1] for r in busy) if busy else None,
                          "power_busy_mean": round(st.mean(r[2] for r in busy), 1) if busy else None,
                          "power_max": max(r[2] for r in rows), "vram_max_mib": max(r[4] for r in rows),
                          # 0x20 SW thermal slowdown, 0x40 HW slowdown (NVML clock event reasons)
                          "thermal_slowdown_busy_seconds": sum(1 for r in busy if r[5] & 0x60)}
    return out


def main():
    runs, base, out_path = Path(sys.argv[1]), Path(sys.argv[2]), sys.argv[3]
    s = {"longctx": {"14B, 1 card": longctx(runs / "q14.longctx.jsonl"),
                     "Qwen3.6, 2 cards": longctx(runs / "q36.longctx.jsonl")},
         "bench": {"layer split": bench(runs / "q36.bench.json"), "tensor split": bench(runs / "q36.bench-tensor.json")},
         "timings": {"qwen3.6 " + k: timings(runs / f"q36.{k}.jsonl") for k in ("speed", "bfcl", "gsm8k")},
         "telemetry": {"window": telemetry(runs / "gpu.csv"), "256k follow-up": telemetry(runs / "gpu-256k.csv")},
         "loaded_config": (runs / "q36.config").read_text().strip()}
    s["timings"].update({"qwen2.5-14b " + k: timings(base / f"{k}.jsonl") for k in ("speed", "bfcl", "gsm8k")})
    json.dump(s, open(out_path, "w"), indent=1)
    print(f"Qwen3.6 loaded with KV/context: {s['loaded_config']}")
    print("\nLong-context test: 11 questions per length (5 single, 3 valve, 3 two-hop); prompt and gen in tok/s")
    for model, rows in s["longctx"].items():
        for r in rows:
            if r.get("skipped"):
                print(f"  {model:16s} {r['target']:>6}  skipped by the time guard (estimated {r['estimate_s'] / 60:.0f} min)")
                continue
            k = r["by_kind"]
            print(f"  {model:16s} {r['target']:>6}  {r['correct']:>2}/{r['of']}  single {k['single'][0]}/{k['single'][1]} "
                  f"valve {k['valve'][0]}/{k['valve'][1]} two-hop {k['twohop'][0]}/{k['twohop'][1]}  "
                  f"{r['prompt_tokens']:>6} tok  prompt {r['prompt_tok_s']:>5}  gen {r['gen_tok_s']:>4}  {r['wall_s'] / 60:>4.1f} min")
    print("\nllama-bench, Qwen3.6 on both cards (3 repetitions)")
    for mode, b in s["bench"].items():
        if b:
            print(f"  {mode:13s} " + "  ".join(f"{k} {v['mean']} +/- {v['sd']} tok/s" for k, v in b.items()))
    print("\nServer timings (medians per request, tok/s)")
    for name, t in s["timings"].items():
        print(f"  {name:20s} n {t['n']:>3}  gen {t['gen_tok_s_median']:>5}  prompt {t['prompt_tok_s_median']:>6} tok/s  "
              f"total {t['wall_min_total']:>5} min  cut off {t['cut_off']}  errors {t['errors']}")
    print("\nTelemetry (busy = utilization >= 50 %)")
    for part, gpus in s["telemetry"].items():
        for gpu, t in gpus.items():
            print(f"  {part:15s} {gpu}  max {t['temp_max']} C  busy median {t['temp_busy_median']:g} C  {t['clock_busy_median']:g} MHz  "
                  f"{t['power_busy_mean']:.0f} W mean, {t['power_max']:.0f} max  {t['vram_max_mib']} MiB  "
                  f"slowdown {t['thermal_slowdown_busy_seconds']} s")


if __name__ == "__main__":
    main()

#!/usr/bin/env python3
"""One line per power limit from the power-cap test: speed, power, temperature, clock, energy and time for the same
ten answers, plus how often the power cap (0x4) or the thermal slowdown (0x20) was the reason for the clock.
Usage: summarize_powercap.py DIR   (DIR holds tele-plNNN.csv and load-plNNN.jsonl from run_live14b.sh)"""
import datetime as dt
import json
import sys
from pathlib import Path

d = Path(sys.argv[1])
print(f"{'limit':>6} {'tg 1st':>7} {'tg 10th':>8} {'pp 10th':>8} {'W gen':>6} {'J/tok':>6} {'kJ x10':>7} {'min x10':>8} "
      f"{'max C':>6} {'MHz med':>8} {'cap %':>6} {'therm %':>8} {'energy':>7} {'time':>6}")
base = None
for pl in (250, 200, 175, 150, 125):
    tele, load = d / f"tele-pl{pl}.csv", d / f"load-pl{pl}.jsonl"
    if not tele.exists() or not load.exists():
        continue
    rows = []
    for line in tele.read_text().splitlines():
        p = [x.strip() for x in line.split(",")]
        if len(p) >= 9:
            rows.append((dt.datetime.strptime(p[0], "%Y/%m/%d %H:%M:%S.%f").timestamp(), int(p[1]), int(p[2]),
                         float(p[4]), int(p[5], 16)))
    reqs = [json.loads(l) for l in load.read_text().splitlines() if l.strip()]
    if not reqs:
        continue
    t0, t1 = reqs[0]["start"], reqs[-1]["start"] + reqs[-1]["wall_s"]
    w = [r for r in rows if t0 <= r[0] <= t1]
    energy = sum((w[i + 1][0] - w[i][0]) * w[i][3] for i in range(len(w) - 1))
    gen = sum(r["gen_n"] for r in reqs)
    # power during generation only, from each request's server timings
    gen_j, gen_t = 0.0, 0.0
    for r in reqs:
        pp_s = r["prompt_n"] / r["pp_tok_s"] if r["pp_tok_s"] else 0
        g0, g1 = r["start"] + pp_s, r["start"] + r["wall_s"]
        gw = [x for x in w if g0 <= x[0] <= g1]
        gen_j += sum((gw[i + 1][0] - gw[i][0]) * gw[i][3] for i in range(len(gw) - 1))
        gen_t += sum(gw[i + 1][0] - gw[i][0] for i in range(len(gw) - 1))
    clocks = sorted(x[2] for x in w)
    cap = sum(1 for x in w if x[4] & 0x4) / len(w) * 100
    therm = sum(1 for x in w if x[4] & 0x20) / len(w) * 100
    line = (f"{pl:>5}W {reqs[0]['tg_tok_s']:>7.2f} {reqs[-1]['tg_tok_s']:>8.2f} {reqs[-1]['pp_tok_s']:>8.1f} "
            f"{gen_j / gen_t:>6.0f} {gen_j / gen:>6.2f} {energy / 1000:>7.1f} {(t1 - t0) / 60:>8.2f} "
            f"{max(x[1] for x in w):>6} {clocks[len(clocks) // 2]:>8} {cap:>6.0f} {therm:>8.0f}")
    if base is None:
        base = (energy, t1 - t0)   # the first limit (250 W, the default) is the reference
    line += f" {(energy / base[0] - 1) * 100:>+6.1f}% {((t1 - t0) / base[1] - 1) * 100:>+5.1f}%"
    print(line)

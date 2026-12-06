#!/usr/bin/env python3
"""Simulate gpu-fan v2 (and v1, for comparison) against the thermal model fitted by fit_thermal.py.

Plant (fit to the 11-04 traces, rms 0.6 °C): T_gpu = T_sink + R_JS * P_f (P_f lags power by TAU_J);
C * dT_sink/dt = P - (T_sink - Ta) / R_sa, with R_sa = R_FULL * d^-N, where d is the headers' duties weighted by how
much each one cools the GPU (W, unknown; three cases are run). N comes from the two fitted points (all headers ~32 %:
0.385 °C/W; all 100 %: 0.156). The sensor reads whole degrees, every POLL seconds.

  python3 -I sim_gpu_fan.py          prints one line per scenario; exits 1 if any v2 run breaks a limit below
Limits: never at or above 78 °C (v2's override; the driver slows the card near 79); at most 30 s at or above 76 °C
after the first 10 min; no override; under a steady load, the Noctua's duty still in the last 10 min (range < 4);
under chores, its standard deviation over the last 20 min under 30 units.
"""
import math
import os
import random
import statistics
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import gpu_fan  # noqa: E402

TA, R_JS, C, TAU_J, R_FULL = 28.0, 0.053, 380.6, 2.67, 0.156
N = math.log(0.385 / R_FULL) / math.log(1 / (80 / 255))      # ~0.79
POLL = 2.0
WEIGHTS = {"noctua-led": {4: 0.6, 1: 0.25, 2: 0.15}, "noctua-weak": {4: 0.4, 1: 0.35, 2: 0.25},
           "noctua-strong": {4: 0.8, 1: 0.15, 2: 0.05}}


def load_profile(kind, seconds, rng):
    """Power in W for each POLL step."""
    steps = int(seconds / POLL)
    if kind == "step185":                       # idle 5 min, then 185 W for the rest
        return [28.0 if k * POLL < 300 else 185.0 for k in range(steps)]
    if kind == "step185-stop":                  # idle 5 min, 185 W for 30 min, idle again
        return [185.0 if 300 <= k * POLL < 2100 else 28.0 for k in range(steps)]
    if kind.startswith("chores"):               # idle 5 min, then back-to-back short answers with short gaps (~150 W)
        top = float(kind[6:] or 185)            # "chores150": the same with the card capped at 150 W
        out = [28.0] * int(300 / POLL)
        while len(out) < steps:
            out += [top] * rng.randint(2, 12) + [45.0] * rng.randint(1, 3)
        return out[:steps]
    if kind == "bench10":                        # 10 answers: 7 s prompt at 170 W, 19 s generation at 186 W, 2 s gap
        one = [170.0] * 4 + [186.0] * 10 + [40.0]
        return ([28.0] * 150 + one * 10 + [28.0] * steps)[:steps]
    raise ValueError(kind)


class V1:
    """v1's law, for comparison: max(BIOS curve on the CPU, GPU ramp 45-60 °C), every header, step down 4."""
    BIOS = {1: [(20, 51), (65, 178), (70, 255)], 2: [(20, 51), (65, 178), (70, 255)], 4: [(20, 51), (55, 178), (60, 255)]}

    def __init__(self, duty):
        self.duty = dict(duty)
        self.override = False

    def step(self, gpu, cpu, dt):
        demand = max(0, min(255, 255 * (gpu - 45) / 15))
        for n in self.duty:
            t = round(max(gpu_fan.interp(self.BIOS[n], cpu), demand))
            self.duty[n] = t if t >= self.duty[n] else max(t, self.duty[n] - 4)
        return dict(self.duty)


def run(ctl_kind, load, weights, ta=TA, cpu=lambda t: 32.0, seconds=3600, seed=1, kw=None):
    rng = random.Random(seed)
    power = load_profile(load, seconds, rng)
    duty0 = {1: 80, 2: 80, 4: 87}
    ctl = gpu_fan.Controller(duty0, **(kw or {})) if ctl_kind == "v2" else V1(duty0)
    duty = dict(duty0)
    pf = 28.0
    d = sum(weights[n] * duty[n] / 255 for n in weights)
    ts = ta + 28.0 * R_FULL * d ** -N                        # start at the idle steady state (28 W)
    temps, duties, overrides = [], [], 0
    was = False
    for k, p in enumerate(power):
        t = k * POLL
        for _ in range(4):                                   # plant at POLL/4
            h = POLL / 4
            pf += (p - pf) * (1 - math.exp(-h / TAU_J))
            d = sum(weights[n] * duty[n] / 255 for n in weights)
            ts += h * (p - (ts - ta) / (R_FULL * d ** -N)) / C
        tj = ts + R_JS * pf
        duty = ctl.step(int(tj), cpu(t), POLL, p) if ctl_kind == "v2" else ctl.step(int(tj), cpu(t), POLL)
        if getattr(ctl, "override", False) and not was:
            overrides += 1
        was = getattr(ctl, "override", False)
        temps.append(tj)
        duties.append(dict(duty))
    return power, temps, duties, overrides


def summary(name, power, temps, duties, overrides):
    n = len(temps)
    tail = slice(n - int(600 / POLL), n)                     # last 10 min
    late = slice(int(600 / POLL), n)
    hot76 = sum(1 for x in temps[late] if x >= 76) * POLL
    tmax = max(temps)
    moves = max(d[4] for d in duties[tail]) - min(d[4] for d in duties[tail])
    sd = statistics.pstdev(d[4] for d in duties[n - int(1200 / POLL):])
    mean = {h: sum(d[h] for d in duties[tail]) / len(duties[tail]) for h in (1, 2, 4)}
    # fan noise ~ 50 log10(rpm); rpm ~ duty: mean "loudness" relative to all-full, per header, last 10 min
    db = {h: 50 * math.log10(max(mean[h], 1) / 255) for h in (1, 2, 4)}
    print(f"{name:44s} Tmax {tmax:5.1f}  last10 {min(temps[tail]):4.1f}-{max(temps[tail]):4.1f} °C  "
          f">=76 {hot76:4.0f}s  ovr {overrides}  duty1/2/4 {mean[1]:3.0f}/{mean[2]:3.0f}/{mean[4]:3.0f}  "
          f"(dB vs full {db[1]:+.0f}/{db[2]:+.0f}/{db[4]:+.0f})  pwm4 range {moves} sd {sd:.0f}")
    return tmax, hot76, overrides, moves, sd


def main():
    bad = []
    cases = []
    for w in WEIGHTS:
        for load in ("step185", "chores", "chores150", "chores125", "bench10", "step185-stop"):
            cases.append((w, load, TA))
    for ta in (22.0, 33.0):
        cases.append(("noctua-led", "step185", ta))
        cases.append(("noctua-led", "chores", ta))
    for w, load, ta in cases:
        for kind in ("v1", "v2"):
            power, temps, duties, ovr = run(kind, load, WEIGHTS[w], ta=ta)
            tmax, hot76, o, moves, sd = summary(f"{kind} {w} {load} Ta={ta:.0f}", power, temps, duties, ovr)
            if kind == "v2":
                limits = []
                if tmax >= 78:
                    limits.append("reached 78")
                if hot76 > 30:
                    limits.append(f"{hot76:.0f} s at >=76")
                if o:
                    limits.append(f"{o} override(s)")
                if load == "step185" and moves >= 4:
                    limits.append(f"steady-load pwm4 range {moves}")
                if load.startswith("chores") and sd >= 30:
                    limits.append(f"chores pwm4 sd {sd:.0f}")
                if limits:
                    bad.append(f"{w} {load} Ta={ta:.0f}: {', '.join(limits)}")
    # The stop case: after the load ends, the Noctua must be back at its floor within 8 minutes (1 unit per poll).
    power, temps, duties, _ = run("v2", "step185-stop", WEIGHTS["noctua-led"])
    k = int((2100 + 480) / POLL)
    print(f"v2 step185-stop: pwm4 8 min after the load ended = {duties[k][4]}, GPU {temps[k]:.1f} °C")
    if duties[k][4] > gpu_fan.MIN_DUTY[4] + 10:
        bad.append(f"stop: pwm4 still {duties[k][4]} 8 min after the load")
    # A CPU load with the GPU idle: the Noctua must stay at its floor.
    power, temps, duties, _ = run("v2", "bench10", WEIGHTS["noctua-led"], cpu=lambda t: 75.0, seconds=200)
    print(f"v2 GPU idle, CPU 75 °C: pwm1/2/4 = {duties[-1][1]}/{duties[-1][2]}/{duties[-1][4]}")
    if duties[-1][4] != gpu_fan.MIN_DUTY[4]:
        bad.append("CPU load moved the Noctua")
    print("RESULT: " + ("PASS" if not bad else "FAIL\n  " + "\n  ".join(bad)))
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())

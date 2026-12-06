#!/usr/bin/env python3
"""gpu-fan v3: drive kala's fans from each GPU's own temperature, and the CPU's, as slowly as is safe.

v1 (11-04) set every header to the higher of its BIOS curve and a GPU ramp that reached 100 % at 60 °C. Under a
steady load on the P100 that kept every fan, the CPU's included, at 90-100 % day and night, 20 °C below any limit.
v2 (11-27, never installed) held the hottest GPU at GPU_TARGET with the least airflow. v3 (12-05) is v2 for the two
P100s on the ROG Strix Z590-E, each with its own duct fan on its own header:

  GPU loops  one per card (CARDS, keyed by PCI bus id). Each holds ITS card at GPU_TARGET with the least airflow that
             does it, spent in stages: that card's duct fan first, then the case fans (pwm1), then the CPU header
             (pwm2). Three terms: a feed-forward from the card's power (smoothed over FF_SMOOTH, so it sees a load's
             trend, not each answer), which moves the fans as soon as a load starts; a proportional band starting
             GPU_BAND below the target; and an integral that trims the steady state. The temperature it sees has the
             die's quick rise over the heatsink taken out (DIE_RISE * (power - smoothed power)) and is smoothed over
             GPU_SMOOTH, so the fans do not chase single answers. The law is v2's, tuned in sim_gpu_fan.py.
  CPU loop   pwm1 and pwm2 follow their own curves on the smoothed CPU package temperature (coretemp). The duct fans
             do not follow the CPU.
  A header shared by both cards (pwm1, pwm2) takes the higher of the two cards' duties. Each header takes the
  higher of the GPU and CPU loops and never goes below MIN_DUTY. Fans rise gently (SLEW_UP per poll), quickly once
  a card is FAST_ABOVE over its target or a CPU curve leads (SLEW_UP_FAST), and fall slowly (SLEW_DOWN).
  Overrides  a card at GPU_ALL_FULL or more (raw reading), or the CPU at CPU_ALL_FULL or more (smoothed), sends that
             loop's headers to 100 % at once, until the card is under GPU_TARGET + 1 and the CPU under
             CPU_ALL_FULL - 10. Any error (a card missing, an extra card, NVML failing), or stopping the service,
             sends every header to 100 % (as in v1).

Limits on this card (nvidia-smi -q): slowdown 82 °C, shutdown 85 °C; the driver's own thermal slowdown began near
79 °C in the 10-29 and 11-04 tests. The CPU (i7-11700K) throttles at 100 °C.

Usage (root):  gpu_fan.py            run the daemon
               gpu_fan.py full       all headers to 100 % (the fail-safe; the unit's ExecStopPost)
               gpu_fan.py restore-bios   hand the headers back to the BIOS curve
               gpu_fan.py --dry-run  (any user) print what it would set, write nothing
Python stdlib only.
"""
import ctypes
import glob
import math
import os
import signal
import sys
import time

CHIP = "nct6798"
# ROG Strix Z590-E (kala's board from 2026-12-05); headers found by stepping each pwm and watching the tachs (12-05)
# plus Hew's wiring. CPU_OPT (more case fans) stays on its BIOS curve.
HEADERS = (1, 2, 3, 4)       # pwm1 = CHA_FAN1 (case), pwm2 = CPU_FAN, pwm3 = CHA_FAN2 (16 GB duct), pwm4 = CHA_FAN3 (12 GB duct)
CARDS = {                    # PCI bus id -> (name, stages: the order that card's loop spends airflow in)
    "00000000:01:00.0": ("P100 16 GB", (3, 1, 2)),
    "00000000:02:00.0": ("P100 12 GB", (4, 1, 2)),
}
STAGES = (4, 1, 2)           # a lone Controller's default (the tests and sim_gpu_fan.py use it)

GPU_TARGET = 70              # °C the GPU loop holds under load (bursts peak ~4 °C over it: the die)
GPU_BAND = 12                # °C below the target where the proportional term starts
GPU_ALL_FULL = 78            # °C (raw): every header to 100 %
KP = 0.1                     # stage units per °C
KI = 0.0006                  # stage units per °C per second
GPU_SMOOTH = 20.0            # s, time constant of the GPU temperature filter
FF_P0, FF_GAIN = 60.0, 0.008 # feed-forward: stage units per W of smoothed GPU power above FF_P0 W
FF_SMOOTH = 60.0             # s, time constant of the power filter (one answer is 5-30 s; this sees the trend)
DIE_RISE = 0.053             # °C/W, die over heatsink (fit to the 11-04 traces): the loop sees the GPU temperature
                             # less DIE_RISE * (power - smoothed power), so a 5 s burst does not move the fans
I_RELAX = 120.0              # s: below the proportional band the integral relaxes to 0 with this time constant

# CPU curves, (package °C, duty of 255), on the smoothed coretemp package temperature. None: no CPU curve.
CPU_CURVES = {
    1: [(50, 64), (70, 90), (80, 150), (88, 255)],
    2: [(45, 64), (60, 90), (70, 128), (78, 178), (85, 230), (90, 255)],
    3: None,
    4: None,
}
CPU_ALL_FULL = 92            # °C (smoothed): every header to 100 %
CPU_SMOOTH = 10.0            # s

MIN_DUTY = {1: 64, 2: 64, 3: 64, 4: 64}  # 25 %: no header goes lower
SLEW_UP = 5                  # largest duty rise per poll while the GPU is under GPU_TARGET + FAST_ABOVE
SLEW_UP_FAST = 10            # ... and at or over it (the CPU curves always use this)
FAST_ABOVE = 3               # °C
SLEW_DOWN = 1                # largest duty drop per poll: about 6 min from 100 % to 25 %
POLL = 2.0                   # seconds between readings
LOG_EVERY = 300              # seconds between status lines in the journal
FULL, MANUAL, BIOS = 255, 1, 5   # duty; pwmN_enable values (1 = manual, 5 = SmartFan IV)


def interp(pts, x):
    if x <= pts[0][0]:
        return pts[0][1]
    for (t0, d0), (t1, d1) in zip(pts, pts[1:]):
        if x <= t1:
            return d1 if t1 == t0 else d0 + (d1 - d0) * (x - t0) / (t1 - t0)
    return pts[-1][1]


class Controller:
    """The control law, with no hardware: step(gpu °C, cpu °C, dt s, gpu W) -> {header: duty}. Pure, so it can be
    tested."""

    def __init__(self, duty, target=GPU_TARGET, band=GPU_BAND, kp=KP, ki=KI, gpu_all_full=GPU_ALL_FULL,
                 cpu_all_full=CPU_ALL_FULL, cpu_curves=None, stages=STAGES, min_duty=None,
                 slew_up=SLEW_UP, slew_up_fast=SLEW_UP_FAST, fast_above=FAST_ABOVE, slew_down=SLEW_DOWN, gpu_smooth=GPU_SMOOTH, cpu_smooth=CPU_SMOOTH,
                 i_relax=I_RELAX, ff_p0=FF_P0, ff_gain=FF_GAIN, ff_smooth=FF_SMOOTH, die_rise=DIE_RISE):
        self.target, self.band, self.kp, self.ki = target, band, kp, ki
        self.gpu_all_full, self.cpu_all_full = gpu_all_full, cpu_all_full
        self.cpu_curves = CPU_CURVES if cpu_curves is None else cpu_curves
        self.stages = stages
        self.min_duty = MIN_DUTY if min_duty is None else min_duty
        self.slew_up, self.slew_up_fast, self.fast_above, self.slew_down = slew_up, slew_up_fast, fast_above, slew_down
        self.gpu_smooth, self.cpu_smooth, self.i_relax = gpu_smooth, cpu_smooth, i_relax
        self.ff_p0, self.ff_gain, self.ff_smooth, self.die_rise = ff_p0, ff_gain, ff_smooth, die_rise
        self.u_max = float(len(stages))
        self.duty = {n: int(duty[n]) for n in stages}
        self.g = self.c = self.w = None   # smoothed GPU and CPU temperatures, smoothed GPU power
        self.ff = 0.0                # feed-forward term, stage units
        self.i = 0.0                 # integral term, stage units
        self.u = 0.0                 # GPU loop output, stage units (0 .. len(stages))
        self.override = False

    def _smooth(self, old, new, dt, tau):
        return new if old is None else old + (new - old) * (1 - math.exp(-dt / tau))

    def step(self, gpu, cpu, dt, power=None):
        seen = gpu
        if power is not None:
            self.w = self._smooth(self.w, power, dt, self.ff_smooth)
            self.ff = self.ff_gain * max(0.0, self.w - self.ff_p0)
            seen = gpu - self.die_rise * (power - self.w)
        self.g = self._smooth(self.g, seen, dt, self.gpu_smooth)
        self.c = self._smooth(self.c, cpu, dt, self.cpu_smooth)

        # GPU loop: feed-forward from the power, a proportional band from target - band, and an integral that
        # trims the steady state (and can cancel the other two when the floor is enough).
        e = self.g - self.target
        p = self.kp * (self.g - (self.target - self.band))
        if p <= 0:
            self.i *= math.exp(-dt / self.i_relax)       # idle: forget the last load's trim
            p = 0.0
        u = self.ff + p + self.i
        # Integrate unless the output is pinned in the direction the error pushes (anti-windup).
        if not ((u >= self.u_max and e > 0) or (u <= 0 and e < 0)):
            self.i += self.ki * e * dt
            self.i = min(max(self.i, -self.u_max - self.kp * self.band), self.u_max)
        self.u = min(max(self.ff + p + self.i, 0.0), self.u_max)

        # Overrides, with hysteresis: the GPU's on the raw reading (its slowdown acts on the die), the CPU's on the
        # smoothed one (a one-second turbo spike is the CPU's own business; it throttles itself at 100 °C).
        if gpu >= self.gpu_all_full or self.c >= self.cpu_all_full:
            self.override = True
        elif self.override and gpu < self.target + 1 and self.c < self.cpu_all_full - 10:
            self.override = False

        gpu_up = self.slew_up_fast if gpu >= self.target + self.fast_above else self.slew_up
        for k, n in enumerate(self.stages):
            lo = self.min_duty[n]
            gpu_duty = lo + (FULL - lo) * min(max(self.u - k, 0.0), 1.0)
            curve = self.cpu_curves.get(n)
            cpu_duty = interp(curve, self.c) if curve else 0
            want = round(max(lo, gpu_duty, cpu_duty))
            up = self.slew_up_fast if curve and cpu_duty >= gpu_duty and cpu_duty > self.duty[n] else gpu_up
            if self.override:
                self.duty[n] = FULL
            elif want >= self.duty[n]:
                self.duty[n] = min(want, self.duty[n] + up)
            else:
                self.duty[n] = max(want, self.duty[n] - self.slew_down)
        return dict(self.duty)


class Fleet:
    """One Controller per card. step({bus id: (°C, W)}, cpu °C, dt s) -> {header: duty}, each header at the highest
    duty any card's loop asks for. Pure, so it can be tested."""

    def __init__(self, duty, cards=None, **kw):
        cards = CARDS if cards is None else cards
        self.names = {bus: name for bus, (name, _) in cards.items()}
        self.ctl = {bus: Controller(duty, stages=stages, **kw) for bus, (_, stages) in cards.items()}

    @property
    def override(self):
        return any(c.override for c in self.ctl.values())

    def step(self, readings, cpu, dt):
        if set(readings) != set(self.ctl):
            raise RuntimeError(f"GPUs {sorted(readings)} are not the configured cards {sorted(self.ctl)}")
        out = {}
        for bus, c in self.ctl.items():
            gpu, power = readings[bus]
            for n, d in c.step(gpu, cpu, dt, power).items():
                out[n] = max(out.get(n, 0), d)
        return out


# --- hardware ---------------------------------------------------------------------------------------------------

def log(msg):
    print(msg, flush=True)


def read(path):
    with open(path) as f:
        return f.read().strip()


def write(path, value):
    with open(path, "w") as f:
        f.write(str(value))


def find_hwmon(name, timeout=60):
    """The hwmon number changes between boots; find the chip by name, waiting for the module to load."""
    end = time.time() + timeout
    while True:
        for d in glob.glob("/sys/class/hwmon/hwmon*"):
            try:
                if read(f"{d}/name") == name:
                    return d
            except OSError:
                pass
        if time.time() > end:
            raise RuntimeError(f"no {name} hwmon after {timeout} s")
        time.sleep(2)


def cpu_package_input(hw):
    for t in sorted(glob.glob(f"{hw}/temp*_label")):
        if read(t) == "Package id 0":
            return t[:-len("label")] + "input"
    raise RuntimeError("coretemp has no 'Package id 0'")


class GPUs:
    """Each card's temperature and power through NVML, by PCI bus id (initialised once; no nvidia-smi process per
    reading). Any card missing, any extra card, or any NVML error raises, and the caller sends the fans to full."""

    def __init__(self, buses=None):
        self.nvml = ctypes.CDLL("libnvidia-ml.so.1")
        rc = self.nvml.nvmlInit_v2()
        if rc:
            raise RuntimeError(f"nvmlInit_v2 rc={rc}")
        self.buses = list(CARDS if buses is None else buses)

    def read(self):
        """{bus id: (°C, W)} for every configured card."""
        n = ctypes.c_uint()
        rc = self.nvml.nvmlDeviceGetCount_v2(ctypes.byref(n))
        if rc or n.value != len(self.buses):
            raise RuntimeError(f"nvmlDeviceGetCount_v2 rc={rc} count={n.value}, expected {len(self.buses)}")
        out = {}
        for bus in self.buses:
            h, t, mw = ctypes.c_void_p(), ctypes.c_uint(), ctypes.c_uint()
            rc = self.nvml.nvmlDeviceGetHandleByPciBusId_v2(ctypes.c_char_p(bus.encode()), ctypes.byref(h))
            if not rc:
                rc = self.nvml.nvmlDeviceGetTemperature(h, 0, ctypes.byref(t))   # 0 = NVML_TEMPERATURE_GPU
            if not rc:
                rc = self.nvml.nvmlDeviceGetPowerUsage(h, ctypes.byref(mw))       # milliwatts
            if rc:
                raise RuntimeError(f"GPU {bus} temperature/power rc={rc}")
            out[bus] = (t.value, mw.value / 1000)
        return out


def set_all(hw, enable, duty=None):
    for n in HEADERS:
        write(f"{hw}/pwm{n}_enable", enable)
        if duty is not None:
            write(f"{hw}/pwm{n}", duty)


def run(hw, dry_run):
    cpu_path = cpu_package_input(find_hwmon("coretemp"))
    gpus = GPUs()
    fleet = Fleet({n: int(read(f"{hw}/pwm{n}")) for n in HEADERS})
    duty = {n: int(read(f"{hw}/pwm{n}")) for n in HEADERS}
    if not dry_run:
        for n in HEADERS:
            write(f"{hw}/pwm{n}_enable", MANUAL)
            write(f"{hw}/pwm{n}", duty[n])
    log(f"gpu-fan v3: each card held at {GPU_TARGET} °C (band from {GPU_TARGET - GPU_BAND}); "
        + "; ".join(f"{name} {bus[-7:]} stages pwm{'>pwm'.join(map(str, st))}" for bus, (name, st) in CARDS.items())
        + f"; all 100 % at a card's {GPU_ALL_FULL} °C or CPU {CPU_ALL_FULL} °C{'; dry run' if dry_run else ''}")
    last_log, polls, was_override, t_prev = 0.0, 0, False, time.monotonic()
    while True:
        r = gpus.read()
        c = int(read(cpu_path)) / 1000
        now_m = time.monotonic()
        dt, t_prev = (now_m - t_prev) or POLL, now_m
        duty = fleet.step(r, c, min(dt, 10 * POLL))
        if not dry_run:
            for n in HEADERS:
                # The driver reports manual mode at duty 255 as 0 (full speed), so both mean we're in control.
                mode = read(f"{hw}/pwm{n}_enable")
                if mode not in ("0", str(MANUAL)):
                    log(f"pwm{n} left manual mode (enable={mode}); taking it back")
                    write(f"{hw}/pwm{n}_enable", MANUAL)
                write(f"{hw}/pwm{n}", duty[n])
        now = time.time()
        if fleet.override != was_override:
            hot = ", ".join(f"{fleet.names[b]} {r[b][0]} °C" for b in r)
            log(f"{'OVERRIDE: its headers 100 %' if fleet.override else 'override over'} ({hot}, CPU {c:.0f} °C)")
            was_override = fleet.override
        if dry_run or now - last_log >= LOG_EVERY:
            rpm = "/".join(read(f"{hw}/fan{n}_input") for n in HEADERS)
            cards = " | ".join(
                f"{fleet.names[b]} {r[b][0]} °C ({k.g:.1f}) {r[b][1]:.0f} W ({k.w:.0f}) u {k.u:.2f} ff {k.ff:.2f} i {k.i:+.2f}"
                for b, k in fleet.ctl.items())
            log(f"{cards} | CPU {c:.0f} °C -> pwm{'/'.join(map(str, HEADERS))} = "
                f"{'/'.join(str(duty[n]) for n in HEADERS)} (rpm {rpm})")
            last_log = now
        polls += 1
        if dry_run and polls >= 5:
            return
        time.sleep(POLL)


def main():
    args = sys.argv[1:]
    dry_run = args == ["--dry-run"]
    if not dry_run and os.geteuid() != 0:
        sys.exit("run as root (or --dry-run)")
    try:
        hw = find_hwmon(CHIP)
    except RuntimeError as e:
        sys.exit(f"{e} (is nct6775 loaded?)")
    if args == ["full"]:
        set_all(hw, MANUAL, FULL)
        log("all headers at 100 %")
        return
    if args == ["restore-bios"]:
        set_all(hw, BIOS)
        log("headers back on the BIOS curve")
        return
    if args and not dry_run:
        sys.exit(__doc__)
    if not dry_run:
        def on_term(signum, frame):
            set_all(hw, MANUAL, FULL)
            log("stopping: all headers at 100 %")
            sys.exit(0)
        signal.signal(signal.SIGTERM, on_term)
    try:
        run(hw, dry_run)
    except Exception as e:      # any failure: fans to full, exit non-zero so systemd restarts us
        if not dry_run:
            set_all(hw, MANUAL, FULL)
        sys.exit(f"error: {e!r}; all headers at 100 %")


if __name__ == "__main__":
    main()

#!/usr/bin/env python3
"""gpu-fan: drive kala's case fans from the GPU temperature.

kala's BIOS fan curves follow the CPU, which sits near 30 °C while the passive Tesla P100 heats to its 79 °C
thermal throttle, so the fans never speed up. This daemon takes the headers off the BIOS curve and sets each
one to the higher of
  - that header's own BIOS curve, read from the chip at start (so the CPU stays covered), and
  - a GPU ramp, 0 % at GPU_LOW to 100 % at GPU_HIGH, from the hottest NVIDIA GPU.
Fans speed up at once and slow down gradually. Any error, or stopping the service, sets the headers to 100 %.

Usage (root):  gpu_fan.py            run the daemon
               gpu_fan.py full       all headers to 100 % (the fail-safe; the unit's ExecStopPost)
               gpu_fan.py restore-bios   hand the headers back to the BIOS curve
               gpu_fan.py --dry-run  (any user) print what it would set, write nothing
Python stdlib only.
"""
import ctypes
import glob
import os
import signal
import sys
import time

CHIP = "nct6798"
HEADERS = (1, 2, 4)          # pwm1 = CHA_FAN1, pwm2 = CPU_FAN (+ CPU_OPT), pwm4 = CHA_FAN2 (Noctua on the P100 duct)
GPU_LOW, GPU_HIGH = 45, 60   # °C: GPU demand 0 % at GPU_LOW, 100 % at GPU_HIGH
POLL = 2.0                   # seconds between readings
STEP_DOWN = 4                # largest duty drop per poll (of 255): about 90 s from full to idle
LOG_EVERY = 300              # seconds between status lines in the journal
FULL, MANUAL, BIOS = 255, 1, 5   # duty; pwmN_enable values (1 = manual, 5 = SmartFan IV)


def log(msg):
    print(msg, flush=True)


def read(path):
    with open(path) as f:
        return f.read().strip()


def write(path, value):
    with open(path, "w") as f:
        f.write(str(value))


def find_hwmon(timeout=60):
    """The hwmon number changes between boots; find the chip by name, waiting for the module to load."""
    end = time.time() + timeout
    while True:
        for d in glob.glob("/sys/class/hwmon/hwmon*"):
            try:
                if read(f"{d}/name") == CHIP:
                    return d
            except OSError:
                pass
        if time.time() > end:
            sys.exit(f"no {CHIP} hwmon after {timeout} s (is nct6775 loaded?)")
        time.sleep(2)


def bios_curve(hw, n):
    """(temperature input path, [(°C, duty), ...]) for header n, as the BIOS programmed it."""
    pts = []
    for p in range(1, 8):
        t = f"{hw}/pwm{n}_auto_point{p}_temp"
        if not os.path.exists(t):
            break
        pts.append((int(read(t)) / 1000, int(read(f"{hw}/pwm{n}_auto_point{p}_pwm"))))
    if not pts:
        sys.exit(f"pwm{n} has no auto points")
    return f"{hw}/temp{read(f'{hw}/pwm{n}_temp_sel')}_input", pts


def interp(pts, x):
    if x <= pts[0][0]:
        return pts[0][1]
    for (t0, d0), (t1, d1) in zip(pts, pts[1:]):
        if x <= t1:
            return d1 if t1 == t0 else d0 + (d1 - d0) * (x - t0) / (t1 - t0)
    return pts[-1][1]


def gpu_demand(temp):
    return max(0, min(FULL, FULL * (temp - GPU_LOW) / (GPU_HIGH - GPU_LOW)))


class GPUs:
    """Hottest GPU temperature through NVML (initialised once; no nvidia-smi process per reading)."""

    def __init__(self):
        self.nvml = ctypes.CDLL("libnvidia-ml.so.1")
        rc = self.nvml.nvmlInit_v2()
        if rc:
            raise RuntimeError(f"nvmlInit_v2 rc={rc}")

    def hottest(self):
        n = ctypes.c_uint()
        rc = self.nvml.nvmlDeviceGetCount_v2(ctypes.byref(n))
        if rc or n.value == 0:
            raise RuntimeError(f"nvmlDeviceGetCount_v2 rc={rc} count={n.value}")
        temps = []
        for i in range(n.value):
            h, t = ctypes.c_void_p(), ctypes.c_uint()
            rc = self.nvml.nvmlDeviceGetHandleByIndex_v2(i, ctypes.byref(h))
            if not rc:
                rc = self.nvml.nvmlDeviceGetTemperature(h, 0, ctypes.byref(t))   # 0 = NVML_TEMPERATURE_GPU
            if rc:
                raise RuntimeError(f"GPU {i} temperature rc={rc}")
            temps.append(t.value)
        return max(temps)


def set_all(hw, enable, duty=None):
    for n in HEADERS:
        write(f"{hw}/pwm{n}_enable", enable)
        if duty is not None:
            write(f"{hw}/pwm{n}", duty)


def run(hw, dry_run):
    curves = {n: bios_curve(hw, n) for n in HEADERS}
    for n, (src, pts) in curves.items():
        line = f"pwm{n}: BIOS curve {pts} on {os.path.basename(src)}"
        if read(f"{hw}/pwm{n}_enable") == str(BIOS):
            # Check our reading of the curve against what the chip is doing right now.
            line += (f"; chip now {read(f'{hw}/pwm{n}')}, our curve says "
                     f"{round(interp(pts, int(read(src)) / 1000))} at {int(read(src)) / 1000:.1f} °C")
        log(line)
    gpus = GPUs()
    duty = {n: int(read(f"{hw}/pwm{n}")) for n in HEADERS}
    if not dry_run:
        for n in HEADERS:
            write(f"{hw}/pwm{n}_enable", MANUAL)
            write(f"{hw}/pwm{n}", duty[n])
        log(f"manual control of pwm{'/'.join(map(str, HEADERS))}; GPU ramp {GPU_LOW}-{GPU_HIGH} °C")
    last_log = 0.0
    polls = 0
    while True:
        g = gpus.hottest()
        demand = gpu_demand(g)
        for n, (src, pts) in curves.items():
            target = round(max(interp(pts, int(read(src)) / 1000), demand))
            duty[n] = target if target >= duty[n] else max(target, duty[n] - STEP_DOWN)
            if not dry_run:
                # The driver reports manual mode at duty 255 as 0 (full speed), so both mean we're in control.
                mode = read(f"{hw}/pwm{n}_enable")
                if mode not in ("0", str(MANUAL)):
                    log(f"pwm{n} left manual mode (enable={mode}); taking it back")
                    write(f"{hw}/pwm{n}_enable", MANUAL)
                write(f"{hw}/pwm{n}", duty[n])
        now = time.time()
        if dry_run or now - last_log >= LOG_EVERY:
            rpm = "/".join(read(f"{hw}/fan{n}_input") for n in HEADERS)
            log(f"GPU {g} °C -> pwm{'/'.join(map(str, HEADERS))} = {'/'.join(str(duty[n]) for n in HEADERS)}"
                f" (rpm {rpm})")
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
    hw = find_hwmon()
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

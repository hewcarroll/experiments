#!/usr/bin/env python3
"""Tests for gpu_fan.py v3: the control law's invariants (one card), the per-card fleet, NVML by bus id, and every
write path against a fake hwmon tree.

  python3 -I test_gpu_fan.py -v
"""
import os
import signal
import sys
import tempfile
import ctypes
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import gpu_fan as G  # noqa: E402

FLOOR = G.MIN_DUTY
B16, B12 = "00000000:01:00.0", "00000000:02:00.0"


def both(t16, w16, t12=38, w12=28.0):
    return {B16: (t16, w16), B12: (t12, w12)}


def ctl(duty=None, **kw):
    return G.Controller(duty or {1: 64, 2: 64, 4: 64}, **kw)


def hold(c, gpu, cpu, power, steps, dt=2.0):
    out = None
    for _ in range(steps):
        out = c.step(gpu, cpu, dt, power)
    return out


class Law(unittest.TestCase):
    def test_interp(self):
        pts = [(50, 64), (70, 90), (80, 150)]
        self.assertEqual(G.interp(pts, 10), 64)
        self.assertEqual(G.interp(pts, 99), 150)
        self.assertAlmostEqual(G.interp(pts, 75), 120)

    def test_idle_everything_at_floor(self):
        d = hold(ctl(), 38, 32, 28, 300)
        self.assertEqual(d, {1: FLOOR[1], 2: FLOOR[2], 4: FLOOR[4]})

    def test_cpu_load_does_not_move_the_noctua(self):
        d = hold(ctl(), 40, 80, 28, 300)
        self.assertEqual(d[4], FLOOR[4])
        self.assertEqual(d[2], round(G.interp(G.CPU_CURVES[2], 80)))
        self.assertEqual(d[1], round(G.interp(G.CPU_CURVES[1], 80)))

    def test_gpu_override_and_hysteresis(self):
        c = ctl()
        d = c.step(G.GPU_ALL_FULL, 32, 2.0, 185)
        self.assertEqual(d, {1: 255, 2: 255, 4: 255}, "override must not wait for the slew")
        d = hold(c, G.GPU_TARGET + 1, 32, 185, 50)          # under the trigger, not yet under target + 1
        self.assertTrue(c.override)
        self.assertEqual(d, {1: 255, 2: 255, 4: 255})
        d = c.step(G.GPU_TARGET, 32, 2.0, 28)
        self.assertFalse(c.override)
        self.assertEqual(d[2], 254, "after the override the fans come down at SLEW_DOWN")

    def test_cpu_override(self):
        c = ctl()
        self.assertEqual(c.step(40, G.CPU_ALL_FULL, 2.0, 28), {1: 255, 2: 255, 4: 255})
        hold(c, 40, G.CPU_ALL_FULL - 9, 28, 60)
        self.assertTrue(c.override, "the CPU must be 10 °C under the trigger before it ends")
        hold(c, 40, G.CPU_ALL_FULL - 12, 28, 60)
        self.assertFalse(c.override)

    def test_cpu_spike_is_not_an_override(self):
        c = ctl()
        hold(c, 40, 60, 28, 30)
        c.step(40, 99, 2.0, 28)                              # one 2 s turbo spike
        self.assertFalse(c.override)

    def test_noctua_leads_the_stages(self):
        c = ctl()
        for k in range(1500):                                # a slow climb to 77 °C at 190 W, the CPU cool
            g = min(77, 40 + k // 20)
            d = c.step(g, 32, 2.0, 190)
            if d[1] > FLOOR[1]:
                self.assertGreaterEqual(d[4], d[1], f"pwm1 rose ahead of the Noctua at step {k}")
            if d[2] > FLOOR[2]:
                self.assertGreaterEqual(d[1], d[2], f"pwm2 rose ahead of pwm1 at step {k}")
        self.assertEqual(d, {1: 255, 2: 255, 4: 255}, "held 7 °C over target, every stage ends at full")

    def test_slew_limits(self):
        c = ctl({1: 255, 2: 255, 4: 255})
        prev = c.duty[4]
        for _ in range(20):
            d = c.step(40, 32, 2.0, 28)
            self.assertEqual(prev - d[4], G.SLEW_DOWN)
            prev = d[4]
        c = ctl()
        c.i = 3.0                                            # demand full at once
        d = c.step(G.GPU_TARGET, 32, 2.0, 185)
        self.assertEqual(d[4], FLOOR[4] + G.SLEW_UP, "gentle rise under target + FAST_ABOVE")
        d = c.step(G.GPU_TARGET + G.FAST_ABOVE, 32, 2.0, 185)
        self.assertEqual(d[4], FLOOR[4] + G.SLEW_UP + G.SLEW_UP_FAST, "fast rise at target + FAST_ABOVE")

    def test_cpu_curve_rises_fast(self):
        c = ctl()
        d = c.step(40, 85, 2.0, 28)                          # first reading: smoothing starts at the value
        self.assertEqual(d[2], FLOOR[2] + G.SLEW_UP_FAST)

    def test_floor_holds_with_a_negative_integral(self):
        c = ctl()
        c.i = -10.0
        d = hold(c, 69, 32, 60, 50)
        self.assertTrue(all(d[n] >= FLOOR[n] for n in d))

    def test_integral_bounded_and_unwinds(self):
        c = ctl()
        hold(c, 77, 32, 190, 3000)                           # pinned at full for 100 min
        self.assertLessEqual(c.i, c.u_max)
        hold(c, 55, 32, 40, 150)                             # 5 min cool
        self.assertLess(c.u, 1.0, "the loop must let go once the card is cool")

    def test_burst_does_not_move_the_fans_much(self):
        c = ctl()
        hold(c, 66, 32, 150, 600)                           # settle at a steady ~150 W
        before = dict(c.duty)
        lo, hi = 999, 0
        for k in range(15):                                  # one 30 s answer: power and the die jump together
            d = c.step(66 + round(G.DIE_RISE * 35), 32, 2.0, 185)
            lo, hi = min(lo, d[4]), max(hi, d[4])
        self.assertLessEqual(hi - before[4], 4 * G.SLEW_UP)
        self.assertGreaterEqual(lo, before[4] - G.SLEW_DOWN)


def fleet(duty=None, **kw):
    return G.Fleet(duty or {1: 64, 2: 64, 3: 64, 4: 64}, **kw)


def run_fleet(f, readings, cpu, steps, dt=2.0):
    out = None
    for _ in range(steps):
        out = f.step(readings, cpu, dt)
    return out


class Cards(unittest.TestCase):
    def test_config_covers_every_header_once_as_a_duct(self):
        ducts = [st[0] for _, st in G.CARDS.values()]
        self.assertEqual(sorted(ducts), [3, 4])
        self.assertEqual({n for _, st in G.CARDS.values() for n in st}, set(G.HEADERS))
        self.assertEqual(G.CARDS[B16][1][0], 3, "16 GB card on CHA_FAN2 = pwm3")
        self.assertEqual(G.CARDS[B12][1][0], 4, "12 GB card on CHA_FAN3 = pwm4")

    def test_idle_everything_at_floor(self):
        d = run_fleet(fleet(), both(38, 28.0, 36, 26.0), 32, 300)
        self.assertEqual(d, {n: FLOOR[n] for n in (1, 2, 3, 4)})

    def test_each_duct_follows_only_its_own_card(self):
        d = run_fleet(fleet(), both(72, 190.0, 40, 30.0), 32, 300)   # 16 GB loaded, 12 GB idle
        self.assertGreater(d[3], FLOOR[3] + 60)
        self.assertEqual(d[4], FLOOR[4], "the idle card's duct fan must not move")
        d = run_fleet(fleet(), both(40, 30.0, 72, 190.0), 32, 300)   # and the other way round
        self.assertGreater(d[4], FLOOR[4] + 60)
        self.assertEqual(d[3], FLOOR[3])

    def test_shared_headers_take_the_higher_demand(self):
        f = fleet()
        d = run_fleet(f, both(77, 200.0, 50, 60.0), 32, 1500)       # 16 GB held 7 °C over target: every stage
        self.assertEqual((d[3], d[1], d[2]), (255, 255, 255))
        self.assertLess(d[4], 255)
        self.assertEqual(d[1], max(k.duty.get(1, 0) for k in f.ctl.values()))

    def test_one_card_override_leaves_the_other_duct_alone(self):
        f = fleet()
        run_fleet(f, both(40, 30.0, 40, 30.0), 32, 50)
        d = f.step(both(40, 30.0, G.GPU_ALL_FULL, 185.0), 32, 2.0)
        self.assertTrue(f.override)
        self.assertEqual((d[4], d[1], d[2]), (255, 255, 255), "the hot card's stages go full at once")
        self.assertLess(d[3], 255, "the cool card's duct is not the hot card's business")

    def test_missing_or_extra_card_raises(self):
        f = fleet()
        with self.assertRaises(RuntimeError):
            f.step({B16: (40, 30.0)}, 32, 2.0)
        with self.assertRaises(RuntimeError):
            f.step({**both(40, 30.0), "00000000:03:00.0": (40, 30.0)}, 32, 2.0)

    def test_combined_slew_is_bounded(self):
        f = fleet()
        prev = run_fleet(f, both(40, 30.0, 40, 30.0), 32, 50)
        for k in range(400):                                          # the two cards' loads swap every 40 s
            hot = (k // 20) % 2 == 0
            d = f.step(both(74 if hot else 45, 190.0 if hot else 40.0, 45 if hot else 74,
                            40.0 if hot else 190.0), 32, 2.0)
            for n in d:
                self.assertLessEqual(d[n] - prev[n], G.SLEW_UP_FAST, f"pwm{n} rose too fast at step {k}")
                self.assertLessEqual(prev[n] - d[n], G.SLEW_DOWN, f"pwm{n} fell too fast at step {k}")
            prev = d


class FakeNVML:
    """Just enough of libnvidia-ml for GPUs.read(): cards by bus id, a count, and error codes on demand."""

    def __init__(self, cards, count=None, fail=None):
        self.cards, self.count, self.fail = cards, len(cards) if count is None else count, fail or {}
        self.handles = {}

    def nvmlInit_v2(self):
        return 0

    def nvmlDeviceGetCount_v2(self, ref):
        ref._obj.value = self.count
        return 0

    def nvmlDeviceGetHandleByPciBusId_v2(self, bus, ref):
        b = bus.value.decode()
        if b not in self.cards:
            return 6                                                   # NVML_ERROR_NOT_FOUND
        ref._obj.value = 1000 + list(self.cards).index(b)
        self.handles[ref._obj.value] = b
        return 0

    def nvmlDeviceGetTemperature(self, h, sensor, ref):
        b = self.handles[h.value]
        if self.fail.get(b):
            return self.fail[b]
        ref._obj.value = self.cards[b][0]
        return 0

    def nvmlDeviceGetPowerUsage(self, h, ref):
        ref._obj.value = int(self.cards[self.handles[h.value]][1] * 1000)
        return 0


class NVML(unittest.TestCase):
    def gpus(self, nv):
        with mock.patch.object(ctypes, "CDLL", lambda name: nv):
            return G.GPUs()

    def test_reads_each_card_by_bus_id(self):
        g = self.gpus(FakeNVML({B16: (66, 190.5), B12: (55, 166.25)}))
        self.assertEqual(g.read(), {B16: (66, 190.5), B12: (55, 166.25)})

    def test_extra_card_raises(self):
        g = self.gpus(FakeNVML({B16: (40, 30.0), B12: (40, 30.0)}, count=3))
        with self.assertRaises(RuntimeError):
            g.read()

    def test_missing_card_raises(self):
        g = self.gpus(FakeNVML({B16: (40, 30.0), "00000000:05:00.0": (40, 30.0)}))
        with self.assertRaises(RuntimeError):
            g.read()

    def test_lost_card_raises(self):
        g = self.gpus(FakeNVML({B16: (40, 30.0), B12: (40, 30.0)}, fail={B12: 15}))   # 15 = GPU_IS_LOST
        with self.assertRaises(RuntimeError):
            g.read()


class FakeTree:
    """A fake nct6798 and coretemp under a temp dir."""

    def __init__(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.nct = os.path.join(self.tmp.name, "hwmon3")
        self.core = os.path.join(self.tmp.name, "hwmon1")
        os.makedirs(self.nct)
        os.makedirs(self.core)
        for n in (1, 2, 3, 4, 5, 6, 7):
            self.put(self.nct, f"pwm{n}", "87")
            self.put(self.nct, f"pwm{n}_enable", "5")
            self.put(self.nct, f"fan{n}_input", "900")
        self.put(self.core, "temp1_label", "Core 0")
        self.put(self.core, "temp1_input", "31000")
        self.put(self.core, "temp2_label", "Package id 0")
        self.put(self.core, "temp2_input", "33000")

    @staticmethod
    def put(d, name, value):
        with open(os.path.join(d, name), "w") as f:
            f.write(value + "\n")

    def get(self, name):
        with open(os.path.join(self.nct, name)) as f:
            return f.read().strip()

    def find(self, name, timeout=60):
        return {G.CHIP: self.nct, "coretemp": self.core}[name]

    def close(self):
        self.tmp.cleanup()


class FakeGPUs:
    def __init__(self, readings):
        self.readings = list(readings)

    def read(self):
        if not self.readings:
            raise RuntimeError("fake NVML gone")
        return self.readings.pop(0)


class Hardware(unittest.TestCase):
    def setUp(self):
        self.t = FakeTree()
        self.addCleanup(self.t.close)
        p = [mock.patch.object(G, "find_hwmon", self.t.find), mock.patch.object(G.time, "sleep", lambda s: None),
             mock.patch("os.geteuid", return_value=0)]
        for x in p:
            x.start()
            self.addCleanup(x.stop)

    def headers(self):
        return {n: (self.t.get(f"pwm{n}_enable"), self.t.get(f"pwm{n}")) for n in (1, 2, 3, 4, 5)}

    def test_cpu_package_input_picks_the_package(self):
        self.assertTrue(G.cpu_package_input(self.t.core).endswith("temp2_input"))

    def test_full_and_restore_bios(self):
        with mock.patch.object(sys, "argv", ["gpu-fan", "full"]):
            G.main()
        h = self.headers()
        self.assertEqual([h[n] for n in (1, 2, 3, 4)], [("1", "255")] * 4)
        self.assertEqual(h[5], ("5", "87"), "pwm5 is not ours")
        with mock.patch.object(sys, "argv", ["gpu-fan", "restore-bios"]):
            G.main()
        self.assertEqual([self.headers()[n][0] for n in (1, 2, 3, 4)], ["5"] * 4)

    def test_error_sends_every_header_full(self):
        readings = [both(66, 150.0)] * 3                          # three polls, then NVML fails
        with mock.patch.object(G, "GPUs", lambda: FakeGPUs(readings)), mock.patch.object(sys, "argv", ["gpu-fan"]):
            with self.assertRaises(SystemExit) as e:
                G.main()
        self.assertNotEqual(e.exception.code, 0)
        h = self.headers()
        self.assertEqual([h[n] for n in (1, 2, 3, 4)], [("1", "255")] * 4)

    def test_run_takes_manual_control_and_writes(self):
        writes = []
        real = G.write

        def spy(path, value):
            writes.append((os.path.basename(path), str(value)))
            real(path, value)
        readings = [both(40, 30.0)] * 4
        with mock.patch.object(G, "GPUs", lambda: FakeGPUs(readings)), mock.patch.object(G, "write", spy):
            with self.assertRaises(RuntimeError):
                G.run(self.t.nct, False)
        for n in (3, 4):
            self.assertIn((f"pwm{n}_enable", "1"), writes)
            self.assertEqual(self.t.get(f"pwm{n}"), str(87 - 4 * G.SLEW_DOWN), "from 87 at idle: down 1 per poll")
        self.assertFalse(any(w[0].startswith("pwm5") for w in writes), "pwm5 must never be written")

    def test_run_takes_back_a_header_that_left_manual(self):
        state = {"n": 0}

        class Flip(FakeGPUs):
            def read(s):
                state["n"] += 1
                if state["n"] == 2:
                    self.t.put(self.t.nct, "pwm2_enable", "5")
                return super().read()
        with mock.patch.object(G, "GPUs", lambda: Flip([both(40, 30.0)] * 3)):
            with self.assertRaises(RuntimeError):
                G.run(self.t.nct, False)
        self.assertEqual(self.t.get("pwm2_enable"), "1")

    def test_dry_run_writes_nothing(self):
        before = self.headers()
        with mock.patch.object(G, "GPUs", lambda: FakeGPUs([both(70, 185.0)] * 10)):
            G.run(self.t.nct, True)
        self.assertEqual(self.headers(), before)

    def test_sigterm_sends_every_header_full(self):
        def run(hw, dry_run):
            os.kill(os.getpid(), signal.SIGTERM)
        self.addCleanup(signal.signal, signal.SIGTERM, signal.SIG_DFL)
        with mock.patch.object(G, "run", run), mock.patch.object(sys, "argv", ["gpu-fan"]):
            with self.assertRaises(SystemExit) as e:
                G.main()
        self.assertEqual(e.exception.code, 0)
        self.assertEqual([self.headers()[n] for n in (1, 2, 3, 4)], [("1", "255")] * 4)

    def test_not_root(self):
        with mock.patch("os.geteuid", return_value=1000), mock.patch.object(sys, "argv", ["gpu-fan"]):
            with self.assertRaises(SystemExit) as e:
                G.main()
        self.assertIn("root", str(e.exception.code))


if __name__ == "__main__":
    unittest.main()

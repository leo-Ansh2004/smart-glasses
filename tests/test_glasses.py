"""Tests that run on a laptop, no Pi or sensors needed.

    python3 -m unittest discover -s tests

Needs Pillow (pip install pillow). luma.oled and smbus2 are only needed on the Pi.
"""

from __future__ import annotations

import io
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from glasses import imu  # noqa: E402
from glasses.display import Display  # noqa: E402
from glasses.main import tilt_lines  # noqa: E402
from glasses.sim import FakeBus, TerminalScreen  # noqa: E402


class FakeClock:
    def __init__(self, t: float = 0.0):
        self.t = t

    def __call__(self) -> float:
        return self.t


class AccelTiltTest(unittest.TestCase):
    def test_flat_is_level(self):
        pitch, roll = imu.accel_tilt(0, 0, 1)
        self.assertAlmostEqual(pitch, 0)
        self.assertAlmostEqual(roll, 0)

    def test_nod_and_side_tilt(self):
        self.assertAlmostEqual(imu.accel_tilt(-0.5, 0, 0.866)[0], 30, places=1)
        self.assertAlmostEqual(imu.accel_tilt(0, 0.5, 0.866)[1], 30, places=1)


class MPU6050Test(unittest.TestCase):
    def test_reads_fake_chip(self):
        clock = FakeClock()
        sensor = imu.MPU6050(bus=FakeBus(still_for=0, clock=clock))
        self.assertEqual(sensor.who_am_i(), 0x68)
        clock.t = 1.0  # a quarter of the 4 s nod: pitch at its 30 deg peak
        r = sensor.read()
        pitch, roll = imu.accel_tilt(r.ax, r.ay, r.az)
        self.assertAlmostEqual(pitch, 30, delta=0.2)
        self.assertAlmostEqual(r.temp_c, 25, delta=0.1)

    def test_calibration_removes_steady_drift(self):
        bus = FakeBus(clock=FakeClock())  # head still at t=0
        sensor = imu.MPU6050(bus=bus)
        original = bus.read_i2c_block_data

        def with_drift(address, register, length):
            raw = original(address, register, length)
            # Add +2 deg/s of fake drift on the gyro X axis (bytes 8-9).
            gx = int.from_bytes(bytes(raw[8:10]), "big", signed=True) + 2 * 131
            raw[8:10] = list(gx.to_bytes(2, "big", signed=True))
            return raw

        bus.read_i2c_block_data = with_drift
        sensor.calibrate_gyro(samples=10, delay=0)
        self.assertAlmostEqual(sensor.read().gx, 0, places=3)


class TiltTrackerTest(unittest.TestCase):
    def test_follows_simulated_head(self):
        clock = FakeClock()
        bus = FakeBus(still_for=0, clock=clock)
        sensor = imu.MPU6050(bus=bus)
        tracker = imu.TiltTracker()
        dt = 0.05
        for step in range(200):  # 10 seconds
            clock.t = step * dt
            pitch, roll = tracker.update(sensor.read(), dt)
        true_pitch, true_roll, _, _ = bus.angles(clock.t)
        self.assertAlmostEqual(pitch, true_pitch, delta=3)
        self.assertAlmostEqual(roll, true_roll, delta=3)


class DisplayTest(unittest.TestCase):
    def make(self, mirror=False):
        screen = TerminalScreen(out=io.StringIO())
        return Display(device=screen, mirror=mirror), screen

    def test_mirror_flips_left_to_right(self):
        display, _ = self.make()
        mirrored, _ = self.make(mirror=True)
        a = display.render(["Hi"])
        b = mirrored.render(["Hi"])
        self.assertEqual(a.getpixel((1, 3)), b.getpixel((126, 3)))
        self.assertNotEqual(a.tobytes(), b.tobytes())

    def test_wrap_fits_width(self):
        display, _ = self.make()
        for line in display.wrap("the quick brown fox jumps over the lazy dog " * 3):
            self.assertLessEqual(display.font.getlength(line), 128)

    def test_tilt_screen_draws(self):
        display, screen = self.make()
        display.show_lines(tilt_lines(12.3, -4.5))
        self.assertIn("█", screen.last_frame)
        self.assertEqual(len(screen.last_frame.splitlines()), 64 // 2 + 2)

    def test_tilt_lines_text(self):
        lines = tilt_lines(12.34, -4.5)
        self.assertIn("12.3", lines[2])
        self.assertIn("-4.5", lines[3])


if __name__ == "__main__":
    unittest.main()

"""Stand-ins for the hardware, so the code can run on a laptop with no Pi attached.

    cd src && python -m glasses.main --sim

`FakeBus` pretends to be the I2C bus with an MPU-6050 on it. It sends back raw
bytes in the same format as the real chip, so the real `MPU6050` class (and its
unit conversions) is what gets exercised. The "head" holds still for the first
couple of seconds (so gyro calibration sees no motion), then slowly nods and tilts.

`TerminalScreen` pretends to be the OLED and prints each frame in the terminal.
"""

from __future__ import annotations

import math
import struct
import sys
import time

from glasses import imu


class FakeBus:
    """Fake I2C bus: a head that nods (pitch) and tilts (roll) back and forth."""

    def __init__(
        self,
        pitch_amp: float = 30.0,
        roll_amp: float = 20.0,
        still_for: float = 2.0,
        clock=time.monotonic,
    ):
        self.pitch_amp = pitch_amp
        self.roll_amp = roll_amp
        self.still_for = still_for
        self.clock = clock
        self.start = clock()

    def write_byte_data(self, address: int, register: int, value: int) -> None:
        pass  # setup writes (wake up, filters) need no reply

    def read_byte_data(self, address: int, register: int) -> int:
        return 0x68 if register == imu.WHO_AM_I else 0

    def angles(self, t: float) -> tuple[float, float, float, float]:
        """Pitch, roll (deg) and their rates (deg/s) at t seconds."""
        t -= self.still_for
        if t <= 0:
            return 0.0, 0.0, 0.0, 0.0
        wp, wr = 2 * math.pi / 4.0, 2 * math.pi / 6.0  # 4 s nod, 6 s tilt
        pitch = self.pitch_amp * math.sin(wp * t)
        roll = self.roll_amp * math.sin(wr * t)
        pitch_rate = self.pitch_amp * wp * math.cos(wp * t)
        roll_rate = self.roll_amp * wr * math.cos(wr * t)
        return pitch, roll, pitch_rate, roll_rate

    def read_i2c_block_data(self, address: int, register: int, length: int) -> list[int]:
        pitch, roll, pitch_rate, roll_rate = self.angles(self.clock() - self.start)
        p, r = math.radians(pitch), math.radians(roll)
        # Gravity as the tilted sensor sees it (the inverse of imu.accel_tilt).
        ax = -math.sin(p)
        ay = math.cos(p) * math.sin(r)
        az = math.cos(p) * math.cos(r)
        raw = [
            round(ax * imu.ACCEL_LSB_PER_G),
            round(ay * imu.ACCEL_LSB_PER_G),
            round(az * imu.ACCEL_LSB_PER_G),
            round((25.0 - 36.53) * 340),  # 25 C
            round(roll_rate * imu.GYRO_LSB_PER_DPS),
            round(pitch_rate * imu.GYRO_LSB_PER_DPS),
            0,
        ]
        raw = [max(-32768, min(32767, v)) for v in raw]
        return list(struct.pack(">7h", *raw))[:length]


class TerminalScreen:
    """Fake OLED: draws each frame in the terminal, two pixel rows per text row."""

    def __init__(self, width: int = 128, height: int = 64, out=sys.stdout):
        self.width = width
        self.height = height
        self.mode = "1"
        self.out = out
        self.last_frame: str | None = None

    def frame_text(self, image) -> str:
        px = image.convert("1").load()
        chars = {(0, 0): " ", (1, 0): "▀", (0, 1): "▄", (1, 1): "█"}
        rows = []
        for y in range(0, self.height, 2):
            row = "".join(
                chars[(1 if px[x, y] else 0, 1 if px[x, y + 1] else 0)] for x in range(self.width)
            )
            rows.append("│" + row + "│")
        border = "─" * self.width
        return "\n".join(["┌" + border + "┐", *rows, "└" + border + "┘"])

    def display(self, image) -> None:
        self.last_frame = self.frame_text(image)
        # Move the cursor home and clear, so the frame redraws in place.
        self.out.write("\x1b[H\x1b[2J" + self.last_frame + "\n")
        self.out.flush()

    def clear(self) -> None:
        self.last_frame = None

"""Simulated clockwise gyro rate at the controller sampling interval."""

import math
import random
from dataclasses import dataclass
from statistics import fmean

from .controller import CONTROL_HZ


@dataclass(frozen=True)
class GyroSettings:
    bias: float = 0.
    noise: float = 0.
    seed: int = 0
    zero_ticks: int = 0

    def __post_init__(self):
        if not math.isfinite(self.bias) or not math.isfinite(self.noise) or self.noise < 0:
            raise ValueError('gyro bias must be finite and gyro noise finite and nonnegative')
        if not isinstance(self.seed, int) or self.seed < 0:
            raise ValueError('gyro seed must be a nonnegative integer')
        if not isinstance(self.zero_ticks, int) or not 0 <= self.zero_ticks <= 10 * CONTROL_HZ:
            raise ValueError(f'gyro zero ticks must be an integer in [0, {10 * CONTROL_HZ}]')


class SimGyro:
    def __init__(self, settings):
        self.settings = settings
        self.offset = 0.
        self._drive_noise = random.Random(f'gyro-drive:{settings.seed}')

    def _measure(self, before, after, rng):
        rate = -math.degrees(math.remainder(after - before, math.tau)) * CONTROL_HZ
        return rate + self.settings.bias + (rng.gauss(0, self.settings.noise) if self.settings.noise else 0.)

    def zero(self, heading, idle_step):
        if not self.settings.zero_ticks:
            return
        # Keep the driving noise sequence identical in paired trials.
        rng = random.Random(f'gyro-zero:{self.settings.seed}')
        before = heading()
        samples = []
        for _ in range(self.settings.zero_ticks):
            idle_step()
            after = heading()
            samples.append(self._measure(before, after, rng))
            before = after
        self.offset = fmean(samples)

    def rate(self, before, after):
        return self._measure(before, after, self._drive_noise) - self.offset

import math
import unittest

from line_sim.gyro import GyroSettings, SimGyro


class SimGyroTest(unittest.TestCase):
    def test_stationary_zero_preserves_paired_noise_and_signed_rate(self):
        raw = SimGyro(GyroSettings(bias=-3., noise=2., seed=13))
        zeroed = SimGyro(GyroSettings(bias=-3., noise=2., seed=13, zero_ticks=60))
        zeroed.zero(lambda: 0., lambda: None)
        self.assertAlmostEqual(zeroed.offset, -3., delta=.5)
        before, after = math.radians(-179), math.radians(179)
        for _ in range(10):
            self.assertAlmostEqual(raw.rate(before, after) - zeroed.rate(before, after), zeroed.offset)
        ideal = SimGyro(GyroSettings())
        self.assertAlmostEqual(ideal.rate(before, after), 60.)

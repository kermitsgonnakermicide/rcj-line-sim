import math
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace

from line_sim.__main__ import run
from line_sim.controller import CONTROL_HZ, GyroPivot
from line_sim.gyro import GyroSettings, SimGyro
from line_sim.skid import SkidPlant


class GyroPivotTest(unittest.TestCase):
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

    def test_shorter_clipped_tape_turn_recovers_planar_pacman(self):
        with TemporaryDirectory() as directory:
            result = run('pacman-12', SimpleNamespace(out=Path(directory), view=False, summary_only=True,
                         tilt=15., hfov=62.2, speed=.6, skid=True, controller='corner-gyro-arc-95'))
        self.assertEqual(result['status'], 'finished')

    def test_stationary_zero_recovers_planar_pacman_with_gyro_bias(self):
        with TemporaryDirectory() as directory:
            result = run('pacman-12', SimpleNamespace(out=Path(directory), view=False, summary_only=True,
                         tilt=15., hfov=62.2, speed=.6, skid=True, controller='corner-gyro-arc-95',
                         gyro_bias=3., gyro_noise=2., gyro_seed=13, gyro_zero_ticks=60))
        self.assertEqual(result['status'], 'finished')

    def test_square_with_moving_approach_on_planar_plant(self):
        with TemporaryDirectory() as directory:
            result = run('square-right', SimpleNamespace(out=Path(directory), view=False, summary_only=True,
                         tilt=15., hfov=62.2, speed=.6, skid=True, controller='corner-gyro-edge'))
        self.assertEqual(result['status'], 'finished')
        self.assertIsNone(result['pivots'][0]['fault'])

    def test_reaches_both_signed_targets_on_planar_plant(self):
        for target in (-120, 90):
            with self.subTest(target=target):
                plant, turn = SkidPlant(), GyroPivot(target)
                rate = 0.
                while (wheels := turn.update(rate)) is not None:
                    before = plant.pose()[2]
                    plant.step(*wheels, dt=1/CONTROL_HZ)
                    rate = -math.degrees(plant.pose()[2] - before) * CONTROL_HZ
                for _ in range(CONTROL_HZ):
                    plant.step(0, 0, dt=1/CONTROL_HZ)
                self.assertAlmostEqual(-math.degrees(plant.pose()[2]), target, delta=1.5)

    def test_zero_yaw_times_out_and_missing_gyro_fails(self):
        turn = GyroPivot(90)
        for _ in range(4*CONTROL_HZ):
            self.assertEqual(turn.update(0.), (-128, 128))
        with self.assertRaisesRegex(ValueError, 'pivot timeout'):
            turn.update(0.)
        with self.assertRaisesRegex(ValueError, 'gyro unavailable'):
            GyroPivot(90).update(None)

import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace

import numpy as np

from line_sim import controller
from line_sim.__main__ import run
from line_sim.plugin import load_controller


class ContourFollowerTest(unittest.TestCase):
    def test_moves_toward_tape_with_proportional_differential(self):
        nav = controller.create_controller(None, .5)

        def wheels(col):
            frame = np.full((60, 100, 3), 245, np.uint8)
            frame[:, col:col + 10] = 25
            return nav.update(frame, 0)

        self.assertEqual(wheels(45), (127.5, 127.5))
        right, left = wheels(55)
        self.assertGreater(left, right)
        self.assertEqual(wheels(35), (left, right))
        far_right, far_left = wheels(65)
        self.assertAlmostEqual(far_left - far_right, 2 * (left - right))

    def test_plugin_ignores_specks_and_clears_target_on_line_loss(self):
        nav = load_controller(Path(controller.__file__), None, 1.)
        frame = np.full((60, 100, 3), 245, np.uint8)
        frame[:25, :40] = 0  # Outside the region used for steering.
        frame[30:, 90:] = 25
        frame[-2:, :2] = 0
        right, left = nav.update(frame, 0)
        self.assertEqual(nav.target, (94.5, 44.5))
        self.assertTrue(0 <= right < left <= 255)
        frame[30:, 90:] = 245
        self.assertEqual(nav.update(frame, 1), (0., 0.))
        self.assertIsNone(nav.target)

    def test_follows_simple_courses_in_closed_loop(self):
        with TemporaryDirectory() as directory:
            args = SimpleNamespace(out=Path(directory), view=False, summary_only=True,
                                   tilt=15., hfov=62.2, speed=.6)
            for name in ('offset-straight', 'slalom'):
                with self.subTest(course=name):
                    result = run(name, args)
                    self.assertEqual(result['status'], 'finished', result)
                    self.assertEqual(result['progress_pct'], 100)

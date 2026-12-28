import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace

import cv2
import numpy as np

from line_sim import controller
from line_sim.__main__ import run
from line_sim.courses import course, endurance
from line_sim.engine import Camera, ideal_drive
from line_sim.plugin import load_controller


class ContourFollowerTest(unittest.TestCase):
    def test_green_squares_share_two_full_edges_with_tape(self):
        counts = {'green-left': 1, 'green-right': 1, 'green-skips': 3, 'endurance': 5,
                  'legacy-competition-ring': 9, 'legacy-competition-broken': 9}
        for name, count in counts.items():
            with self.subTest(course=name):
                floor = course(name)[0]
                green = cv2.inRange(floor, (0, 100, 0), (80, 255, 80))
                contours, _ = cv2.findContours(green, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
                self.assertEqual(len(contours), count)
                for contour in contours:
                    x, y, w, h = cv2.boundingRect(contour)
                    self.assertEqual((w, h), (25, 25))
                    self.assertTrue(green[y:y+h, x:x+w].all())
                    border = floor[y-1:y+h+1, x-1:x+w+1]
                    for axis in (border, border.swapaxes(0, 1)):
                        self.assertTrue(any((axis[i, 1:-1] < 80).all() for i in (0, -1)), (x, y))

    def test_camera_turns_onto_mirrored_legacy_exits(self):
        camera = Camera(15., hfov=62.2)
        for name, x, sign in [('legacy-competition-ring', 225., 1),
                              ('legacy-competition-broken', 164.9, -1)]:
            with self.subTest(course=name):
                floor = course(name)[0]
                nav = controller.create_controller(camera, .6)
                with ideal_drive((x, 206.), 1., True) as (pose, step):
                    for tick in range(50):
                        step(*nav.update(camera.frame(floor, pose()), tick))
                    end_x, end_y, heading = pose()
                self.assertGreater(sign * (end_x - x), 12)
                self.assertAlmostEqual(end_y, 195., delta=.2)
                self.assertAlmostEqual(heading, -sign * np.pi/2, delta=.05)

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

    def test_plugin_retraces_after_double_green(self):
        floor, *_ = endurance()
        camera = Camera(15., hfov=62.2)
        nav = load_controller(Path(controller.__file__), camera, .6)
        with ideal_drive((230., 46.), 1., True) as (pose, step):
            for tick in range(60):
                frame = camera.frame(floor, pose())
                step(*nav.update(frame, tick))
                if nav.junction is not None:
                    self.assertTrue(nav.green.any())
                    self.assertEqual(nav.junction_turn, 'u_turn')
            x, y, heading = pose()
        self.assertEqual([event['choice'] for event in nav.decisions], ['u_turn'])
        self.assertAlmostEqual(x, 230., delta=.2)
        self.assertGreater(y, 46.)
        self.assertAlmostEqual(abs(heading), np.pi, delta=.05)
        self.assertIsNotNone(nav.target)

    def test_follows_simple_courses_in_closed_loop(self):
        with TemporaryDirectory() as directory:
            args = SimpleNamespace(out=Path(directory), view=False, summary_only=True,
                                   tilt=15., hfov=62.2, speed=.6)
            courses = {'offset-straight': [], 'slalom': [], 'green-left': ['left'],
                       'green-right': ['right'], 'green-skips': ['right']}
            for name, choices in courses.items():
                with self.subTest(course=name):
                    result = run(name, args)
                    self.assertEqual(result['status'], 'finished', result)
                    self.assertEqual(result['progress_pct'], 100)
                    self.assertEqual([event['choice'] for event in result['decisions']], choices)

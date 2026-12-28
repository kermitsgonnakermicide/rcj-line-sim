import math
import unittest

import cv2
import numpy as np

from _rcj_core import Route
from line_sim.engine import Camera, ideal_drive
from line_sim.skid import SkidPlant


class NativeCoreTests(unittest.TestCase):
    def test_projection_matches_reference_including_border(self):
        camera = Camera(15, hfov=62.2)
        floor = np.random.default_rng(3).integers(0, 256, (140, 200, 3), dtype=np.uint8)
        for pose in [(10., 10., .4), (1., 8., -.1)]:
            x, y, a = pose
            s, c = math.sin(a), math.cos(a)
            expected = cv2.remap(floor, 10*(x - s*camera.ahead + c*camera.side),
                                 10*(y - c*camera.ahead - s*camera.side), cv2.INTER_LINEAR,
                                 borderValue=(245, 245, 245))
            np.testing.assert_array_equal(camera.frame(floor, pose), expected)

    def test_skid_matches_reference_trajectory(self):
        plant = SkidPlant((5., 8., .2))
        for wheels in [(155, -36), (210, 75), (90, 30)] * 10:
            plant.step(*wheels)
        np.testing.assert_allclose(plant.pose(), (.06481794984, -3.251208969, .60638974955), atol=1e-8)

    def test_reverse_clamp_precedes_steering_gain(self):
        with ideal_drive((0., 0.), 0., False) as (pose, step):
            step(255, -255)
            np.testing.assert_allclose(pose(), (0., -2/3, 0.))

    def test_route_stays_on_first_pass_at_crossing(self):
        points = np.array([(i, 0.) for i in range(15)] + [(0., 1.)])
        route = Route(points)
        self.assertEqual(route.locate(0., 1.), (0, 1.))
        self.assertEqual(route.locate(9., 0.), (9, 0.))
        self.assertEqual(route.locate(0., 1.), (15, 0.))

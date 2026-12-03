import unittest

from line_sim.controller import Controller
from line_sim.corners import CornerFit
from line_sim.engine import Camera
from line_sim.stress import stress_course
from line_sim.tiles import compile_course, generate_course


class ArcFitTest(unittest.TestCase):
    def test_arc_veto_applies_when_the_steering_prior_agrees(self):
        camera = Camera(15, hfov=62.2)
        controller = Controller(camera, .8, 'corner-gyro-arc')
        controller.steering = .7
        arc, *_ = stress_course('circle-6')
        zigzag, *_ = stress_course('zigzag-120')
        arc_mask = camera.frame(arc, (91.1898, 102.4265, 5.82046)).max(axis=2) < 86
        zigzag_mask = camera.frame(zigzag, (90.0691, 111.4192, 6.21283)).max(axis=2) < 86
        self.assertIsNone(controller.corner(arc_mask, 53))
        self.assertIsNotNone(controller.corner(zigzag_mask, 43))

    def test_tight_arc_is_not_a_zigzag_reversal(self):
        camera = Camera(15, hfov=62.2)
        fit = CornerFit(camera)
        arc, *_ = stress_course('circle-6')
        zigzag = compile_course(generate_course(2)).floor
        # Frozen camera poses from the first false and missed corner in the development traces.
        arc_mask = camera.frame(arc, (90.4367, 104.6164, 6.03718)).max(axis=2) < 86
        zigzag_mask = camera.frame(zigzag, (46.91, 293.2409, 5.71935)).max(axis=2) < 86
        self.assertIsNone(fit.detect(arc_mask, 0., tight_arcs=True))
        self.assertLess(fit.detect(zigzag_mask, 0., tight_arcs=True)[2], -80.)
        pacman, *_ = stress_course('pacman-12')
        mouth = camera.frame(pacman, (72.1625, 115.982, 4.24027)).max(axis=2) < 86
        self.assertIsNone(fit.detect(mouth, 0., tight_arcs=True, distinct_arms=True))
        self.assertLess(fit.detect(zigzag_mask, 0., tight_arcs=True, distinct_arms=True)[2], -80.)

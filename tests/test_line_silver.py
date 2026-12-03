import unittest
from importlib.util import find_spec

import numpy as np

from line_sim.courses import course
from line_sim.silver import SILVER_COURSE
from line_sim.silver_benchmark import stationary_check, trial


class SaturationBox:
    def predict(self, frame, threshold):
        y, x = np.nonzero(frame.min(axis=2) >= 240)
        return [(x.min(), y.min(), x.max()+1, y.max()+1, .95)] if len(x) else []


@unittest.skipUnless(find_spec('robot') and find_spec('line_vision'), 'optional robot integration not installed')
class SilverPipelineTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.floor, *_ = course(SILVER_COURSE)

    def test_pixel_proposal_controls_light_check(self):
        foil = trial(SaturationBox(), self.floor, 'flat', 0, 15, 0)
        glare = trial(SaturationBox(), self.floor, 'room-glare', 0, 15, 0)
        self.assertEqual(foil['stage'], 'confirmed', foil)
        self.assertEqual(glare['stage'], 'light check rejected', glare)

    def test_stationary_check_waits_through_stale_lit_frame(self):
        foil = stationary_check(SaturationBox(), self.floor, 'flat')
        self.assertTrue(foil['confirmed'], foil)

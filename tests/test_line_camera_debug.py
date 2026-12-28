import unittest
from argparse import Namespace
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import cv2
import numpy as np

from line_sim import camera_debug
from line_sim.__main__ import run
from line_sim.camera_debug import MARKER, ROUTE, TAPE, ArenaLighting, overlay


class CameraOverlayTest(unittest.TestCase):
    def test_warm_lighting_scales_bgr_channels_and_clips_highlights(self):
        raw = np.array([[[100, 100, 100], [0, 0, 255]]], np.uint8)
        lit = ArenaLighting('warm', 0).apply(raw, None, None)
        np.testing.assert_array_equal(lit, [[[47, 76, 113], [0, 0, 255]]])

    def test_large_overlay_draws_text_after_scaling(self):
        raw = np.full((120, 160, 3), 245, np.uint8)
        enlarged = overlay(raw, None, None, 0, 0, scale=4)
        pixelated = cv2.resize(overlay(raw, None, None, 0, 0), (640, 480), interpolation=cv2.INTER_NEAREST)
        self.assertEqual(enlarged.shape, (480, 640, 3))
        self.assertFalse(np.array_equal(enlarged[:132], pixelated[:132]))
        np.testing.assert_array_equal(enlarged[132:], pixelated[132:])

    def test_shadow_is_fixed_to_seeded_floor_coordinates(self):
        raw = np.full((50, 60, 3), 245, np.uint8)
        y, x = np.indices(raw.shape[:2], dtype=np.float32) / 2
        shadow = ArenaLighting('shadow', 25)
        lit = shadow.apply(raw, x, y)
        np.testing.assert_array_equal(lit, ArenaLighting('shadow', 25).apply(raw, x, y))
        self.assertGreater(lit.max(), lit.min())
        self.assertFalse(np.array_equal(lit, shadow.apply(raw, x, y + 15)))

    def test_terminal_frame_shows_route_exit(self):
        floor = np.full((160, 160, 3), 245, np.uint8)
        route = np.array([(8., y) for y in range(15, 0, -1)] + [(8., 1.)] * 10)
        with (TemporaryDirectory() as directory,
              patch('line_sim.__main__.course', return_value=(floor, route, (1., 15.), [])),
              patch.object(camera_debug, '_label', wraps=camera_debug._label) as label):
            args = Namespace(out=Path(directory), view=False, summary_only=True,
                             tilt=15., hfov=62.2, speed=.6, ideal=True)
            frames = []
            result = run('route-exit', args, on_tick=frames.append)
        self.assertEqual(result['status'], 'left route')
        frame, = frames
        self.assertEqual((frame.tick, frame.wheels), (0, (0, 0)))
        self.assertEqual(label.call_args_list[0].args[1], 'LEFT ROUTE')

    def test_outlines_keep_tape_interior_and_raw_frame(self):
        raw = np.full((80, 100, 3), 245, np.uint8)
        raw[10:, 45:55] = 0
        raw[55:66, 25:36] = (0, 130, 0)
        original = raw.copy()
        debug = overlay(raw, raw.max(axis=2) < 80, cv2.inRange(raw, (0, 90, 0), (95, 255, 95)),
                        80, 80, (50, 20))
        np.testing.assert_array_equal(raw, original)
        np.testing.assert_array_equal(debug[42, 47], (0, 0, 0))
        np.testing.assert_array_equal(debug[55, 28], MARKER)
        np.testing.assert_array_equal(debug[60, 30], raw[60, 30])
        np.testing.assert_allclose(debug[42, 45], TAPE, atol=30)

    def test_junction_overlay_draws_plugin_choice(self):
        raw = np.full((100, 160, 3), 245, np.uint8)
        with patch.object(camera_debug, '_label', wraps=camera_debug._label) as label:
            debug = overlay(raw, None, None, 0, 0, junction=(78, 46), turn='left')
        self.assertEqual([call.args[1] for call in label.call_args_list],
                         ['INTERSECTION_GREEN', 'JCT: 78, 46 px', 'TURN: LEFT'])
        self.assertGreater((debug[46, :78] == ROUTE).all(axis=1).sum(), 30)

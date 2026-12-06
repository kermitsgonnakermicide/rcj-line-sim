import unittest
from argparse import Namespace
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import cv2
import numpy as np

from line_sim.__main__ import run
from line_sim import camera_debug
from line_sim.camera_debug import INCOMING, LIGHTING, MARKER, RED, ROUTE, ArenaLighting, overlay
from line_sim.contours import marked_crossing
from line_sim.controller import adaptive_masks
from line_sim.tiles import compile_course


class CameraOverlayTest(unittest.TestCase):
    def test_large_overlay_draws_text_after_scaling(self):
        raw = np.full((120, 160, 3), 245, np.uint8)
        enlarged = overlay(raw, None, None, 0, 0, scale=4)
        pixelated = cv2.resize(overlay(raw, None, None, 0, 0), (640, 480),
                               interpolation=cv2.INTER_NEAREST)
        self.assertEqual(enlarged.shape, (480, 640, 3))
        self.assertFalse(np.array_equal(enlarged[:132], pixelated[:132]))
        np.testing.assert_array_equal(enlarged[132:], pixelated[132:])

    def test_saturated_floor_exposes_washed_out_tape(self):
        frame = np.full((120, 160, 3), 255, np.uint8)
        frame[:, 70:90] = 190
        dark, _, _ = adaptive_masks(frame, recover_glare=True)
        self.assertTrue(dark[:, 70:90].all())
        self.assertFalse(dark[:, :70].any())
        frame[frame == 255] = 245
        dark, _, _ = adaptive_masks(frame, recover_glare=True)
        self.assertFalse(dark.any())

    def test_wide_washed_out_band_recovers_only_with_sparse_near_tape(self):
        frame = np.full((120, 160, 3), 255, np.uint8)
        frame[10:75, 40:120] = 160
        dark, _, _ = adaptive_masks(frame, recover_glare=True)
        self.assertTrue(dark[10:75, 40:120].all())
        self.assertFalse(dark[:, :40].any())

        frame[-24:, 50:110] = 24
        dark, _, _ = adaptive_masks(frame, recover_glare=True)
        self.assertTrue(dark[-24:, 50:110].all())
        self.assertFalse(dark[25:60, 45:115].any())

    def test_partially_clipped_white_floor_recovers_solid_tape(self):
        frame = np.full((120, 160, 3), (244, 245, 255), np.uint8)
        frame[30:, 55:110] = 145
        frame[55:, 20:23] = 160
        dark, _, _ = adaptive_masks(frame, recover_glare=True)
        self.assertTrue(dark[35:, 55:110].all())

        frame[30:, 55:110] = (244, 245, 255)
        dark, _, _ = adaptive_masks(frame, recover_glare=True)
        self.assertFalse(dark.any())

    def test_clipped_marked_crossing_waits_for_turn_to_enter_view(self):
        dark = np.zeros((120, 160), bool)
        dark[:16] = True
        dark[16:, 70:90] = True
        green = np.zeros(dark.shape, np.uint8)
        green[25:40, 40:55] = 255
        self.assertIsNone(marked_crossing(dark, green, defer_clipped=True))

        dark[:5] = False
        row, turn = marked_crossing(dark, green, defer_clipped=True)
        self.assertEqual(row, 10)
        self.assertEqual(turn, 'left')

    def test_white_balance_when_roundabout_fills_the_camera(self):
        frame = np.full((120, 160, 3), (12, 18, 27), np.uint8)
        frame[45:54] = (115, 186, 255)
        frame[55:100, 22:125] = (15, 129, 36)
        dark, green, red = adaptive_masks(frame)
        self.assertTrue(green[60:95, 25:120].all())
        self.assertFalse(dark[45:54].any())
        self.assertFalse(red.any())

    def test_adaptive_controller_holds_at_dim_red_goal(self):
        cells = [{'cell': (0, row)} for row in (2, 1, 0)]
        course = compile_course({'version': 1, 'size': [1, 3], 'route': cells,
                                 'tiles': [dict(cell, tile=tile) for cell, tile in
                                           zip(cells, ('start', 'straight', 'goal'))]})
        with TemporaryDirectory() as directory:
            args = Namespace(out=Path(directory), view=False, summary_only=True, ideal=True,
                             tilt=15., hfov=62.2, speed=.6, lighting='dim', controller='lighting-adaptive')
            result = run('dim-goal', args, course)
        self.assertEqual(result['status'], 'finished', result)
        self.assertGreaterEqual(result['goal_hold_s'], 5)

    def test_adaptive_masks_under_arena_lighting(self):
        raw = np.full((120, 160, 3), 245, np.uint8)
        raw[30:, 73:88] = 24
        raw[75:91, 50:67] = (32, 170, 32)
        raw[30:40] = (20, 25, 205)
        y, x = np.indices(raw.shape[:2], dtype=np.float32) / 12
        for profile in LIGHTING:
            with self.subTest(profile=profile):
                frame = ArenaLighting(profile, 1).apply(raw, x, y)
                dark, green, red = adaptive_masks(frame)
                self.assertTrue(dark[50:, 75:85].all())
                self.assertTrue(green[76:90, 51:66].all())
                self.assertTrue(red[31:39].all())
                self.assertFalse(dark[:, :30].any())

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
        with TemporaryDirectory() as directory, patch('line_sim.__main__.course',
                                                       return_value=(floor, route, (1., 15.), [])), \
                patch.object(camera_debug, '_label', wraps=camera_debug._label) as label:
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
        debug = overlay(raw, raw.max(axis=2) < 86, cv2.inRange(raw, (0, 90, 0), (95, 255, 95)),
                        80, 80, (50, 20))
        np.testing.assert_array_equal(raw, original)
        np.testing.assert_array_equal(debug[42, 47], (0, 0, 0))
        np.testing.assert_array_equal(debug[55, 28], MARKER)
        np.testing.assert_array_equal(debug[60, 30], raw[60, 30])
        np.testing.assert_allclose(debug[42, 45], INCOMING, atol=30)

    def test_junction_labels_use_marker_sides_and_controller_choice(self):
        raw = np.full((100, 160, 3), 245, np.uint8)
        raw[43:50] = 0
        raw[50:, 72:84] = 0
        raw[60:71, 50:61] = raw[60:71, 96:107] = (0, 130, 0)
        dark = raw.max(axis=2) < 86
        green = cv2.inRange(raw, (0, 90, 0), (95, 255, 95))
        with patch.object(camera_debug, '_label', wraps=camera_debug._label) as label:
            overlay(raw, dark, green, 0, 0, junction=(78, 46), turn='left')
            self.assertCountEqual([(call.args[1], call.args[3]) for call in label.call_args_list], [
                ('L', MARKER), ('R', MARKER), ('INTERSECTION_GREEN', RED),
                ('JCT: 78, 46 px', RED), ('TURN: LEFT', RED),
            ])
            label.reset_mock()
            overlay(raw, dark, green, 0, 0, junction=(78, 46))
            self.assertCountEqual([(call.args[1], call.args[3]) for call in label.call_args_list], [
                ('L', MARKER), ('R', MARKER), ('INTERSECTION', RED), ('JCT: 78, 46 px', RED), ('L:+0  R:+0', RED),
            ])
            label.reset_mock()
            overlay(raw, dark, green, 80, 70)
            self.assertEqual([call.args[1] for call in label.call_args_list],
                             ['NO TARGET', 'TARGET: --', 'L:+70  R:+80'])
            label.reset_mock()
            overlay(raw, dark, green, 80, 70, target=(75, 46))
            self.assertEqual([call.args[1] for call in label.call_args_list],
                             ['LINE TRACKING', 'AIM: 75, 46 px', 'L:+70  R:+80'])

    def test_run_records_chosen_green_exit(self):
        with TemporaryDirectory() as directory:
            args = Namespace(out=Path(directory), view=False, summary_only=True,
                             tilt=15., hfov=62.2, speed=.6, ideal=True)
            for side, direction in (('left', -1), ('right', 1)):
                with self.subTest(side=side):
                    turns = []

                    def capture(frame):
                        # A chosen exit has a long horizontal green arrow. A marker box does not.
                        matching = (frame.overlay == ROUTE).all(axis=2)
                        if matching.sum(axis=1).max() > 30:
                            turns.append(np.where(matching[matching.sum(axis=1).argmax()])[0])

                    run(f'green-{side}', args, on_tick=capture)
                    self.assertTrue(turns)
                    self.assertGreater(direction * (turns[0].mean() - 80), 10)

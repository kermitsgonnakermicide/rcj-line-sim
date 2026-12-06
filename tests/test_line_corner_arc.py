import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import patch

import numpy as np

from line_sim.__main__ import run
from line_sim.controller import Controller
from line_sim.competition import legacy_competition_course
from line_sim.corners import CornerFit
from line_sim.engine import Camera
from line_sim.stress import stress_course
from line_sim.tiles import compile_course, generate_course


class ArcFitTest(unittest.TestCase):
    def test_skid_accepts_sharp_fold_after_two_agreeing_frames(self):
        controller = Controller(Camera(15), .6, 'lighting-skid-gyro')
        fits = [(0., 6., 120.), (0., 6., -120.), (.1, 5.8, -115.)]
        with patch.object(controller.fit, 'detect', side_effect=fits):
            self.assertIsNone(controller.corner(None, 31))
            self.assertIsNone(controller.corner(None, 32))
            self.assertEqual(controller.corner(None, 33), fits[-1])

    def test_skid_follows_clipped_stem_when_reversal_fit_faces_empty_edge(self):
        controller = Controller(Camera(15), .6, 'lighting-skid-gyro')
        dark = np.zeros((120, 160), bool)
        dark[35:, :60] = True
        with patch.object(controller.fit, 'detect', return_value=(0., 6., 130.)):
            self.assertIsNone(controller.corner(dark, 31))
            self.assertIsNone(controller.corner(dark, 32))
            dark[35:55, -12:] = True
            self.assertIsNone(controller.corner(dark, 33))
            self.assertEqual(controller.corner(dark, 34), (0., 6., 130.))

    def test_skid_recovers_a_recent_clipped_bend_but_drives_across_a_gap(self):
        controller = Controller(Camera(15), .6, 'lighting-skid-gyro')
        dark = np.zeros((120, 160), bool)
        dark[65:, :90] = True
        self.assertEqual(controller.skid_follow(dark, 20, (95, 95)), (95, 95))
        dark[:] = False
        controller.follower.lost = 1
        right, left = controller.skid_follow(dark, 24, (95, 95))
        self.assertGreater(right, 0)
        self.assertLess(left, 0)
        self.assertEqual(controller.skid_follow(dark, 28, (95, 95)), (95, 95))

    def test_sharp_fold_controller_finishes_zigzag_tile(self):
        cells = [{'cell': (0, row)} for row in (2, 1, 0)]
        course = compile_course({'version': 1, 'size': [1, 3], 'route': cells,
                                 'tiles': [dict(cell, tile=tile) for cell, tile in
                                           zip(cells, ('start', 'zigzag', 'goal'))]})
        with TemporaryDirectory() as directory:
            args = SimpleNamespace(out=Path(directory), ideal=True, view=False, summary_only=True,
                                   speed=.6, tilt=15., hfov=62.2, controller='sharp-fold')
            result = run('zigzag', args, course)
        self.assertEqual(result['status'], 'finished', result)

    def test_glare_does_not_hide_alternating_zigzag_arms(self):
        cells = [{'cell': (0, row)} for row in (3, 2, 1, 0)]
        for mirror in (False, True):
            course = compile_course({'version': 1, 'size': [1, 4], 'route': cells,
                                     'tiles': [dict(cell, tile=tile, mirror=mirror) for cell, tile in
                                               zip(cells, ('start', 'zigzag', 'zigzag', 'goal'))]})
            for skid, variant in ((False, 'lighting-sharp-fold'), (True, 'lighting-skid-gyro')):
                with self.subTest(skid=skid, mirror=mirror), TemporaryDirectory() as directory:
                    args = SimpleNamespace(out=Path(directory), ideal=not skid, skid=skid, view=False,
                                           summary_only=True, speed=.6, tilt=15., hfov=62.2,
                                           controller=variant, lighting='glare', seed=0)
                    result = run('glare-zigzag', args, course)
                    self.assertEqual(result['status'], 'finished', result)
                    self.assertGreaterEqual(result['goal_hold_s'], 5.)
                    self.assertEqual([np.sign(fold['angle_deg']) for fold in result['folds']],
                                     [1, -1, 1, -1] if mirror else [-1, 1, -1, 1])

    def test_opposite_elbows_in_marked_pac_man(self):
        cells = [(1, 3), (1, 2), (1, 1), (0, 1)]
        course = compile_course({'version': 1, 'size': [2, 4], 'tape_cm': 1.87,
                                 'tiles': [{'cell': cells[0], 'tile': 'start'},
                                           {'cell': cells[1], 'tile': 'straight'},
                                           {'cell': cells[2], 'tile': 'pac-man', 'mirror': True},
                                           {'cell': cells[3], 'tile': 'goal', 'turns': 3}],
                                 'route': [{'cell': cell, 'track': track} for cell, track in (
                                     (cells[0], 'main'), (cells[1], 'main'), (cells[2], 'south'),
                                     (cells[2], 'long'), (cells[2], 'east'), (cells[3], 'main'))]})
        for variant, skid, lighting in (('baseline', False, 'nominal'), ('lighting-skid-gyro', True, 'dim')):
            with self.subTest(variant=variant), TemporaryDirectory() as directory:
                args = SimpleNamespace(out=Path(directory), ideal=not skid, skid=skid, view=False, summary_only=True,
                                       speed=.6, tilt=15., hfov=62.2, controller=variant, lighting=lighting)
                result = run('pac-man', args, course)
                self.assertEqual(result['status'], 'finished', result)

    def test_skid_tape_gap_keeps_straight_drive(self):
        camera = Camera(15, hfov=62.2)
        floor, *_ = legacy_competition_course('legacy-competition-ring')
        frame = camera.frame(floor, (44.9902, 251.8392, -.01065))
        for variant in ('baseline', 'corner-gyro-arc-95'):
            with self.subTest(variant=variant):
                controller = Controller(camera, .6, variant)
                right, left = controller.update(frame, 274, 0.)
                self.assertGreater(min(right, left), 0)
                self.assertLess(abs(right - left), 15)
                self.assertIsNotNone(controller.target)

    def test_skid_crosses_straight_gap_in_shadow(self):
        route = [{'cell': [1, row]} for row in (10, 9, 8)]
        course = compile_course({'version': 1, 'size': [5, 11], 'route': route,
                                 'tape_cm': 1.9456136587207769, 'start_pose': [44.60810332960527, 324., .29864125059044255],
                                 'tiles': [dict(cell, tile=tile) for cell, tile in zip(route, ('start', 'gap', 'goal'))]})
        with TemporaryDirectory() as directory:
            args = SimpleNamespace(out=Path(directory), view=False, summary_only=True, skid=True,
                                   speed=.6, tilt=15., hfov=62.2, controller='lighting-skid-gyro',
                                   lighting='shadow', seed=2630538786)
            result = run('gap', args, course)
        self.assertEqual(result['status'], 'finished', result)

    def test_skid_recovers_toward_a_visible_clipped_bend(self):
        controller = Controller(Camera(15), .6, 'lighting-skid-gyro')
        controller.steering = .8
        dark = np.zeros((120, 160), dtype=bool)
        dark[40:80, 145:] = True
        dark[80:, 103:113] = True
        self.assertTrue(controller.edge_recovery(dark, 108))
        dark[:, -1] = False
        self.assertFalse(controller.edge_recovery(dark, 108))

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

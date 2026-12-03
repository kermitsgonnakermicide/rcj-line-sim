import copy
import unittest
from unittest.mock import Mock

import numpy as np

from line_sim.benchmark import case_for
from line_sim.controller import Controller
from line_sim.engine import Camera
from line_sim.tiles import (
    CourseValidationError, compile_course, generate_course, generate_verified_course, validate_course,
)


def branch_course():
    def at(x, y, **fields):
        return {'cell': [x, y], **fields}

    return {
        'version': 1, 'size': [3, 3],
        'tiles': [at(1, 2, tile='start'), at(1, 1, tile='green-right', mirror=True),
                  at(0, 1, tile='goal', turns=3), at(2, 1, tile='cap', turns=1),
                  at(1, 0, tile='cap')],
        'route': [at(1, 2), at(1, 1, track='s'), at(1, 1, track='e', reverse=True), at(0, 1)],
    }


class TileTests(unittest.TestCase):
    def test_mirrored_branch_paints_marker_and_traverses_distinct_arms(self):
        course = compile_course(branch_course())
        self.assertEqual(course.stations[1][1], (1, 1))
        np.testing.assert_allclose(course.route[-1], [15., 45.])
        self.assertTupleEqual(tuple(course.floor[473, 427]), (32, 170, 32))

    def test_reject_dangling_ports_and_bad_route_independently(self):
        doc = branch_course()
        bad = copy.deepcopy(doc)
        bad['tiles'].pop()
        with self.assertRaisesRegex(ValueError, 'unmatched tape port'):
            compile_course(bad)
        doc['route'][2]['reverse'] = False
        with self.assertRaisesRegex(ValueError, 'route discontinuity'):
            compile_course(doc)

    def test_custom_track_gap_and_rectangular_tile_scale(self):
        doc = generate_course(2)
        doc['tile_cm'] = [22, 40]
        doc['custom_tiles'] = {'test-start': {'tracks': {'main': {'points': [[.5,.8],[.5,0]],
                                                                 'gaps': [[.25,.5]]}}}}
        doc['tiles'][0]['tile'] = 'test-start'
        course = compile_course(doc)
        x, y, heading = course.start
        self.assertEqual(y, 432)
        self.assertAlmostEqual(heading, 0.)
        self.assertEqual(course.floor[4200, round(x*10), 0], 245)
        self.assertEqual(course.floor[4300, round(x*10), 0], 24)

    def test_seeds_produce_repeatable_but_distinct_documents(self):
        clean, exploratory = case_for(6, 'clean'), case_for(6, 'exploratory')
        self.assertEqual(exploratory, case_for(6, 'exploratory'))
        self.assertEqual(clean['course']['tiles'], exploratory['course']['tiles'])
        self.assertNotEqual(clean['course']['tiles'], case_for(7, 'clean')['course']['tiles'])

    def test_route_metadata_does_not_change_rendering(self):
        doc = branch_course()
        first = compile_course(doc)
        doc['route'][2:2] = [{'cell': [1, 1], 'track': 'w', 'reverse': True},
                             {'cell': [1, 1], 'track': 'w'}]
        second = compile_course(doc)
        np.testing.assert_array_equal(first.floor, second.floor)
        self.assertGreater(len(second.route), len(first.route))

    def test_roundabout_variants_have_connected_ports_and_distinct_tape(self):
        outputs = {}
        for tile in ('roundabout', 'broken-roundabout', 'pac-man'):
            doc = {'version': 1, 'size': [2, 2],
                   'tiles': [{'cell': [0, 1], 'tile': 'start'}, {'cell': [0, 0], 'tile': tile},
                             {'cell': [1, 0], 'tile': 'goal', 'turns': 1}],
                   'route': [{'cell': [0, 1]}, *({'cell': [0, 0], 'track': t} for t in ('south', 'long', 'east')),
                             {'cell': [1, 0]}]}
            outputs[tile] = compile_course(doc).floor
        self.assertLess(outputs['roundabout'][150, 50, 0], 50)  # west side of the outer ring
        self.assertLess(outputs['pac-man'][150, 150, 0], 50)  # center of the V mouth
        self.assertGreater(outputs['roundabout'][150, 150, 0], 200)
        self.assertLess(outputs['roundabout'][221, 221, 0], outputs['broken-roundabout'][221, 221, 0])


class CornerPersistenceTests(unittest.TestCase):
    def test_steering_override_needs_consecutive_agreeing_fits(self):
        controller = Controller(Camera(15), .6, 'corner-persistence')
        controller.steering = .5
        controller.fit.detect = Mock(side_effect=[None, (1, 7, -95), None, (1, 6, -100),
                                                   None, (1, 7, -95), None, (1, 6, -100)])
        frame = np.zeros((120, 160), dtype=bool)
        self.assertIsNone(controller.corner(frame, 10))
        self.assertIsNone(controller.corner(frame, 12))
        self.assertIsNone(controller.corner(frame, 20))
        self.assertEqual(controller.corner(frame, 21), (1, 6, -100))


class VerifiedCourseTests(unittest.TestCase):
    def test_legacy_documents_pass_without_rendering(self):
        with unittest.mock.patch('line_sim.tiles.paint_track', side_effect=AssertionError('rendered')):
            for seed in (*range(16), *range(1000, 1032)):
                with self.subTest(seed=seed):
                    doc = generate_verified_course(seed)
                    self.assertEqual(doc, generate_course(seed))
                    self.assertTrue(validate_course(doc).passes_checked_rules)
        self.assertEqual(generate_verified_course(2, {}), generate_course(2))

    def test_custom_tiles_replace_matching_slots_deterministically(self):
        custom = {'my-straight': {'tracks': {'main': {'points': [[0, .5], [1, .5]]}}},
                  'my-goal': {'tracks': {'main': {'points': [[.5, 1], [.5, .5]]}}}}
        doc = generate_verified_course(2, custom)
        self.assertEqual(doc, generate_verified_course(2, dict(reversed(list(custom.items())))))
        self.assertEqual([t['cell'] for t in doc['tiles']], [t['cell'] for t in generate_course(2)['tiles']])
        self.assertIn('my-straight', {t['tile'] for t in doc['tiles']})
        self.assertNotIn('my-goal', {t['tile'] for t in doc['tiles']})
        custom['my-straight']['tracks']['main']['points'][0][0] = None
        self.assertTrue(validate_course(doc).geometry_valid)
        compile_course(doc)

    def test_invalid_unused_custom_definition_has_report(self):
        for custom in ([], {'straight': {}}, {'empty': {'tracks': {}}},
                       {'bad-edge': {'tracks': {'main': {'points': [[.5, 1], [1, .5], [.5, 0]]}}}},
                       {'bad-mark': {'tracks': {'main': {'points': [[.5, 1], [.5, 0]]}},
                                     'marks': [{'at': [.5, .5], 'size_cm': [4, -1], 'bgr': [0, 0, 200]}]}}):
            with self.subTest(custom=custom), self.assertRaises(CourseValidationError) as exc:
                generate_verified_course(2, custom)
            self.assertFalse(exc.exception.report.geometry_valid)
            self.assertIsNone(exc.exception.report.passes_checked_rules)

    def test_geometric_diagnostics(self):
        self.assertTrue(validate_course(branch_course()).geometry_valid)
        for message, mutate in (
            ('unmatched tape port', lambda d: d['tiles'].pop()),
            ('route discontinuity', lambda d: d['route'][2].update(reverse=False)),
            ('missing track', lambda d: d['route'][2].update(track='absent')),
            ('inside the arena', lambda d: d.update(start_pose=[-1, 45, 0])),
            ('endpoint does not meet', self.move_goal_mark),
        ):
            with self.subTest(message=message):
                doc = branch_course()
                mutate(doc)
                report = validate_course(doc)
                self.assertFalse(report.geometry_valid)
                self.assertIn(message, report.geometry_errors[0])

    @staticmethod
    def move_goal_mark(doc):
        doc['tiles'][2]['tile'] = 'off-route-goal'
        doc['custom_tiles'] = {'off-route-goal': {
            'tracks': {'main': {'points': [[.5, 1], [.5, .5]]}},
            'marks': [{'at': [.2, .5], 'size_cm': [4, 2], 'bgr': [0, 0, 200]}],
        }}

    def test_rules_measure_scaled_gap_and_approach_in_route_direction(self):
        doc = {
            'version': 1, 'size': [1, 3], 'tile_cm': [30, 40], 'tape_cm': 2.2,
            'custom_tiles': {'asymmetric-gap': {'tracks': {'main': {
                'points': [[.5, 0], [.5, 1]], 'gaps': [[.20, .97]],
            }}}},
            'tiles': [{'cell': [0, 2], 'tile': 'start'}, {'cell': [0, 1], 'tile': 'asymmetric-gap'},
                      {'cell': [0, 0], 'tile': 'goal'}],
            'route': [{'cell': [0, 2]}, {'cell': [0, 1], 'reverse': True}, {'cell': [0, 0]}],
        }
        report = validate_course(doc)
        self.assertTrue(report.geometry_valid)
        self.assertFalse(report.passes_checked_rules)
        self.assertIn('30.8 cm', ' '.join(report.rule_violations))
        self.assertEqual(len(report.rule_violations), 3)  # The straight lead-in crosses the seam.
        doc['route'].pop(0)
        self.assertIn('less than 5 cm', ' '.join(validate_course(doc).rule_violations))
        track = doc['custom_tiles']['asymmetric-gap']['tracks']['main']
        track['points'].insert(1, [.7, .5])
        report = validate_course(doc)
        self.assertTrue(report.geometry_valid)
        self.assertIn('gap is not straight', ' '.join(report.rule_violations))

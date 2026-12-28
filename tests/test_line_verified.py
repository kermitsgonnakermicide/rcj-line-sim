import json
from itertools import groupby, pairwise
import unittest
from unittest.mock import patch

from line_sim.competition import COMPETITION, fixed_course
from line_sim.tiles import compile_course
from line_sim.verified import CourseValidationError, generate_competition_course, generate_verified_course, validate_course


class VerifiedCourseTests(unittest.TestCase):
    def check_trail(self, doc):
        report = validate_course(doc)
        self.assertTrue(report.passes_checked_rules, report)
        tiles = {tuple(t['cell']): t['tile'] for t in doc['tiles']}
        self.assertGreaterEqual(len(tiles), 48)
        self.assertTrue({'cross', 'green-pair'} <= set(tiles.values()))
        self.assertLessEqual(set(tiles.values()), {'start', 'straight', 'print-gap', 'print-zigzag',
                             'corner', 'tight-curve', 'curve', 'cross', 'green-pair', 'goal'})
        cells = [cell for cell, _ in groupby(tuple(t['cell']) for t in doc['route'])]
        self.assertEqual(set(cells), set(tiles))
        edges = {frozenset(edge) for edge in pairwise(cells)}
        self.assertEqual(len(edges), len(cells) - 1)
        for cell, name in tiles.items():
            if name in ('cross', 'green-pair'):
                self.assertEqual(cells.count(cell), 2)
                arms = [t['track'] for t in doc['route'] if tuple(t['cell']) == cell]
                self.assertCountEqual(arms, 'nesw')
                expected = ('ns', 'ew') if name == 'cross' else ('nw', 'es')
                self.assertCountEqual([set(arms[:2]), set(arms[2:])], list(map(set, expected)))
        return tuple(cells)

    def test_fixed_studio_maps_have_distinct_connected_trails(self):
        routes = set()
        for name in COMPETITION:
            with self.subTest(name=name):
                routes.add(self.check_trail(fixed_course(name)))
        self.assertEqual(len(routes), len(COMPETITION))

    def test_full_competition_generator_uses_a_large_route_with_marked_junctions(self):
        layouts = set()
        for seed in range(24):
            with self.subTest(seed=seed):
                doc = generate_competition_course(seed)
                self.assertEqual(doc, generate_competition_course(seed))
                layouts.add(self.check_trail(doc))
        self.assertEqual(len(layouts), 24)

    def test_full_competition_course_compiles_at_physical_scale(self):
        compiled = compile_course(generate_competition_course(7))
        self.assertEqual(compiled.floor.shape, (3600, 4200, 3))
        self.assertGreater(len(compiled.route), 2600)

    def test_seed_repeats_and_layout_varies_without_rendering(self):
        layouts = set()
        with patch('line_sim.tiles.paint_track', side_effect=AssertionError('rendered')):
            for seed in range(24):
                with self.subTest(seed=seed):
                    doc = generate_verified_course(seed)
                    self.assertEqual(doc, generate_verified_course(seed))
                    self.assertTrue(validate_course(doc).geometry_valid)
                    layouts.add(tuple(tuple(entry['cell']) for entry in doc['route']))
        self.assertGreater(len(layouts), 1)

    def test_eligible_custom_track_is_used_and_compiles_after_json_round_trip(self):
        custom = {
            'diagonal-turn': {'tracks': {'bend': {'points': [[.5, 1], [0, .5]]}}},
            'off-center': {'tracks': {'main': {'points': [[.4, 1], [.4, 0]]}}},
        }
        doc = generate_verified_course(17, custom)
        self.assertEqual(doc, generate_verified_course(17, dict(reversed(list(custom.items())))))
        names = {tile['tile'] for tile in doc['tiles']}
        self.assertIn('diagonal-turn', names)
        self.assertNotIn('off-center', names)
        custom['diagonal-turn']['tracks']['bend']['points'].clear()
        loaded = json.loads(json.dumps(doc))
        self.assertTrue(validate_course(loaded).geometry_valid)
        self.assertGreater(len(compile_course(loaded).route), len(loaded['route']))

    def test_official_gap_warning_does_not_invalidate_geometry(self):
        custom = {'wide-gap': {'tracks': {'line': {
            'points': [[0, .5], [1, .5]], 'gaps': [[.1, .9]],
        }}}}
        doc = generate_verified_course(4, custom)
        report = validate_course(doc)
        self.assertTrue(report.geometry_valid)
        self.assertFalse(report.passes_checked_rules)
        self.assertTrue(any('20 cm gap limit' in violation for violation in report.rule_violations))

        # Removing a placed tile breaks seam continuity before any rule check.
        doc['tiles'].pop(1)
        report = validate_course(doc)
        self.assertIn('unmatched tape port', report.geometry_errors[0])
        self.assertIsNone(report.passes_checked_rules)

    def test_invalid_custom_definition_has_structural_error_report(self):
        with self.assertRaises(CourseValidationError) as rejected:
            generate_verified_course(4, {'bad-tile': {'tracks': {}}})
        self.assertFalse(rejected.exception.report.geometry_valid)

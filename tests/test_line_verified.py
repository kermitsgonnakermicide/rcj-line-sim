import json
import unittest
from unittest.mock import patch

from line_sim.tiles import compile_course
from line_sim.verified import CourseValidationError, generate_verified_course, validate_course


class VerifiedCourseTests(unittest.TestCase):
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

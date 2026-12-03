from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest

from line_sim.__main__ import run
from line_sim.competition import COMPETITION
from line_sim.stress import STRESS


@unittest.skipUnless(Path('runs/luca-engine/src/robot_simulation.py').is_file(),
                     'Luca simulator checkout required; see line_sim/README.md')
class EnduranceTest(unittest.TestCase):
    def test_entire_route_and_goal(self):
        with TemporaryDirectory() as directory:
            result = run('endurance', SimpleNamespace(engine=Path('runs/luca-engine'),
                         out=Path(directory), tilt=15., hfov=62.2, speed=.8, view=False))
        self.assertEqual(result['status'], 'finished')
        self.assertEqual([d['choice'] for d in result['decisions'] if d['choice']],
                         ['right', 'left', 'u_turn', 'left'])
        self.assertEqual(result['goal_hold_s'], 5)
        self.assertLess(result['max_error_cm'], 2)

    def test_turn_stress_suite(self):
        with TemporaryDirectory() as directory:
            args = SimpleNamespace(engine=Path('runs/luca-engine'), out=Path(directory),
                                   tilt=15., hfov=62.2, speed=.8, view=False)
            for name in STRESS:
                with self.subTest(course=name):
                    result = run(name, args)
                    self.assertEqual(result['status'], 'finished', result)
                    if name == 'green-skips':
                        self.assertEqual([d['choice'] for d in result['decisions'] if d['choice']], ['right'])

    def test_noisy_competition_courses_reach_red_goal(self):
        with TemporaryDirectory() as directory:
            args = SimpleNamespace(engine=Path('runs/luca-engine'), out=Path(directory),
                                   tilt=15., hfov=62.2, speed=.6, view=False, noise=2., seed=7)
            for name in COMPETITION:
                with self.subTest(course=name):
                    result = run(name, args)
                    self.assertEqual(result['status'], 'finished', result)
                    self.assertEqual(result['progress_pct'], 100)
                    self.assertEqual(result['goal_hold_s'], 5)

    def test_synthetic_silver_stops_before_strip(self):
        with TemporaryDirectory() as directory:
            args = SimpleNamespace(engine=Path('runs/luca-engine'), out=Path(directory),
                                   tilt=15., hfov=62.2, speed=.6, view=False, summary_only=True)
            result = run('synthetic-silver', args)
        self.assertEqual(result['status'], 'finished', result)
        self.assertGreater(result['silver']['axle_before_strip_cm'], 0)
        self.assertEqual(len(result['silver']['checks']), 1)
        self.assertIn('silver confirmed', result['silver']['checks'][0])

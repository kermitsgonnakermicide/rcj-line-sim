import sys
import unittest
from argparse import Namespace
from pathlib import Path
from tempfile import TemporaryDirectory
from textwrap import dedent

import numpy as np

from line_sim.__main__ import run
from line_sim.camera_debug import overlay
from line_sim.plugin import PluginError, load_controller
from line_sim.tiles import compile_course


class LinePluginTest(unittest.TestCase):
    def setUp(self):
        self.directory = Path(self.enterContext(TemporaryDirectory()))

    def write_plugin(self, source, name='navigation.py'):
        path = self.directory / name
        path.write_text(dedent(source), encoding='utf-8')
        return path

    def test_minimal_controller_and_runner_defaults(self):
        path = self.write_plugin('''
            from dataclasses import dataclass
            import numpy as np

            @dataclass
            class Controller:
                camera: object
                speed: float

                def update(self, frame, tick, yaw_rate=None):
                    assert frame is self.camera
                    assert yaw_rate is None
                    return np.array([tick, -255 * self.speed])

            create_controller = Controller
        ''', name='line follower.py')
        frame = np.zeros((8, 10, 3), dtype=np.uint8)
        search_path = sys.path.copy()
        nav = load_controller(str(path), frame, .5)
        self.assertEqual(sys.path, search_path)
        right, left = nav.update(frame, 7)
        self.assertEqual((right, left), (7., -127.5))
        self.assertFalse(nav.gyro or nav.hold or nav.maneuver)
        self.assertIsNone(nav.pivot_fault)
        self.assertIsNone(nav.junction)
        self.assertEqual((nav.decisions, nav.folds, nav.pivots), ([], [], []))
        self.assertEqual(overlay(frame, nav.dark, nav.green, right, left, nav.target).shape, frame.shape)

        nav.decisions.append({'choice': 'left'})
        self.assertEqual(load_controller(path, frame, .5).decisions, [])

    def test_plugin_fields_are_live_and_yaw_is_forwarded(self):
        path = self.write_plugin('''
            class Controller:
                gyro = True

                def update(self, frame, tick, yaw_rate):
                    self.hold = tick
                    self.maneuver = ['waiting']
                    self.dark, self.green = frame
                    self.target = (2, 3)
                    self.junction = (4, 5)
                    self.pivot_fault = 'pivot timeout'
                    self.decisions = [{'choice': 'right'}]
                    self.folds = [{'angle_deg': 90}]
                    self.pivots = [{'turned_deg': yaw_rate}]
                    return yaw_rate, -yaw_rate

            def create_controller(camera, speed):
                return Controller()
        ''')
        nav = load_controller(path, None, .5)
        self.assertTrue(nav.gyro)
        self.assertEqual(nav.hold, 0)
        self.assertIsNone(nav.target)
        dark, green = object(), object()
        self.assertEqual(nav.update((dark, green), 12, -32.5), (-32.5, 32.5))
        self.assertEqual(nav.hold, 12)
        self.assertTrue(nav.maneuver)
        self.assertIs(nav.dark, dark)
        self.assertIs(nav.green, green)
        self.assertEqual((nav.target, nav.junction), ((2, 3), (4, 5)))
        self.assertEqual(nav.pivot_fault, 'pivot timeout')
        self.assertEqual(nav.decisions, [{'choice': 'right'}])
        self.assertEqual(nav.folds, [{'angle_deg': 90}])
        self.assertEqual(nav.pivots, [{'turned_deg': -32.5}])

    def test_load_reads_current_source_and_isolates_modules(self):
        source = '''
            POWER = {power}
            class Controller:
                def update(self, frame, tick, yaw_rate):
                    return POWER, -POWER

            def create_controller(camera, speed):
                return Controller()
        '''
        first = load_controller(self.write_plugin(source.format(power=1)), None, .5)
        second = load_controller(self.write_plugin(source.format(power=2)), None, .5)
        self.assertEqual(first.update(None, 0), (1., -1.))
        self.assertEqual(second.update(None, 0), (2., -2.))

    def test_local_controller_can_finish_a_tile_course(self):
        path = self.write_plugin('''
            import cv2

            class Controller:
                gyro = True
                hold = False

                def update(self, frame, tick, yaw_rate):
                    assert yaw_rate is not None
                    self.red_mask = cv2.inRange(frame, (0, 0, 150), (50, 50, 255))
                    self.hold = self.hold or bool(self.red_mask.any())
                    return (0, 0) if self.hold else (100, 100)

            def create_controller(camera, speed):
                return Controller()
        ''')
        cells = [{'cell': (0, row)} for row in (2, 1, 0)]
        course = compile_course({'version': 1, 'size': [1, 3], 'route': cells,
                                 'tiles': [dict(cell, tile=tile) for cell, tile in
                                           zip(cells, ('start', 'straight', 'goal'))]})
        args = Namespace(out=self.directory, view=False, summary_only=True,
                         tilt=15., hfov=62.2, speed=.6, controller_file=path)
        result = run('plugin-goal', args, course)
        self.assertEqual(result['status'], 'finished', result)

    def test_load_errors_identify_selected_file_and_problem(self):
        for source, problem in (
            ('create_controller = None', r'callable create_controller'),
            ('def create_controller(camera, speed): return object()', r'must return .*update'),
            ('def create_controller(camera, speed): raise RuntimeError("setup failed")', r'setup failed'),
            ('raise RuntimeError("import failed")', r'import failed'),
            ('def unfinished(', r'could not load controller'),
        ):
            with self.subTest(source=source):
                path = self.write_plugin(source)
                with self.assertRaisesRegex(PluginError, r'navigation\.py.*' + problem):
                    load_controller(path, None, .5)

    def test_only_existing_py_files_can_be_selected(self):
        other = self.write_plugin('raise AssertionError("not a plugin")', name='navigation.txt')
        directory = self.directory / 'directory.py'
        directory.mkdir()
        for path in (other, directory, self.directory / 'missing.py'):
            with self.subTest(path=path.name):
                with self.assertRaisesRegex(PluginError, r'select an existing local \.py file'):
                    load_controller(path, None, .5)

    def test_invalid_commands_report_tick(self):
        path = self.write_plugin('''
            class Echo:
                def update(self, frame, tick, yaw_rate):
                    return frame

            def create_controller(camera, speed):
                return Echo()
        ''')
        nav = load_controller(path, None, .5)
        for commands in (None, (1,), (1, 2, 3), ('1', 2), (True, 2), (float('nan'), 2), (1, float('inf'))):
            with self.subTest(commands=commands):
                with self.assertRaisesRegex(PluginError, r'navigation\.py: update at tick 4.*\(right, left\)'):
                    nav.update(commands, 4)

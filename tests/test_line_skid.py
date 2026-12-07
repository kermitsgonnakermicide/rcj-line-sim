import math
import unittest

import numpy as np

from line_sim.skid import SkidParams, SkidPlant
from line_sim.engine import Camera
from line_sim.turn_probe import probe


class SkidPlantTest(unittest.TestCase):
    def test_numpy_start_pose_can_render_camera_frame(self):
        plant = SkidPlant(start=np.array([30., 40., 0.]))
        plant.step(100, 100)
        floor = np.full((500, 500, 3), 245, dtype=np.uint8)
        np.testing.assert_array_equal(Camera(15).frame(floor, plant.pose()), np.full((120, 160, 3), 245))

    def test_numpy_controller_commands_produce_native_pose_numbers(self):
        plant = SkidPlant()
        plant.step(*np.array([50, 100], dtype=np.float32))
        self.assertTrue(all(type(value) is float for value in plant.pose()))

    def test_equal_differential_primitives_have_different_displacement(self):
        pivot, arc, reverse = probe(SkidParams(), 255, 90)
        self.assertGreater(arc['displacement_cm'], reverse['displacement_cm'])
        self.assertGreater(reverse['displacement_cm'], pivot['displacement_cm'])

    def test_equal_drive_tracks_camera_heading_in_both_directions(self):
        for command in (255, -255):
            with self.subTest(command=command):
                plant = SkidPlant(start=(30., 40., math.pi / 2))
                plant.step(command, command, dt=.5)
                x, y, heading = plant.pose()
                self.assertGreater((30. - x) * math.copysign(1., command), 1.)
                self.assertAlmostEqual(y, 40.)
                self.assertAlmostEqual(heading, math.pi / 2)

    def test_counter_rotation_pivots_with_the_expected_sign_and_mirror_symmetry(self):
        headings = []
        for right in (255, -255):
            plant = SkidPlant()
            plant.step(right, -right, dt=.5)
            x, y, heading = plant.pose()
            self.assertAlmostEqual(x, 0.)
            self.assertAlmostEqual(y, 0.)
            headings.append(heading)
        self.assertGreater(headings[0], 0.)
        self.assertAlmostEqual(headings[0], -headings[1])

    def test_lateral_grip_resists_pivot_scrub(self):
        low_grip = SkidPlant(params=SkidParams(lateral_mu=.05))
        high_grip = SkidPlant()
        for plant in (low_grip, high_grip):
            plant.step(255, -255, dt=.5)
        self.assertGreater(low_grip.pose()[2], high_grip.pose()[2])

    def test_motor_torque_limits_launch_and_neutral_still_takes_time_to_stop(self):
        weak = SkidPlant(params=SkidParams(stall_torque_nm=.0045))
        strong = SkidPlant()
        for plant in (weak, strong):
            plant.step(255, 255, dt=.1)
        self.assertLess(strong.pose()[1], weak.pose()[1])
        before_release = strong.pose()[1]
        strong.step(0, 0, dt=.1)
        self.assertLess(strong.pose()[1], before_release)

    def test_longitudinal_traction_caps_acceleration_even_with_high_torque(self):
        slippery = SkidPlant(params=SkidParams(longitudinal_mu=.05, stall_torque_nm=.2))
        slippery.step(255, 255, dt=.1)
        distance_cm = -slippery.pose()[1]
        self.assertGreater(distance_cm, 0.)
        # mu*g gives about 0.25 cm from rest in 0.1 s, rounded up for integration.
        self.assertLess(distance_cm, .26)

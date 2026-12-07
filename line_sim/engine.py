"""Fixed-step adapter for Luca Sartore's threaded Robot (pinned in README)."""
import contextlib
import math
import sys
from threading import Event

import cv2
import numpy as np


CONTROL_HZ = 30


class Clock:
    def __init__(self):
        self.now = 0.
        self.ready, self.resume = Event(), Event()

    def time(self):
        return self.now

    def sleep(self, seconds):
        self.ready.set()
        self.resume.wait()
        self.resume.clear()
        self.now += seconds

    def wait(self):
        if not self.ready.wait(5):
            raise RuntimeError('upstream motor thread stopped responding')
        self.ready.clear()


@contextlib.contextmanager
def drivetrain(source, path, start, yaw_gain=1., allow_reverse=True):
    src = (source / 'src').resolve()
    if not (src / 'robot_simulation.py').is_file():
        raise SystemExit('Luca simulator not found. See line_sim/README.md for the checkout command.')
    sys.path.insert(0, str(src))
    try:
        import robot_simulation as luca
    finally:
        sys.path.pop(0)
    # Run the original motor equations on a simulation clock, not host scheduling latency.
    clock, original = Clock(), luca.time
    luca.time = clock
    bot = None
    try:
        with contextlib.chdir(src):  # upstream resolves sprite paths from src/
            bot = luca.Robot(str(path), start_pos_x=start[0], start_pos_y=start[1],
                             start_angle=start[2] if len(start) == 3 else 0.,
                             robot_wight=15., max_speed=40., ppi=25.4, top_view_enable=False,
                             simulation_time_step=1 / (2 * CONTROL_HZ))
        clock.wait()

        def pose():
            return float(bot._Robot__pos_x), float(bot._Robot__pos_y), float(bot._Robot__angle)

        def step(right, left):
            bot.set_motors_speeds(*drive_commands(right, left, yaw_gain, allow_reverse))
            for _ in range(2):
                clock.resume.set()
                clock.wait()

        yield pose, step
    finally:
        if bot is not None:
            bot.__del__()
            clock.resume.set()
            bot._Robot__updater_thread.join()
        luca.time = original


def drive_commands(right, left, yaw_gain, allow_reverse):
    if not allow_reverse:
        right, left = max(0., right), max(0., left)
    if yaw_gain == 1.:
        return right, left
    mean = (right + left) / 2
    diff = (right - left) / 2 * yaw_gain
    return mean + diff, mean - diff


def ideal_drive(start, yaw_gain, allow_reverse):
    x, y = map(float, start[:2])
    heading = float(start[2]) if len(start) == 3 else 0.

    def pose():
        return x, y, heading

    def step(right, left):
        nonlocal x, y, heading
        right, left = drive_commands(float(right), float(left), yaw_gain, allow_reverse)
        distance = (right + left) * (40 / (2 * 255 * CONTROL_HZ))
        delta = (right - left) * (40 / (255 * 15 * CONTROL_HZ))
        chord = distance if delta == 0 else distance * math.sin(delta / 2) / (delta / 2)
        x -= chord * math.sin(heading + delta / 2)
        y -= chord * math.cos(heading + delta / 2)
        heading += delta

    return contextlib.nullcontext((pose, step))


class Camera:
    def __init__(self, tilt, height=3., deck=1., hfov=90., hole_back=2., hole_side=0., resolution=(160, 120)):
        w, h = resolution
        theta = math.radians(tilt)
        focal = w / (2 * math.tan(math.radians(hfov) / 2))
        v, u = np.indices((h, w), np.float32)
        u, v = (u + .5 - w/2) / focal, (h/2 - v - .5) / focal
        down = math.cos(theta) - v * math.sin(theta)
        if down.min() <= 0:
            raise ValueError('camera footprint must lie on the floor')
        ray = (math.sin(theta) + v * math.cos(theta)) / down
        # Optical axis passes through the deck hole, not through the chassis center.
        self.ray_forward = ray
        self.ray_side = u / down
        self.ahead = 7.5 - hole_back - height * math.tan(theta) + (deck + height) * self.ray_forward
        self.side = hole_side + (deck + height) * self.ray_side

    def floor_coordinates(self, pose):
        x, y, a = pose
        s, c = math.sin(a), math.cos(a)
        return x - s*self.ahead + c*self.side, y - c*self.ahead - s*self.side

    def frame(self, floor, pose):
        x, y = self.floor_coordinates(pose)
        return cv2.remap(floor, 10*x, 10*y, cv2.INTER_LINEAR,
                         borderMode=cv2.BORDER_CONSTANT, borderValue=(245, 245, 245))

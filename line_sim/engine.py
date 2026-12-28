"""Fixed-step differential drive and floor camera."""
import contextlib
import math

import cv2
import numpy as np
from _rcj_core import CONTROL_HZ as CONTROL_HZ, Drive, project


def ideal_drive(start, yaw_gain, allow_reverse):
    drive = Drive((*start, 0.) if len(start) == 2 else tuple(start), yaw_gain, allow_reverse)
    return contextlib.nullcontext((drive.pose, drive.step))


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
        self._x = np.empty_like(self.ahead)
        self._y = np.empty_like(self.ahead)

    def floor_coordinates(self, pose):
        project(self.ahead, self.side, tuple(pose), self._x, self._y)
        return self._x / 10, self._y / 10

    def frame(self, floor, pose, lighting=None):
        project(self.ahead, self.side, tuple(pose), self._x, self._y)
        image = cv2.remap(floor, self._x, self._y, cv2.INTER_LINEAR,
                          borderMode=cv2.BORDER_CONSTANT, borderValue=(245, 245, 245))
        if lighting is None or lighting.profile == 'nominal':
            return image
        if lighting.table is not None:
            return lighting.apply(image, None, None)
        return lighting.apply(image, self._x / 10, self._y / 10)

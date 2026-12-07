"""Minimal camera-only line follower. This file can also be loaded as a plugin."""

import cv2
import numpy as np


DEFAULT_CONTROLLER = 'contour-p'
KP = 1.0


class ContourFollower:
    def __init__(self, speed):
        self.base = 255 * speed
        self.dark = None
        self.target = None

    def update(self, frame, tick, yaw_rate=None):
        gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
        height, width = gray.shape
        top = height // 2
        self.dark = np.zeros_like(gray)
        self.dark[top:] = cv2.inRange(gray[top:], 0, 80)
        self.target = None

        contours, _ = cv2.findContours(self.dark, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        contour = max(contours, key=cv2.contourArea, default=None)
        if contour is None or cv2.contourArea(contour) < 10:
            return 0, 0

        moments = cv2.moments(contour)
        x = moments['m10'] / moments['m00']
        y = moments['m01'] / moments['m00']
        self.target = (x, y)

        center = (width - 1) / 2
        error = (x - center) / center
        correction = self.base * KP * error
        # In (right, left) order, a slower right wheel turns toward a positive error.
        return min(255, self.base - correction), min(255, self.base + correction)


def create_controller(camera, speed):
    return ContourFollower(speed)

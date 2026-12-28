"""Minimal camera-only line follower. This file can also be loaded as a plugin."""

import math

import cv2
import numpy as np


DEFAULT_CONTROLLER = 'contour-p'
KP = 1.0
CM_PER_TICK = 40 / 30  # Full power at 30 Hz.
TRACK_CM = 15


def green_exit(tape, green):
    """Read markers on the incoming side of a crossbar, relative to the stem."""
    if not cv2.countNonZero(green):
        return None
    h, w = tape.shape
    rows = np.flatnonzero(np.count_nonzero(tape, axis=1) > .6 * w)
    if len(rows) < .05 * h:
        return None
    edge = int(rows[-1])
    stem = np.flatnonzero(tape[-1])
    if not len(stem) or not .4 * h <= edge < h - 1:
        return None
    x = float(stem.mean())
    sides = set()
    contours, _ = cv2.findContours(green, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    for contour in contours:
        if cv2.contourArea(contour) < .005 * w * h:
            continue
        col, row, width, height = cv2.boundingRect(contour)
        if row + height / 2 > edge and row < edge + .2 * h:
            sides.add('left' if col + width / 2 < x else 'right')
    if not sides:
        return None
    choice = 'u_turn' if len(sides) == 2 else sides.pop()
    return (x, (int(rows[0]) + edge) / 2), edge, choice


class ContourFollower:
    def __init__(self, speed, camera=None):
        self.base = 255 * speed
        self.ahead = getattr(camera, 'ahead', None)
        self.dark = None
        self.green = None
        self.target = None
        self.junction = self.junction_turn = None
        self.decisions = []
        self.maneuver = None

    def _turn(self, distance, choice):
        # Move the axle to the crossing, then pivot even while the tape is out of view.
        arc = TRACK_CM / 2 * (math.pi if choice == 'u_turn' else math.pi / 2)
        sign = -1 if choice == 'left' else 1
        for travel, right, left in ((distance, 1, 1), (arc, -sign, sign)):
            if travel <= 0:
                continue
            ticks = math.ceil(travel / (CM_PER_TICK * self.base / 255))
            power = 255 * travel / (ticks * CM_PER_TICK)
            for _ in range(ticks):
                yield right * power, left * power

    def update(self, frame, tick, yaw_rate=None):
        gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
        height, width = gray.shape
        top = height // 2
        self.green = cv2.inRange(cv2.cvtColor(frame, cv2.COLOR_BGR2HSV), (40, 80, 50), (85, 255, 255))
        self.dark = cv2.inRange(gray, 0, 80)
        self.dark[self.green != 0] = 0
        self.target = None
        self.junction = None
        exit_info = green_exit(self.dark, self.green)
        if exit_info:
            self.junction, edge, choice = exit_info
            if self.maneuver is None:
                self.junction_turn = choice
                self.decisions.append({'tick': tick, 'choice': choice})
                # The far edge can still be clipped. Add half a tape width to the near edge.
                distance = float(self.ahead[edge, 0]) + .95 if self.ahead is not None else 7.
                self.maneuver = self._turn(distance, choice)
        if self.maneuver is not None:
            wheels = next(self.maneuver, None)
            if wheels is not None:
                return wheels
            self.maneuver = self.junction_turn = None

        self.dark[:top] = 0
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
    return ContourFollower(speed, camera)

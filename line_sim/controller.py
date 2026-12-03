"""Redesign controller using camera frames and optional gyro rate, not arena state."""
import math
import time
from collections import deque
from dataclasses import dataclass

import cv2
import numpy as np

from .contours import ContourFollower, marked_crossing, square_corner
from .corners import CornerFit

ARC_VARIANTS = ('corner-gyro-arc', 'corner-gyro-arc-95')
GYRO_VARIANTS = ('corner-gyro', 'corner-gyro-edge', *ARC_VARIANTS)
ARM_VARIANTS = ('corner-arms', 'corner-arms-edge', *GYRO_VARIANTS)
EDGE_VARIANTS = ('corner-arms-edge', 'corner-gyro-edge', *ARC_VARIANTS)
VARIANTS = ('baseline', 'corner-reversal', 'corner-persistence', 'corner-arc', *ARM_VARIANTS)
CONTROL_HZ = 30


@dataclass
class GyroPivot:
    target_deg: float
    turned_deg: float = 0.
    ticks: int = 0

    def update(self, yaw_rate):
        """Consume the previous tick's clockwise rate; return None when settled."""
        if yaw_rate is None or not math.isfinite(yaw_rate):
            raise ValueError('gyro unavailable')
        if self.ticks:
            self.turned_deg += yaw_rate / CONTROL_HZ
        remaining = self.target_deg - self.turned_deg
        if abs(remaining) <= 1.5 and abs(yaw_rate) <= 12:
            return None
        if self.ticks >= 4 * CONTROL_HZ:
            raise ValueError('pivot timeout')
        self.ticks += 1
        projected = remaining - yaw_rate / CONTROL_HZ
        if abs(remaining) <= 1.5 or abs(projected) <= 1.5:
            return 0, 0
        power = math.copysign(min(128, max(16, abs(projected)*8)), projected)
        return -power, power


def motion(distance, degrees, gyro=False):
    speed = 40*128/255
    direction = 1 if distance >= 0 else -1
    yield from [(direction*128, direction*128)] * round(abs(distance)*CONTROL_HZ/speed)
    if gyro and degrees:
        yield GyroPivot(degrees)
    else:
        direction = -1 if degrees >= 0 else 1
        yield from [(direction*128, -direction*128)] * round(math.radians(abs(degrees))*15*CONTROL_HZ/(2*speed))


def turn_at(side, ahead, angle, gyro=False):
    approach = math.degrees(math.atan2(side, ahead))
    yield from motion(0, approach, gyro)
    yield from motion(math.hypot(side, ahead), angle - approach, gyro)


def edge_bends_with_steering(dark, near_col, steering):
    # A stem entering the image off-center does not necessarily bend that way.
    rows = np.flatnonzero(dark.sum(axis=1) >= 3)
    far = rows[:len(rows)//3]
    return bool(far.size and (np.median([np.flatnonzero(dark[r]).mean() for r in far]) - near_col)*steering > 0)


class Controller:
    def __init__(self, camera, speed, variant='baseline'):
        self.camera = camera
        self.follower = ContourFollower(camera, speed)
        self.fit = CornerFit(camera)
        self.maneuver = deque()
        self.steering = 0.
        self.variant = variant
        self.gyro = variant in GYRO_VARIANTS
        self.pivot_fault = None
        self.pivots = []
        self.pending_corner = None
        self.rearm = 0
        self.rearm_delay = 0
        self.hold = 0
        self.decisions, self.folds = [], []
        self.dark = self.green = self.target = self.junction = None

    def corner(self, dark, tick):
        fit = self.fit.detect(dark, self.steering, tight_arcs=self.variant in ARC_VARIANTS)
        pending, self.pending_corner = self.pending_corner, None
        if fit is not None or self.variant == 'baseline' or abs(self.steering) <= .28:
            return fit
        # A visible cap can reverse direction faster than the steering history does.
        if self.variant == 'corner-arc' or self.variant in ARM_VARIANTS:
            return self.fit.detect(dark, 0., tight_arcs=True, distinct_arms=self.variant in ARM_VARIANTS)
        fit = self.fit.detect(dark, 0.)
        if fit is None or self.variant != 'corner-persistence':
            return fit
        self.pending_corner = (tick, fit[2])
        if pending is not None and pending[0] == tick-1 and abs(pending[1]-fit[2]) <= 15:
            return fit
        return None

    def queue(self, commands, tick, delay=0):
        self.maneuver.extend(commands)
        self.rearm = tick + len(self.maneuver) + delay
        self.rearm_delay = delay

    def update(self, frame, tick, yaw_rate=None):
        if self.pivot_fault:
            return 0, 0
        t0 = time.perf_counter()
        red = cv2.inRange(frame, (0,0,115), (110,110,255))
        if self.hold or (red.mean(axis=1) > 220).any():
            self.hold += 1
            return 0, 0
        self.dark = dark = frame.max(axis=2) < 86
        self.green = green = cv2.inRange(frame, (0, 90, 0), (95, 255, 95))
        self.target = self.junction = None
        camera = self.camera
        if not self.maneuver and tick >= self.rearm:
            row_width = dark.mean(axis=1)
            if cv2.countNonZero(green) > 80 and (marked := marked_crossing(dark, green)):
                crossing, turn = marked
                self.decisions.append({'choice': turn, 'ms': round((time.perf_counter()-t0)*1000, 1)})
                if turn not in ('left', 'right', 'u_turn'):
                    self.queue(motion(.35, 0), tick)
                else:
                    distance = camera.ahead[crossing, 0]
                    stem_col = int(np.mean(np.flatnonzero(dark[-1])))
                    self.queue(turn_at(float(camera.side[-1, stem_col]), float(distance),
                                       {'right': 90, 'left': -90, 'u_turn': 180}[turn], self.gyro), tick, 15)
                    self.junction = (stem_col, crossing)
            elif (corner := square_corner(dark, row_width)) is not None:
                row, angle = corner
                self.queue(motion(float(camera.ahead[row, 0]), angle, self.gyro), tick, 15)
            elif (fold := self.corner(dark, tick)) is not None:
                self.queue(turn_at(*fold, gyro=self.gyro), tick, 2)
                self.folds.append({'time_s': round(tick/CONTROL_HZ, 2), 'angle_deg': fold[2]})
            elif abs(self.steering) > .55 and not dark[:40].any() and dark[-1].any():
                center = np.flatnonzero(dark[-1]).mean()
                if (center - dark.shape[1]/2)*self.steering > 12 and (
                    self.variant not in EDGE_VARIANTS or edge_bends_with_steering(dark, center, self.steering)
                ):
                    side = camera.side[-1, round(center)]
                    ahead = camera.ahead[-1, 0] + 1.
                    angle = math.copysign(95 if self.variant == 'corner-gyro-arc-95' else 105, self.steering)
                    # Adjacent corners can already be visible after the first Pac-Man pivot.
                    self.queue(turn_at(side, ahead, angle, self.gyro), tick, 2)
        while self.maneuver:
            self.steering = 0.
            phase = self.maneuver[0]
            if self.gyro:
                self.rearm = max(self.rearm, tick + 1 + self.rearm_delay)
            if not isinstance(phase, GyroPivot):
                return self.maneuver.popleft()
            try:
                wheels = phase.update(yaw_rate)
            except ValueError as exc:
                self.pivot_fault = str(exc)
                wheels = None
            if wheels is not None:
                return wheels
            self.pivots.append({'end_tick': tick, 'ticks': phase.ticks, 'target_deg': round(phase.target_deg, 2),
                                'turned_deg': round(phase.turned_deg, 2), 'fault': self.pivot_fault})
            self.maneuver.popleft()
            if self.pivot_fault:
                self.maneuver.clear()
                return 0, 0
        right, left = self.follower.wheels(dark)
        self.target = self.follower.target
        self.steering = .75*self.steering + .25*(left-right)/255
        return right, left

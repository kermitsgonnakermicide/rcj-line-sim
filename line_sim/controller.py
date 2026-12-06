"""Redesign controller using camera frames and optional gyro rate, not arena state."""
import math
import time
from collections import deque
from dataclasses import dataclass

import cv2
import numpy as np

from .camera_debug import RED_HIGH, RED_LOW
from .contours import ContourFollower, marked_crossing, square_corner
from .corners import CornerFit

ARC_VARIANTS = ('corner-gyro-arc', 'corner-gyro-arc-95')
CORNER_GYRO_VARIANTS = ('corner-gyro', 'corner-gyro-edge', *ARC_VARIANTS)
ARM_VARIANTS = ('corner-arms', 'corner-arms-edge', *CORNER_GYRO_VARIANTS)
EDGE_VARIANTS = ('corner-arms-edge', 'corner-gyro-edge', *ARC_VARIANTS)
SKID_VARIANT = 'lighting-skid-gyro'
GYRO_VARIANTS = (*CORNER_GYRO_VARIANTS, SKID_VARIANT)
VARIANTS = ('baseline', 'corner-reversal', 'corner-persistence', 'corner-arc', *ARM_VARIANTS,
            'lighting-adaptive', 'sharp-fold', 'lighting-sharp-fold', SKID_VARIANT)
CONTROL_HZ = 30
FLOOR_KERNEL = np.ones((5, 51), np.uint8)
GLARE_CORE = np.ones((7, 9), np.uint8)


def skid_follow_commands(right, left):
    # The default skid model turns about a third as fast as ideal. Scale both components on saturation.
    forward = (right + left) / 2
    turn = (left - right) / 2 * 3.3
    scale = max(1., abs(forward) / 95, (abs(forward) + abs(turn)) / 255)
    return (forward - turn) / scale, (forward + turn) / scale


def adaptive_masks(frame, *, recover_glare=False, preserve_fold_arms=False):
    # Closing across the tape estimates nearby white floor without requiring a calibrated exposure.
    bright = frame.max(axis=2)
    floor = cv2.morphologyEx(bright, cv2.MORPH_CLOSE, FLOOR_KERNEL)
    samples = frame[::4, ::4].reshape(-1, 3)
    n = max(1, len(samples) // 20)
    brightest = np.argpartition(samples.sum(axis=1), -n)[-n:]
    reference = np.maximum(np.median(samples[brightest], axis=0), 32).astype(np.float32)
    blue, green, red = cv2.split(frame.astype(np.float32) / reference)
    red_mask = (red > .25) & (red - np.maximum(blue, green) > .18)
    green_mask = (green > .25) & (green - np.maximum(blue, red) > .18)
    neutral = ~(red_mask | green_mask)
    dark = neutral & ((bright < 70) | ((bright < .60 * floor) & (bright < 150)))
    if recover_glare or preserve_fold_arms:
        minimum = frame.min(axis=2)
        chroma = bright - minimum
    if recover_glare:
        # Neutral glare can lift tape above 150; don't raise the threshold on unsaturated frames.
        saturated = minimum >= 250
        if saturated.mean() >= .1:
            dark |= neutral & (floor >= 220) & (bright >= 150) & (bright < .86 * floor) & (chroma <= 35)
            # A wide band can defeat local closing. Use the clipped row as a reference only when near tape is sparse.
            if dark[-24:].mean() <= .22:
                clipped_rows = saturated.mean(axis=1, keepdims=True) >= .15
                dark |= (neutral & clipped_rows & (bright >= 110) & (bright < .78 * bright.max(axis=1, keepdims=True))
                         & (chroma <= 30))
        if dark[-24:].mean() <= .22:
            # A single clipped channel can signal glare when the others are just below saturation.
            white = (bright >= 250) & (chroma <= 30)
            if white.mean() >= .10:
                bright_rows = cv2.blur(white.astype(np.float32), (1, 15)).mean(axis=1, keepdims=True)
                extra = neutral & (chroma <= 30) & (bright >= 110) & (bright < 199) & (bright_rows >= .15)
                core = cv2.erode(extra.astype(np.uint8), GLARE_CORE)
                if core.sum() >= 70 and core[-50:].any():
                    dark |= extra
    if preserve_fold_arms:
        clipped = minimum >= 253
        if clipped.mean() >= .03 and cv2.erode(clipped.astype(np.uint8), GLARE_CORE).sum() >= 70:
            # Isolated saturated pixels can come from exposure noise, not a glare band.
            clipped_band = cv2.blur(clipped.mean(axis=1), (1, 15)).reshape(-1, 1) >= .04
            dark |= neutral & (chroma <= 30) & (bright < 160) & clipped_band
    return dark, green_mask.astype(np.uint8) * 255, red_mask.astype(np.uint8) * 255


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


def straight_tape_end(camera, dark):
    if dark[:5].any() or not dark[-1].any() or dark[:, [0, -1]].any():
        return False
    rows = np.flatnonzero(dark.sum(axis=1) > 4)
    # Ignore the rounded tape tip when measuring the stem.
    rows = rows[len(rows)//3:]
    if len(rows) < 15:
        return False
    start = dark[rows].argmax(axis=1)
    end = dark.shape[1] - 1 - dark[rows, ::-1].argmax(axis=1)
    left, right = camera.side[rows, start], camera.side[rows, end]
    center, ahead = (left + right) / 2, camera.ahead[rows, 0]
    return (np.ptp(ahead) > .55
            and np.max(abs(center - np.polyval(np.polyfit(ahead, center, 1), ahead))) < .12
            and np.ptp(np.quantile(right - left, [.1, .9])) < .20)


class Controller:
    def __init__(self, camera, speed, variant='baseline'):
        self.camera = camera
        self.follower = ContourFollower(camera, speed)
        self.fit = CornerFit(camera)
        self.maneuver = deque()
        self.steering = 0.
        self.variant = variant
        self.skid_compensation = variant == SKID_VARIANT
        self.adaptive_light = variant in ('lighting-adaptive', 'lighting-sharp-fold', SKID_VARIANT)
        self.sharp_first = variant in ('sharp-fold', 'lighting-sharp-fold', SKID_VARIANT)
        self.gyro = variant in GYRO_VARIANTS
        self.pivot_fault = None
        self.pivots = []
        self.pending_corner = None
        self.pending_skid_fold = None
        self.last_clipped_bend = None
        self.rearm = 0
        self.rearm_delay = 0
        self.last_square_turn = 0
        self.hold = 0
        self.decisions, self.folds = [], []
        self.dark = self.green = self.target = self.junction = self.junction_turn = None
        self.red_mask = None

    def corner(self, dark, tick):
        fit = self.fit.detect(dark, self.steering, tight_arcs=self.variant in ARC_VARIANTS, sharp_first=self.sharp_first)
        if self.skid_compensation:
            previous, self.pending_skid_fold = self.pending_skid_fold, None
            if fit is not None and abs(fit[2]) >= 110:
                turn_edge = -1 if fit[2] > 0 else 0
                if (abs(fit[2]) >= 125 and not dark[:, turn_edge].any()
                        and dark[:, -1-turn_edge].sum() >= dark.shape[0] / 2):
                    return None
                self.pending_skid_fold = (tick, fit[2])
                # A clipped curve can briefly resemble a reversal. Confirm before committing to a pivot.
                if previous is None or previous[0] != tick - 1 or abs(previous[1] - fit[2]) > 20:
                    return None
            return fit
        pending, self.pending_corner = self.pending_corner, None
        if fit is not None or self.variant == 'baseline' or self.adaptive_light or self.sharp_first or abs(self.steering) <= .28:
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

    def queue_square(self, corner, tick):
        row, angle = corner
        self.queue(motion(float(self.camera.ahead[row, 0]), angle, self.gyro), tick, 15)
        self.last_square_turn = angle

    def edge_recovery(self, dark, center):
        if (center - dark.shape[1]/2)*self.steering <= 12:
            return False
        turning_edge = -1 if self.steering > 0 else 0
        if self.skid_compensation and not dark[:, turning_edge].any():
            return False
        if self.skid_compensation or self.variant in EDGE_VARIANTS:
            return edge_bends_with_steering(dark, center, self.steering)
        return True

    def skid_follow(self, dark, tick, wheels):
        left_edge, right_edge = dark[:, [0, -1]].sum(axis=0)
        if dark[-40:].mean() > .45:
            if left_edge >= 6 and not right_edge:
                self.last_clipped_bend = tick, -1
            elif right_edge >= 6 and not left_edge:
                self.last_clipped_bend = tick, 1
        if self.last_clipped_bend is not None and 0 < self.follower.lost <= 18:
            seen_tick, direction = self.last_clipped_bend
            # Only search if the bend was visible just before tape disappeared. A straight gap needs forward travel.
            if tick - self.follower.lost - seen_tick <= 5:
                return -135 * direction, 135 * direction
        return skid_follow_commands(*wheels)

    def update(self, frame, tick, yaw_rate=None):
        self.dark = self.green = self.target = self.junction = self.junction_turn = None
        self.red_mask = None
        if self.pivot_fault:
            return 0, 0
        t0 = time.perf_counter()
        if self.adaptive_light:
            dark, green, red = adaptive_masks(frame, recover_glare=self.skid_compensation,
                                              preserve_fold_arms=self.sharp_first)
        else:
            red = cv2.inRange(frame, RED_LOW, RED_HIGH)
        self.red_mask = red
        if self.hold or (red.mean(axis=1) > 220).any():
            self.hold += 1
            return 0, 0
        if not self.adaptive_light:
            dark = frame.max(axis=2) < 86
            green = cv2.inRange(frame, (0, 90, 0), (95, 255, 95))
        self.dark, self.green = dark, green
        camera = self.camera
        # A Pac-Man mouth can show the opposite elbow before the normal cooldown ends.
        if not self.maneuver and self.last_square_turn and self.rearm - self.rearm_delay + 2 <= tick < self.rearm:
            corner = square_corner(dark, dark.mean(axis=1))
            if corner is not None and corner[1] == -self.last_square_turn:
                self.queue_square(corner, tick)
        if not self.maneuver and tick >= self.rearm:
            self.last_square_turn = 0
            row_width = dark.mean(axis=1)
            if cv2.countNonZero(green) > 80 and (marked := marked_crossing(
                dark, green, defer_clipped=self.skid_compensation
            )):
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
                    self.junction_turn = turn
            elif (corner := square_corner(dark, row_width)) is not None:
                self.queue_square(corner, tick)
            elif self.sharp_first and straight_tape_end(camera, dark):
                pass  # Follow the visible stem into a gap rather than pivoting at its tip.
            elif (fold := self.corner(dark, tick)) is not None:
                self.queue(turn_at(*fold, gyro=self.gyro), tick, 2)
                self.folds.append({'time_s': round(tick/CONTROL_HZ, 2), 'angle_deg': fold[2]})
            elif (abs(self.steering) > .55 and not dark[:40].any() and dark[-1].any()
                  and not (self.skid_compensation and green[:40].any())):
                center = np.flatnonzero(dark[-1]).mean()
                if self.edge_recovery(dark, center):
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
                wheels = self.maneuver.popleft()
                if self.skid_compensation and not self.maneuver:
                    return self.skid_follow(dark, tick, wheels)
                return wheels
            try:
                wheels = phase.update(yaw_rate)
            except ValueError as exc:
                self.pivot_fault = str(exc)
                wheels = None
            if wheels is not None:
                if self.skid_compensation:
                    right, left = wheels
                    return 1.5 * right, 1.5 * left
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
        if self.skid_compensation:
            return self.skid_follow(dark, tick, (right, left))
        return right, left

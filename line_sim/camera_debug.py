"""Seeded camera degradation and BGR camera annotations."""

import math

import cv2
import numpy as np

from .contours import green_markers, incoming_contour

TAPE = (245, 64, 146)
INCOMING = (255, 105, 193)
MARKER = (0, 244, 255)
ROUTE = (47, 248, 78)
TARGET = (23, 183, 255)
RED = (76, 87, 255)
SILVER = (255, 187, 217)
RED_LOW, RED_HIGH = (0, 0, 115), (110, 110, 255)
TURN_LABELS = {'left': 'LEFT', 'right': 'RIGHT', 'u_turn': 'U-TURN'}
LIGHTING = ('nominal', 'dim', 'warm', 'cool', 'shadow', 'glare')


class ArenaLighting:
    def __init__(self, profile, seed):
        if profile not in LIGHTING:
            raise ValueError(f'unknown lighting profile: {profile}')
        self.profile = profile
        self.phase = np.random.default_rng(seed).uniform(0, 38)

    def apply(self, frame, x, y):
        profile = self.profile
        if profile == 'nominal':
            return frame
        color = {'dim': (.44, .44, .44), 'warm': (.47, .76, 1.13),
                 'cool': (1.12, .81, .54)}.get(profile, (1., 1., 1.))
        image = frame.astype(np.float32) * np.asarray(color, np.float32)
        # Bands are fixed to floor coordinates, so they move through the frame with the robot.
        if profile in ('shadow', 'glare'):
            band = np.cos((y + .45*x + self.phase) * (2*math.pi/38))
            if profile == 'shadow':
                image *= (.40 + .60*np.clip(1.5 + 2*band, 0, 1))[..., None]
            else:
                image += (120*np.maximum(0, band)**8)[..., None]
        return np.clip(image, 0, 255).astype(np.uint8)


class CameraNoise:
    def __init__(self, level, seed):
        self.level = float(level)
        if not math.isfinite(self.level) or self.level < 0:
            raise ValueError('noise level must be finite and non-negative')
        self.seed = seed

    def apply(self, frame, tick):
        if self.level == 0:
            return frame.copy()
        rng = np.random.default_rng(np.random.SeedSequence([self.seed, tick]))
        level = self.level
        image = frame.astype(np.float32)
        # Exposure and color balance change per frame, followed by sensor noise.
        image *= rng.normal(1, .04 * level, (1, 1, 3))
        image += rng.normal(0, 5 * level, image.shape)
        image = np.clip(image, 0, 255).astype(np.uint8)
        sigma = min(.5 * level, 5.)
        return cv2.GaussianBlur(image, (0, 0), sigma)


def overlay(frame, dark, green, right, left, target=None, *, junction=None, turn=None, silver_box=None, state=None,
            red_mask=None, scale=1):
    """Annotate a copy using current-frame masks and optional controller intent."""
    result = frame.copy()
    labels = []
    h, w = result.shape[:2]
    origin = (w // 2, h - 1)
    if junction is not None:
        junction = tuple(round(v) for v in junction)
    active_green = junction is not None and turn in TURN_LABELS
    if dark is not None:
        dark = np.asarray(dark) != 0
        contours, _ = cv2.findContours(dark.astype(np.uint8), cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        cv2.drawContours(result, [c for c in contours if cv2.contourArea(c) > 2], -1, TAPE, 1, cv2.LINE_AA)
        if target is not None and (incoming := incoming_contour(contours)) is not None:
            cv2.drawContours(result, [incoming], -1, INCOMING, 1, cv2.LINE_AA)
    if red_mask is None:
        red_mask = cv2.inRange(frame, RED_LOW, RED_HIGH)
    for contour in cv2.findContours(red_mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)[0]:
        if cv2.contourArea(contour) > 8:
            x, y, bw, bh = cv2.boundingRect(contour)
            cv2.rectangle(result, (x, y), (x+bw-1, y+bh-1), RED, 1)
            labels.append(('RED', (x+2, y-3), RED))
    if silver_box is not None:
        x0, y0, x1, y1 = map(int, silver_box[:4])
        cv2.rectangle(result, (x0, y0), (x1-1, y1-1), SILVER, 1)
        labels.append(('SILVER REF', (x0+2, y0-3), SILVER))
    if active_green:
        _turn_arrow(result, origin, junction, turn)
    elif target is not None or junction is not None:
        point = tuple(round(v) for v in (target if target is not None else junction))
        cv2.line(result, origin, point, TARGET, 1, cv2.LINE_AA)
        cv2.circle(result, point, 4, TARGET, 1, cv2.LINE_AA)
    elif right != 0 or left != 0:
        steering = (left - right) / max(abs(left), abs(right))
        direction = 1 if left + right >= 0 else -1
        end = (int(np.clip(origin[0] + steering * w / 4, 0, w - 1)),
               int(np.clip(origin[1] - direction * h / 4, 0, h - 1)))
        cv2.arrowedLine(result, origin, end, TARGET, 1, cv2.LINE_AA, tipLength=.3)
    if green is not None:
        green = np.uint8(np.asarray(green) != 0)
        crossing = junction[1] if junction is not None else None
        for (x, y, bw, bh), _, side in green_markers(green, dark, crossing):
            cv2.rectangle(result, (x, y), (x+bw-1, y+bh-1), MARKER, 1)
            if side:
                labels.append((side[0].upper(), (x, y-3), MARKER))
    if junction is not None:
        state = 'INTERSECTION_GREEN' if active_green else 'INTERSECTION'
    elif state is None:
        state = 'LINE TRACKING' if target is not None else 'NO TARGET'
    point = junction if junction is not None else target
    aim = 'TARGET: --' if point is None else f'{"JCT" if junction is not None else "AIM"}: {point[0]:.0f}, {point[1]:.0f} px'
    third = f'TURN: {TURN_LABELS[turn]}' if active_green else f'L:{left:+.0f}  R:{right:+.0f}'
    for i, text in enumerate((state, aim, third)):
        labels.append((text, (2, 9 + i*11), RED))
    if scale != 1:
        result = cv2.resize(result, (w * scale, h * scale), interpolation=cv2.INTER_NEAREST)
    for text, (x, y), color in labels:
        _label(result, text, (x * scale, y * scale), color, scale=scale)
    return result


def _label(image, text, point, color, *, scale=1):
    font, size = cv2.FONT_HERSHEY_SIMPLEX, .32 * scale
    (width, height), _ = cv2.getTextSize(text, font, size, scale)
    x, y = point
    origin = (max(0, min(x, image.shape[1]-width-1)), max(height+1, y))
    cv2.putText(image, text, origin, font, size, (16, 21, 20), 3 * scale, cv2.LINE_AA)
    cv2.putText(image, text, origin, font, size, color, scale, cv2.LINE_AA)


def _turn_arrow(image, origin, junction, turn):
    h, w = image.shape[:2]
    x, y = junction
    x, y = max(1, min(w-2, x)), max(1, min(h-2, y))
    direction = -1 if turn == 'left' else 1
    end_x = max(1, min(w-2, x + direction * w//4))
    points = [origin, (x, y), (end_x, y)]
    if turn == 'u_turn':
        points.append((end_x, min(h-2, y+h//4)))
    cv2.polylines(image, [np.int32(points)], False, (16, 21, 20), 4, cv2.LINE_AA)
    cv2.polylines(image, [np.int32(points[:-1])], False, ROUTE, 2, cv2.LINE_AA)
    cv2.arrowedLine(image, *points[-2:], ROUTE, 2, cv2.LINE_AA, tipLength=.25)

import cv2
import numpy as np


def incoming_contour(contours):
    return max((c for c in contours if cv2.contourArea(c) > 8),
               key=lambda c: (c[:, 0, 1].max(), cv2.contourArea(c)), default=None)


class ContourFollower:
    """Follow the incoming contour toward a visible exit. Input is camera pixels only."""

    def __init__(self, camera, speed):
        self.camera = camera
        self.speed = speed
        self.lost = 0
        self.last_diff = 0.
        self.target = None

    def wheels(self, dark):
        self.target = None
        contours, _ = cv2.findContours(dark.astype(np.uint8), cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        h, w = dark.shape
        contour = incoming_contour(contours)
        if contour is not None:
            mask = cv2.drawContours(np.zeros_like(dark, np.uint8), [contour], 0, 1, -1)
            rows = np.flatnonzero((mask.sum(1) > 2) & (mask.sum(1) < .8*w))
            if rows.size:
                row = rows[len(rows)//4]
                col = round(np.flatnonzero(mask[row]).mean())
                self.target = (col, int(row))
                x, y = self.camera.side[row, col], self.camera.ahead[row, col]
                curvature = 2*x/(x*x+y*y)
                diff = curvature * 7.5  # half track width in cm
                self.last_diff = .7*self.last_diff + .3*diff
                self.lost = 0
                return 255*self.speed*np.array([1-diff, 1+diff]) / max(1., self.speed*(1+abs(diff)))
        self.lost += 1
        if self.lost <= 14 and abs(self.last_diff) > .45:
            turn = np.sign(self.last_diff)
            return 95 - 160*turn, 95 + 160*turn
        # At 30 Hz and 40 cm/s full scale, 42 frames at 100/255 cover 22 cm.
        return (100, 100) if self.lost <= 42 else (0, 0)


def square_corner(dark, row_width):
    h, w = dark.shape
    rows = np.flatnonzero(row_width > .48)
    if not rows.size or rows[0] < 6 or rows[-1] > h-16 or dark[:rows[0]-4].any():
        return None
    row = int(np.median(rows))
    cols = np.flatnonzero(dark[row])
    stem = np.flatnonzero(dark[-1])
    if not stem.size or abs(stem.mean() - w/2) > .2*w:
        return None
    if cols[0] == 0 and cols[-1] < .8*w:
        return row, -90
    if cols[-1] == w-1 and cols[0] > .2*w:
        return row, 90
    return None


def marked_crossing(dark, green, *, defer_clipped=False):
    # Require a real transverse band, then use its center rather than its clipped edge.
    rows = np.flatnonzero(dark.mean(axis=1) > .74)
    if not rows.size:
        return None
    row = int(np.median(rows))
    turn = marker_turn(dark, green, row)
    has_stem = dark[-1].any()
    if rows[0] < 4:
        # Keep following the stem until a visible marker can be acted on.
        return None if defer_clipped and turn and has_stem else (row, None)
    return row, turn if has_stem else None


def marker_turn(dark, green, crossing_row):
    sides = {side for _, _, side in green_markers(green, dark, crossing_row) if side}
    return 'u_turn' if len(sides) == 2 else next(iter(sides), None)


def green_markers(green, dark=None, crossing_row=None):
    for contour in cv2.findContours(green, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)[0]:
        m = cv2.moments(contour)
        if m['m00'] < 12:
            continue
        x, row = m['m10'] / m['m00'], round(m['m01'] / m['m00'])
        side = None
        if dark is not None and crossing_row is not None and row > crossing_row:
            tape = np.flatnonzero(dark[row])
            if tape.size:
                side = 'left' if x < tape[0] else 'right' if x > tape[-1] else None
        yield cv2.boundingRect(contour), (round(x), row), side

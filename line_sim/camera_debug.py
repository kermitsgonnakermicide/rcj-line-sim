"""Seeded camera degradation and text-free BGR camera annotations."""

import math

import cv2
import numpy as np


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


def overlay(frame, dark, green, right, left, target=None):
    """Return an annotated copy. Masks match the frame; target is an (x, y) pixel."""
    result = frame.copy()
    tint = result.copy()
    if dark is not None:
        tint[np.asarray(dark, dtype=bool)] = (255, 100, 0)
    if green is not None:
        tint[np.asarray(green, dtype=bool)] = (0, 255, 0)
    cv2.addWeighted(tint, .45, result, .55, 0, result)
    h, w = result.shape[:2]
    origin = (w // 2, h - 1)
    if target is not None:
        point = tuple(int(round(v)) for v in target)
        cv2.circle(result, point, 4, (0, 0, 255), 1, cv2.LINE_AA)
        cv2.line(result, origin, point, (0, 0, 255), 1, cv2.LINE_AA)
    elif right != 0 or left != 0:
        steering = (left - right) / max(abs(left), abs(right))
        direction = 1 if left + right >= 0 else -1
        end = (int(np.clip(origin[0] + steering * w / 4, 0, w - 1)),
               int(np.clip(origin[1] - direction * h / 4, 0, h - 1)))
        cv2.arrowedLine(result, origin, end, (0, 0, 255), 2, cv2.LINE_AA, tipLength=.3)
    return result

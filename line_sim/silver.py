"""Synthetic reflective entrance strip and ground-truth box proposals."""
import cv2
import numpy as np

SILVER_COURSE = 'synthetic-silver'
STRIP_X = 70.
STRIP_Y = 60.
STRIP_DEPTH = 2.5
STRIP_HALF_WIDTH = 15.
SCENES = ('flat', 'wrinkled', 'plain', 'glossy-tape', 'room-glare')


def strip_map(floor):
    annotated = floor.copy()
    x, y = round(10 * STRIP_X), round(10 * STRIP_Y)
    dx, dy = round(10 * STRIP_HALF_WIDTH), round(5 * STRIP_DEPTH)
    cv2.rectangle(annotated, (x-dx, y-dy), (x+dx, y+dy), (180, 170, 155), -1)
    return annotated


class SyntheticSilver:
    def __init__(self, camera, save_dir=None, *, detector=None, scene='flat'):
        try:
            from line_vision.config import NavConfig
            from robot.silver import SilverWatch
        except ModuleNotFoundError as exc:
            raise RuntimeError('silver fixtures require the robot checkout on PYTHONPATH') from exc
        self.camera = camera
        self.led_off = False
        self.box = None
        self.oracle = detector is None
        self.scene = scene
        self.watch = SilverWatch(self if self.oracle else detector, self, NavConfig(), save_dir)
        # Reflected LED images occupy a narrow range of viewing angles. They only
        # appear where those rays hit the strip, so the glints slide over the foil.
        lobes = [np.exp(-((camera.ray_side - side)/.05)**2
                        - ((camera.ray_forward - forward)/.065)**2)
                 for side, forward in [(-.20, .23), (0., .28), (.20, .23), (0., .41)]]
        self.specular = 235 * np.maximum.reduce(lobes)
        self.single_glint = 235 * lobes[1]

    def blank(self, off):
        self.led_off = off

    def predict(self, frame, confidence):
        # Deliberately use ground truth for the box. Only the light check is under test.
        return [] if self.box is None else [self.box]

    def render(self, floor, pose):
        frame = self.camera.frame(floor, pose)
        x, y = self.camera.floor_coordinates(pose)
        mask = (abs(x - STRIP_X) <= STRIP_HALF_WIDTH) & (abs(y - STRIP_Y) <= STRIP_DEPTH/2)
        if self.oracle:
            rows, cols = np.where(mask)
            self.box = (cols.min(), rows.min(), cols.max()+1, rows.max()+1, 1.) if rows.size else None
        ambient = 53 + 20 * np.sin(3 * self.camera.ray_forward)
        if self.led_off:
            frame = (frame * .36).astype(np.uint8)
            response = ambient
        else:
            frame = np.minimum(frame, 205)
            response = ambient + 45 + self.specular
        if self.scene == 'plain':
            return frame
        if self.scene == 'glossy-tape':
            response = ambient*.35 + (0 if self.led_off else self.single_glint*1.2)
        elif self.scene == 'room-glare':
            response = ambient + self.specular
        elif self.scene == 'persistent-glint' and self.led_off:
            response = ambient + self.single_glint
        elif self.scene == 'wrinkled':
            response = response + 35*np.sin(9*x+2*y)*np.sin(4*y)
        frame[mask] = np.clip(response[mask], 0, 255)[:, None]
        return frame

"""Measure closed-loop ticks, excluding startup, file I/O and Studio playback."""
from statistics import median
from timeit import repeat

import cv2

from line_sim.controller import create_controller
from line_sim.courses import course
from line_sim.engine import Camera, ideal_drive
from line_sim.skid import SkidPlant


def main():
    cv2.setNumThreads(1)
    floor, _, start, _ = course('slalom')
    camera = Camera(15, hfov=62.2)
    ticks = 150

    def drive(skid):
        controller = create_controller(camera, .6)
        with ideal_drive(start, 1., True) as (pose, step):
            if skid:
                plant = SkidPlant((*start, 0.))
                pose, step = plant.pose, plant.step
            for tick in range(ticks):
                step(*controller.update(camera.frame(floor, pose()), tick))
            return pose()

    for skid in (False, True):
        elapsed = median(repeat(lambda: drive(skid), number=5, repeat=7))
        print('skid' if skid else 'ideal', f'{5 * ticks / elapsed:.0f} ticks/s', drive(skid))


if __name__ == '__main__':
    main()

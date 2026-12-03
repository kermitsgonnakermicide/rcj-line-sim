"""Run the robot's NCNN silver detector and light check on synthetic video."""
import argparse
import hashlib
import json
from pathlib import Path

import cv2

from .camera_debug import CameraNoise
from .courses import course
from .engine import Camera
from .silver import SCENES, SILVER_COURSE, STRIP_Y, SyntheticSilver


class ProposalLog:
    def __init__(self, detector):
        self.detector = detector
        self.frames_with_box = 0
        self.best_score = None

    def predict(self, frame, threshold):
        boxes = self.detector.predict(frame, threshold)
        if len(boxes):
            self.frames_with_box += 1
            peak = max(float(box[4]) for box in boxes)
            self.best_score = peak if self.best_score is None else max(peak, self.best_score)
        return boxes


def trial(detector, floor, scene, noise, tilt, seed):
    proposals = ProposalLog(detector)
    light = SyntheticSilver(Camera(tilt, hfov=62.2), detector=proposals, scene=scene)
    camera_noise = CameraNoise(noise, seed)
    y = STRIP_Y + 16.
    checks = []
    for tick in range(120):
        frame = camera_noise.apply(light.render(floor, (70., y, 0.)), tick)
        ready = light.watch.update(frame, look=tick % 4 == 0)
        if light.watch.note:
            checks.append(light.watch.note)
        if light.watch.found:
            break
        if ready and not light.led_off:
            y -= .8  # 24 cm/s at 30 Hz; hold stationary during a light check.
        if y < STRIP_Y:
            break
    stage = ('confirmed' if light.watch.found else 'light check rejected' if checks else
             'no qualifying highlights' if proposals.frames_with_box else 'no box above threshold')
    return {'scene': scene, 'expected': scene in ('flat', 'wrinkled'), 'confirmed': light.watch.found, 'stage': stage,
            'noise': noise, 'tilt_deg': tilt, 'seed': seed, 'frames_with_box': proposals.frames_with_box,
            'best_score': proposals.best_score, 'checks': checks}


def stationary_check(detector, floor, scene):
    light = SyntheticSilver(Camera(15., hfov=62.2, resolution=(640, 480)), detector=detector, scene=scene)
    pose = (70., 66.375, 0.)
    lit = light.render(floor, pose)
    light.watch.update(lit)
    blanked = light.led_off
    if blanked:
        light.watch.update(lit, look=False)  # One stale lit frame after the blank command.
        light.watch.update(light.render(floor, pose), look=False)
    return {'scene': scene, 'blanked': blanked, 'confirmed': light.watch.found, 'check': light.watch.note}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--model', type=Path, default=Path('models/silver_96_ncnn_model'))
    parser.add_argument('--out', type=Path, default=Path('runs/silver-pixels/results.json'))
    args = parser.parse_args()
    from robot.balls import Detector

    cv2.setNumThreads(1)
    detector = Detector(args.model, 1)
    floor, *_ = course(SILVER_COURSE)
    cases = [(0., 15., 0), (1., 15., 7), (2., 15., 13), (1., 5., 7), (1., 25., 7)]
    runs = [trial(detector, floor, scene, noise, tilt, seed)
            for scene in SCENES for noise, tilt, seed in cases]
    stationary = [stationary_check(detector, floor, scene) for scene in ('flat', 'plain', 'persistent-glint')]
    tp = sum(run['confirmed'] and run['expected'] for run in runs)
    fp = sum(run['confirmed'] and not run['expected'] for run in runs)
    fn = sum(not run['confirmed'] and run['expected'] for run in runs)
    tn = len(runs)-tp-fp-fn
    summary = {'source': 'synthetic scripted approach; robot detector sees camera pixels only',
               'model': str(args.model), 'weights_sha256': hashlib.sha256((args.model/'model.ncnn.bin').read_bytes()).hexdigest(),
               'tp': tp, 'fp': fp, 'fn': fn, 'tn': tn,
               'precision': tp/(tp+fp) if tp+fp else None, 'recall': tp/(tp+fn)}
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps({'summary': summary, 'runs': runs, 'stationary': stationary}, indent=2)+'\n',
                        encoding='utf-8')
    print(json.dumps(summary, indent=2))


if __name__ == '__main__':
    main()

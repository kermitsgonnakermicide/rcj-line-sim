"""Reproducible parallel tile-course trials with per-case replay manifests."""
import argparse
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
import hashlib
import json
import os
from pathlib import Path
import random
from types import SimpleNamespace

import cv2
import numpy as np

from .__main__ import run
from .controller import DEFAULT_CONTROLLER
from .tiles import compile_course, generate_course, load_course


SEEDS = {'development': range(16), 'validation': range(1000, 1032)}
PROFILES = ('clean', 'exploratory')


def write_json(path, value):
    path.write_text(json.dumps(value, indent=2)+'\n', encoding='utf-8')


def case_for(seed, profile):
    rng = random.Random(f'line-sim-trial-v1:{seed}')
    course = generate_course(seed)
    settings = {'tilt': 15., 'hfov': 62.2, 'speed': .6, 'noise': 0., 'seed': rng.getrandbits(32)}
    if profile == 'exploratory':
        col, row = course['route'][0]['cell']
        course['start_pose'] = [(col+.5)*30 + rng.uniform(-1, 1), (row+.8)*30, rng.uniform(-8, 8)]
        settings.update(tilt=rng.uniform(10, 20), noise=rng.uniform(.75, 2.),
                        yaw_gain=rng.uniform(.75, 1.), hole_side=rng.uniform(-.35, .35))
    return {'course_seed': seed, 'profile': profile, 'course': course, 'settings': settings}


def run_case(case, engine, out, replay=False, controller_file=None):
    cv2.setNumThreads(1)
    name = f"{case['profile']}-{case['course_seed']}"
    compiled = compile_course(case['course'])
    args = SimpleNamespace(**case['settings'], engine=engine, out=out, view=False, summary_only=not replay,
                           controller_file=controller_file)
    result = run(name, args, compiled)
    root = out/name
    write_json(root/'case.json', {**case, 'controller': result['controller']})
    return {**result, 'profile': case['profile'], 'course_seed': case['course_seed'],
            'case': f'{name}/case.json'}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--split', choices=SEEDS, default='development')
    parser.add_argument('--profile', choices=PROFILES, default='clean')
    parser.add_argument('--controller-file', type=Path, help='run a trusted local Python controller')
    selection = parser.add_mutually_exclusive_group()
    selection.add_argument('--case', type=Path, help='rerun a saved case and render a replay')
    selection.add_argument('--course-seed', type=int, help='run a single seed with the selected profile')
    parser.add_argument('--engine', type=Path, help='use an external Luca simulator checkout instead of ideal drive')
    parser.add_argument('--out', type=Path, default=Path('runs/tile-benchmark'))
    parser.add_argument('--jobs', type=int, default=min(os.cpu_count() or 1, 4))
    args = parser.parse_args()
    if args.jobs < 1 or (args.course_seed is not None and args.course_seed < 0):
        parser.error('jobs must be positive and seed must be nonnegative')
    if args.case:
        cases = [load_course(args.case)]
    else:
        seeds = [args.course_seed] if args.course_seed is not None else SEEDS[args.split]
        cases = [case_for(seed, args.profile) for seed in seeds]
    saved = cases[0].pop('controller', DEFAULT_CONTROLLER)
    if not args.controller_file and saved != DEFAULT_CONTROLLER:
        parser.error('case used a different controller; pass --controller-file explicitly to replay it')
    args.out.mkdir(parents=True, exist_ok=True)
    write_json(args.out/'manifest.json', cases)
    digest = hashlib.sha256(json.dumps(cases, sort_keys=True).encode()).hexdigest()
    if args.jobs == 1 or len(cases) == 1:
        results = [run_case(case, args.engine, args.out, replay=bool(args.case), controller_file=args.controller_file)
                   for case in cases]
    else:
        with ProcessPoolExecutor(max_workers=min(args.jobs, len(cases))) as pool:
            jobs = [pool.submit(run_case, case, args.engine, args.out, controller_file=args.controller_file)
                    for case in cases]
            results = [job.result() for job in jobs]
    failures = [r for r in results if r['status'] != 'finished']
    report = {'manifest_sha256': digest, 'controller': results[0]['controller'],
              'trials': len(results), 'finished': len(results) - len(failures),
              'status_counts': Counter(r['status'] for r in results),
              'failure_cases': [r['case'] for r in failures],
              'p50_progress_pct': float(np.median([r['progress_pct'] for r in results])),
              'p95_rms_error_cm': round(float(np.percentile([r['rms_error_cm'] for r in results], 95)), 2)}
    write_json(args.out/'results.json', {'summary': report, 'runs': results})
    print(json.dumps(report, indent=2))
    return int(bool(failures))


if __name__ == '__main__':
    raise SystemExit(main())

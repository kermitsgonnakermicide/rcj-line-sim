import argparse
from concurrent.futures import ProcessPoolExecutor
import json
from pathlib import Path
from types import SimpleNamespace

import cv2

from .__main__ import run
from .tiles import compile_course


def finished(result):
    return result['status'] == 'finished' and result['goal_hold_s'] >= 5


def replay(job):
    path, output, controller_file = job
    cv2.setNumThreads(1)
    case = json.loads(path.read_text(encoding='utf-8'))
    previous = json.loads(path.with_name('result.json').read_text(encoding='utf-8'))
    settings = {**case['settings'], 'controller_file': controller_file}
    args = SimpleNamespace(**settings, out=output, view=False, trace=True, summary_only=True)
    result = run(path.parent.name, args, compile_course(case['course']))
    report = {**result, 'trial': case['id'], 'previous_finish': finished(previous), 'finish': finished(result)}
    trial = output / path.parent.name
    (trial / 'case.json').write_text(json.dumps(case, indent=2) + '\n', encoding='utf-8')
    (trial / 'result.json').write_text(json.dumps(report, indent=2) + '\n', encoding='utf-8')
    return report


def main():
    parser = argparse.ArgumentParser(description='Replay saved full courses and fail on any lost finish.')
    parser.add_argument('out', type=Path, help='new directory for candidate results')
    parser.add_argument('cohorts', type=Path, nargs='+', help='saved directories with case.json and result.json per trial')
    parser.add_argument('--jobs', type=int, default=1)
    parser.add_argument('--require-all', action='store_true', help='also fail on any course that still does not finish')
    parser.add_argument('--controller-file', type=Path, help='compare a trusted local Python controller')
    args = parser.parse_args()
    if args.out.exists():
        parser.error('output directory must not exist')
    if len({p.name for p in args.cohorts}) != len(args.cohorts):
        parser.error('cohort directory names must be distinct')
    cohorts = [(p, sorted(p.glob('trial-*/case.json'))) for p in args.cohorts]
    for path, cases in cohorts:
        if not cases or {p.parent for p in cases} != {p.parent for p in path.glob('trial-*/result.json')}:
            parser.error(f'{path}: each saved trial must have both case.json and result.json')

    failed = False
    with ProcessPoolExecutor(args.jobs) as pool:
        for cohort, cases in cohorts:
            output = args.out / cohort.name
            reports = list(pool.map(replay, ((case, output, args.controller_file) for case in cases)))
            losses = [r['trial'] for r in reports if r['previous_finish'] and not r['finish']]
            gains = [r['trial'] for r in reports if not r['previous_finish'] and r['finish']]
            count = sum(r['finish'] for r in reports)
            print(f'{cohort.name}: {count}/{len(reports)} finished; gained {gains}; lost {losses}', flush=True)
            (output / 'results.json').write_text(json.dumps(reports, indent=2) + '\n', encoding='utf-8')
            failed |= bool(losses) or (args.require_all and count != len(reports))
    return int(failed)


if __name__ == '__main__':
    raise SystemExit(main())

"""Validate a generated or authored course and optionally run a reference drive."""

import argparse
import json
from dataclasses import asdict
from pathlib import Path
from types import SimpleNamespace

import cv2

from .__main__ import run
from .competition import COMPETITION, fixed_course
from .tiles import compile_course, load_course, validate_course
from .verified import generate_competition_course, generate_verified_course


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument('--course', type=Path)
    source.add_argument('--seed', type=int)
    source.add_argument('--fixed', choices=COMPETITION, help='check a built-in Studio preset')
    parser.add_argument('--custom-tiles', type=Path, help='tile library JSON for generation')
    parser.add_argument('--competition', action='store_true', help='generate a Studio competition course with --seed')
    parser.add_argument('--save-course', type=Path)
    parser.add_argument('--preview', type=Path, help='save a top-down PNG of the validated course')
    parser.add_argument('--drive', choices=('ideal', 'skid'), help='require this reference drive to finish')
    parser.add_argument('--controller-file', type=Path, help='run a trusted local controller with --drive')
    parser.add_argument('--out', type=Path, default=Path('runs/course-check'))
    args = parser.parse_args()
    if args.custom_tiles and args.seed is None:
        parser.error('--custom-tiles needs --seed')
    if args.controller_file and not args.drive:
        parser.error('--controller-file needs --drive')
    if args.competition and (args.seed is None or args.custom_tiles):
        parser.error('--competition needs --seed and cannot be combined with --custom-tiles')
    try:
        if args.course:
            doc = load_course(args.course)
        elif args.fixed:
            doc = fixed_course(args.fixed)
        elif args.competition:
            doc = generate_competition_course(args.seed)
        else:
            library = load_course(args.custom_tiles) if args.custom_tiles else None
            doc = generate_verified_course(args.seed, library)
        report = validate_course(doc)
    except (OSError, ValueError) as exc:
        parser.error(str(exc))
    result = asdict(report)
    if (args.drive or args.preview) and report.geometry_valid and not report.rule_violations:
        compiled = compile_course(doc)
        if args.preview:
            preview = cv2.resize(compiled.floor, None, fx=.2, fy=.2, interpolation=cv2.INTER_AREA)
            if args.preview.suffix.lower() != '.png' or not cv2.imwrite(str(args.preview), preview):
                parser.error(f'cannot write PNG preview to {args.preview}')
        if args.drive:
            result['drive'] = run('reference', SimpleNamespace(
                skid=args.drive == 'skid', controller_file=args.controller_file,
                out=args.out, view=False, summary_only=True, trace=True, tilt=15., hfov=62.2, speed=.6), compiled)
    passed = report.geometry_valid and not report.rule_violations and (
        not args.drive or result.get('drive', {}).get('status') == 'finished')
    if passed and args.save_course:
        args.save_course.write_text(json.dumps(doc, indent=2) + '\n', encoding='utf-8')
    print(json.dumps({'passed': passed, **result}, indent=2))
    return int(not passed)


if __name__ == '__main__':
    raise SystemExit(main())

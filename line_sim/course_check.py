"""Validate a generated or authored course and optionally run a reference drive."""

import argparse
import json
from dataclasses import asdict
from pathlib import Path
from types import SimpleNamespace

from .__main__ import run
from .controller import VARIANTS
from .tiles import compile_course, load_course, validate_course
from .verified import generate_verified_course


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument('--course', type=Path)
    source.add_argument('--seed', type=int)
    parser.add_argument('--custom-tiles', type=Path, help='tile library JSON for generation')
    parser.add_argument('--save-course', type=Path)
    parser.add_argument('--drive', choices=('ideal', 'skid'), help='require this reference drive to finish')
    parser.add_argument('--controller', choices=VARIANTS, default='corner-gyro-arc-95')
    parser.add_argument('--out', type=Path, default=Path('runs/course-check'))
    args = parser.parse_args()
    if args.custom_tiles and args.seed is None:
        parser.error('--custom-tiles needs --seed')
    try:
        if args.course:
            doc = load_course(args.course)
        else:
            library = load_course(args.custom_tiles) if args.custom_tiles else None
            doc = generate_verified_course(args.seed, library)
        report = validate_course(doc)
    except (OSError, ValueError) as exc:
        parser.error(str(exc))
    result = asdict(report)
    if args.drive and report.geometry_valid and not report.rule_violations:
        result['drive'] = run('reference', SimpleNamespace(
            ideal=args.drive == 'ideal', skid=args.drive == 'skid', controller=args.controller,
            out=args.out, view=False, summary_only=True, trace=True, tilt=15., hfov=62.2, speed=.6),
            compile_course(doc))
    passed = report.geometry_valid and not report.rule_violations and (
        not args.drive or result.get('drive', {}).get('status') == 'finished')
    if passed and args.save_course:
        args.save_course.write_text(json.dumps(doc, indent=2) + '\n', encoding='utf-8')
    print(json.dumps({'passed': passed, **result}, indent=2))
    return int(not passed)


if __name__ == '__main__':
    raise SystemExit(main())

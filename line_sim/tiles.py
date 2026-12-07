"""Flat tile documents. The renderer and judge consume different parts of a course."""
from collections import Counter
from copy import deepcopy
from dataclasses import dataclass
import json
import math
from pathlib import Path
import random

import cv2
import numpy as np


PX_CM = 10
N, E, S, W = (.5, 0), (1, .5), (.5, 1), (0, .5)
C = (.5, .5)


@dataclass(frozen=True)
class Track:
    points: tuple
    gaps: tuple = ()  # fractional arc-length intervals, in travel order of points


@dataclass(frozen=True)
class Mark:
    at: tuple
    size_cm: tuple
    bgr: tuple


@dataclass(frozen=True)
class Tile:
    tracks: dict[str, Track]
    marks: tuple[Mark, ...] = ()
    classification: str = 'flat example'


def lane(*points, gaps=()):
    return Tile({'main': Track(points, gaps)})


quarter = tuple((1 - .5*math.cos(a), 1 - .5*math.sin(a)) for a in np.linspace(0, math.pi/2, 31))
s_curve = tuple((.5 + .12*math.sin(2*math.pi*t)*math.sin(math.pi*t), 1-t) for t in np.linspace(0, 1, 41))
LIBRARY = {
    'start': lane((.5, .8), N),
    'straight': lane(S, N),
    'corner': lane(S, C, E),
    'curve': lane(S, *quarter[1:-1], E),
    's-curve': lane(S, *s_curve[1:-1], N),
    'zigzag': lane(S, (.5,.83), (.72,.62), (.28,.38), (.5,.17), N),
    'gap': lane(S, N, gaps=((1/3, 2/3),)),
    'double-gap': lane(S, N, gaps=((.2,.37), (.58,.75))),
    'cross': Tile({k: Track((p, C)) for k, p in zip('nesw', (N, E, S, W))}),
    'green-right': Tile({k: Track((p, C)) for k, p in zip('nesw', (N, E, S, W))},
                        (Mark((.576, .576), (2.5, 2.5), (32, 170, 32)),)),
    't-junction': Tile({k: Track((p, C)) for k, p in zip('esw', (E, S, W))}),
    'cap': Tile({'main': Track((S, C))}, classification='diagnostic branch termination'),
    'goal': Tile({'main': Track((S, C))}, (Mark(C, (30, 2.5), (20, 25, 205)),)),
}
LIBRARY['green-left'] = Tile(LIBRARY['cross'].tracks, (Mark((.424,.576), (2.5,2.5), (32,170,32)),))
LIBRARY['u-turn'] = Tile(LIBRARY['t-junction'].tracks, LIBRARY['green-left'].marks + LIBRARY['green-right'].marks)


def ring_arc(a, b):
    return tuple((round(.5 + math.cos(t)/3, 9), round(.5 + math.sin(t)/3, 9))
                 for t in np.linspace(math.radians(a), math.radians(b), 1 + round(abs(b-a)/3)))


def ring_tile(kind):
    long = ring_arc(90, 360)
    short = ring_arc(90, 0)
    tracks = {'south': Track((S, long[0])), 'east': Track((long[-1], E)), 'long': Track(long)}
    south_left = Mark((.42, .913), (2.5, 2.5), (32, 170, 32))
    south_right = Mark((.58, .913), (2.5, 2.5), (32, 170, 32))
    east_above = Mark((.913, .42), (2.5, 2.5), (32, 170, 32))
    east_below = Mark((.913, .58), (2.5, 2.5), (32, 170, 32))
    if kind == 'complete':
        tracks['short'] = Track(short)
        marks = (south_right, east_below)
    elif kind == 'broken':
        tracks['short'] = Track(short, ((.28, .70),))
        marks = (south_left, east_above)
    else:
        # Omit the west-to-north quadrant and replace it with two radii.
        tracks['long'] = Track((*ring_arc(90, 180), C, *ring_arc(270, 360)))
        tracks['short'] = Track(short)
        marks = (south_left, east_above)
    return Tile(tracks, marks, classification='reference topology, original dimensions')


LIBRARY.update({name: ring_tile(kind) for name, kind in [('roundabout', 'complete'),
                                                       ('broken-roundabout', 'broken'), ('pac-man', 'pac-man')]})


def transform(points, turns, mirror):
    x, y = np.asarray(points, dtype=float).T
    if mirror:
        x = 1 - x
    for _ in range(turns):
        x, y = 1 - y, x
    return np.column_stack((x, y))


def arc_lengths(points):
    return np.r_[0., np.cumsum(np.linalg.norm(np.diff(points, axis=0), axis=1))]


def along(points, arc, distances):
    return np.column_stack([np.interp(distances, arc, axis) for axis in points.T])


def paint_track(floor, points, gaps, width):
    arc = arc_lengths(points)
    intervals = (0., *(v for interval in gaps for v in interval), 1.)
    for lo, hi in np.asarray(intervals).reshape(-1, 2) * arc[-1]:
        section = np.r_[lo, arc[(arc > lo) & (arc < hi)], hi]
        cv2.polylines(floor, [np.int32(np.rint(along(points, arc, section)*PX_CM))],
                      False, (24,)*3, width, cv2.LINE_AA)


@dataclass(frozen=True)
class CompiledCourse:
    floor: np.ndarray
    route: np.ndarray
    start: tuple[float, float, float]
    stations: tuple
    finish_index: int


def load_course(path: Path):
    return json.loads(path.read_text(encoding='utf-8'))


def _track_points(track, location):
    points = np.asarray(track.points, dtype=float)
    if (points.ndim != 2 or points.shape[1] != 2 or len(points) < 2
        or not np.all((points >= 0) & (points <= 1))
        or np.any(np.all(np.diff(points, axis=0) == 0, axis=1))):
        raise ValueError(f'invalid track {location}')
    gaps = [v for pair in track.gaps for v in pair]
    if any(len(pair) != 2 for pair in track.gaps) or not all(
        a < b for a, b in zip([0., *gaps], [*gaps, 1.])
    ):
        raise ValueError(f'gaps must be ordered interior intervals in {location}')
    return points


def _library(custom_tiles):
    library = dict(LIBRARY)
    for name, spec in custom_tiles.items():
        if name in library:
            raise ValueError(f'custom tile shadows built-in {name}')
        try:
            library[name] = Tile({k: Track(**track) for k, track in spec['tracks'].items()},
                                 tuple(Mark(**mark) for mark in spec.get('marks', ())),
                                 spec.get('classification', 'custom'))
        except (AttributeError, KeyError, TypeError) as exc:
            raise ValueError(f'invalid custom tile {name!r}: {exc}') from exc
    return library


def _is_red(bgr):
    return bgr[2] > 115 and max(bgr[:2]) <= 110


def _prepare_course(doc, library, *, verify=False):
    if doc['version'] != 1:
        raise ValueError('unsupported tile course version')
    cols, rows = doc['size']
    width, height = doc.get('tile_cm', (30, 30))
    if not all(type(n) is int and n > 0 for n in (cols, rows)) or not all(
        math.isfinite(n) and n > 0 for n in (width, height)
    ):
        raise ValueError('arena and tile dimensions must be positive')
    tape = doc.get('tape_cm', 1.8)
    if not math.isfinite(tape) or tape <= 0:
        raise ValueError('tape width must be positive')
    size = np.asarray([width, height])
    placements, tracks, marks, ports = set(), {}, [], Counter()
    tile_marks = {}
    for placement in doc['tiles']:
        col, row = cell = tuple(placement['cell'])
        if cell in placements or not (0 <= col < cols and 0 <= row < rows):
            raise ValueError(f'duplicate or out-of-bounds tile {cell}')
        if type(col) is not int or type(row) is not int:
            raise ValueError('tile cells must use integer coordinates')
        turns, mirror = placement.get('turns', 0), placement.get('mirror', False)
        if type(turns) is not int or not 0 <= turns < 4 or type(mirror) is not bool:
            raise ValueError('turns must be 0–3 and mirror must be boolean')
        name = placement['tile']
        if verify and (not isinstance(name, str) or name not in library):
            raise ValueError(f'unknown tile {name!r} at {cell}')
        tile = library[name]
        placements.add(cell)
        local_ports = set()
        for key, track in tile.tracks.items():
            points = _track_points(track, f'{key} in tile {cell}')
            xy = transform(points, turns, mirror)
            for x, y in xy[[0, -1]]:
                edges = [(dx, dy) for dx, dy, yes in [(-1,0,x == 0), (1,0,x == 1),
                                                       (0,-1,y == 0), (0,1,y == 1)] if yes]
                if len(edges) > 1:
                    raise ValueError(f'corner port is ambiguous in tile {cell}')
                if edges:
                    dx, dy = edges[0]
                    neighbor = (col+dx, row+dy)
                    local_ports.add((tuple(sorted((cell, neighbor))), round(col+x, 8), round(row+y, 8)))
            world = (xy + cell) * size
            if verify and np.any(np.diff(arc_lengths(world)) <= 0):
                raise ValueError(f'collapsed track {key} in tile {cell} after scaling')
            tracks[cell, key] = (world, track.gaps)
        ports.update(local_ports)
        tile_marks[cell] = []
        for mark in tile.marks:
            center = (transform([mark.at], turns, mirror)[0] + cell)*size
            extent = np.asarray(mark.size_cm[::1 if turns % 2 == 0 else -1])/2
            box = (center - extent, center + extent, tuple(mark.bgr))
            marks.append(box)
            tile_marks[cell].append(box)
    for (cells, x, y), count in ports.items():
        if count != 2:
            raise ValueError(f'unmatched tape port between {cells} at ({x}, {y})')

    traversals = []
    previous = None
    for traversal in doc['route']:
        cell = tuple(traversal['cell'])
        key = traversal.get('track', 'main')
        reverse = traversal.get('reverse', False)
        if verify:
            if len(cell) != 2 or any(type(v) is not int for v in cell) or type(reverse) is not bool:
                raise ValueError(f'route entry at {cell} needs an integer cell and boolean reverse')
            if not isinstance(key, str) or (cell, key) not in tracks:
                raise ValueError(f'route references missing track {key!r} at {cell}')
        points, gaps = tracks[cell, key]
        if reverse:
            points = points[::-1]
        if previous is not None and not np.allclose(previous, points[0], atol=1e-6, rtol=0):
            raise ValueError(f'route discontinuity at tile {cell}')
        traversals.append((cell, key, points, gaps, reverse))
        previous = points[-1]
    if not traversals:
        raise ValueError('route must have at least one traversal')
    red_marks = [(lo, hi) for lo, hi, color in tile_marks[cell] if _is_red(color)]
    if not red_marks:
        raise ValueError('last route tile must contain a red goal mark')
    if verify and not any(np.all((lo - 1e-6 <= previous) & (previous <= hi + 1e-6))
                          for lo, hi in red_marks):
        raise ValueError(f'route endpoint does not meet a red goal mark in tile {cell}')
    return (cols, rows), size, tape, tracks, marks, traversals


def compile_course(doc):
    (cols, rows), (width, height), tape, tracks, marks, traversals = _prepare_course(
        doc, _library(doc.get('custom_tiles', {})))
    parts, stations, length = [], [], 0
    for cell, _, points, _, _ in traversals:
        arc = arc_lengths(points)
        part = along(points, arc, np.arange(0., arc[-1], .5))
        if not stations or stations[-1][1] != cell:
            stations.append((length, cell))
        parts.append(part)
        length += len(part)
    route = np.vstack([*parts, points[-1]])
    start_xy = route[0]
    dx, dy = route[1] - start_xy
    start = tuple(doc.get('start_pose', (*start_xy, math.degrees(math.atan2(-dx, -dy)))))
    if len(start) != 3 or not all(map(math.isfinite, start)):
        raise ValueError('start_pose must be [x_cm, y_cm, heading_deg]')

    floor = np.full((round(rows*height*PX_CM), round(cols*width*PX_CM), 3), 245, np.uint8)
    for points, gaps in tracks.values():
        paint_track(floor, points, gaps, max(1, round(tape*PX_CM)))
    for a, b, color in marks:
        cv2.rectangle(floor, tuple(np.int32(np.rint(a*PX_CM))), tuple(np.int32(np.rint(b*PX_CM))), color, -1)
    # The axle stops behind the visible red strip. Require entry into its tile as well.
    finish_index = max(stations[-1][0], len(route) - 22)
    return CompiledCourse(floor, route, (*start[:2], math.radians(start[2])), tuple(stations), finish_index)


def generate_course(seed):
    rng = random.Random(seed)
    # Each switchback stays in its own row; no cell is used twice.
    x = rng.choice((1, 2, 3))
    cells = [(x, 10)]
    for y in reversed(range(10)):
        cells.append((x, y))
        if y in (8, 6, 4, 2):
            target = rng.choice([c for c in (1, 2, 3) if c != x])
            while x != target:
                x += 1 if target > x else -1
                cells.append((x, y))

    def port(origin, neighbor):
        return tuple(.5 + .5*(b-a) for a, b in zip(origin, neighbor))

    tiles = [{'cell': cells[0], 'tile': 'start'}]
    route = [{'cell': cells[0]}]
    for i, cell in enumerate(cells[1:-1], 1):
        a, b = (port(cell, neighbor) for neighbor in (cells[i-1], cells[i+1]))
        straight = all(u + v == 1 for u, v in zip(a, b))
        choices = ('straight', 's-curve', 'zigzag', 'gap', 'double-gap') if straight else ('corner', 'curve')
        name = rng.choice(choices)
        track = LIBRARY[name].tracks['main']
        for turns in range(4):
            ends = tuple(map(tuple, transform([track.points[0], track.points[-1]], turns, False)))
            if ends in ((a, b), (b, a)):
                tiles.append({'cell': cell, 'tile': name, 'turns': turns})
                route.append({'cell': cell, 'reverse': ends == (b, a)})
                break
        else:
            raise ValueError(f'no rotation of {name} connects {a} to {b}')
    tiles.append({'cell': cells[-1], 'tile': 'goal'})
    route.append({'cell': cells[-1]})
    return {'version': 1, 'size': [5, 11], 'tiles': tiles, 'route': route}


@dataclass(frozen=True)
class CourseValidationReport:
    geometry_errors: tuple[str, ...] = ()
    rule_violations: tuple[str, ...] = ()

    @property
    def geometry_valid(self) -> bool:
        return not self.geometry_errors

    @property
    def passes_checked_rules(self) -> bool | None:
        return not self.rule_violations if self.geometry_valid else None


class CourseValidationError(ValueError):
    def __init__(self, report: CourseValidationReport):
        self.report = report
        super().__init__('; '.join(report.geometry_errors))


def _finite_vector(value, length):
    return (isinstance(value, (tuple, list)) and len(value) == length
            and all(type(n) in (int, float) and math.isfinite(n) for n in value))


def _verified_library(custom_tiles):
    if not isinstance(custom_tiles, dict):
        raise ValueError('custom_tiles must be an object keyed by tile name')
    library = _library(custom_tiles)
    for name in custom_tiles:
        tile = library[name]
        if not isinstance(name, str) or not name or not tile.tracks:
            raise ValueError(f'custom tile {name!r} needs a name and at least one track')
        for key, track in tile.tracks.items():
            location = f'custom tile {name!r}, track {key!r}'
            if not isinstance(key, str) or not key or not all(_finite_vector(p, 2) for p in track.points):
                raise ValueError(f'invalid name or coordinates in {location}')
            if not all(_finite_vector(pair, 2) for pair in track.gaps):
                raise ValueError(f'invalid gap intervals in {location}')
            points = _track_points(track, location)
            on_edge = (points == 0) | (points == 1)
            if np.any(on_edge[[0, -1]].sum(axis=1) > 1):
                raise ValueError(f'corner port is ambiguous in {location}')
            if (on_edge[1:-1].any() or (len(points) == 2 and np.any(
                on_edge[0] & (points[0] == points[1])
            ))):
                raise ValueError(f'track may touch a tile edge only at its ports in {location}')
        for mark in tile.marks:
            if not (_finite_vector(mark.at, 2) and all(0 <= x <= 1 for x in mark.at)
                    and _finite_vector(mark.size_cm, 2) and min(mark.size_cm) > 0
                    and _finite_vector(mark.bgr, 3)
                    and all(type(c) is int and 0 <= c <= 255 for c in mark.bgr)):
                raise ValueError(f'invalid mark in custom tile {name!r}')
    return library


def _route_gap_rules(traversals):
    # Carry the straight painted approach across track and tile joins, but not turns or gaps.
    straight_tape, previous_direction = 0., None
    for cell, key, points, gaps, reverse in traversals:
        arc = arc_lengths(points)
        if reverse:
            gaps = [(1-hi, 1-lo) for lo, hi in reversed(gaps)]
        bounds = (0., *(v * arc[-1] for gap in gaps for v in gap), arc[-1])
        for i, (lo, hi) in enumerate(zip(bounds, bounds[1:])):
            cuts = np.r_[lo, arc[(lo < arc) & (arc < hi)], hi]
            steps = np.diff(along(points, arc, cuts), axis=0)
            lengths = np.linalg.norm(steps, axis=1)
            nonzero = lengths > 1e-8
            directions = steps[nonzero] / lengths[nonzero, None]
            distance = hi - lo
            if i % 2:
                location = f'tile {cell}, track {key!r}, gap {(i+1)//2}'
                if distance > 20 + 1e-6:
                    yield f'{location}: {distance:g} cm exceeds the 20 cm gap limit'
                if len(directions) and not np.allclose(directions, directions[0], atol=1e-6, rtol=0):
                    yield f'{location}: gap is not straight'
                if (not len(directions) or previous_direction is None
                    or not np.allclose(previous_direction, directions[0], atol=1e-6, rtol=0)
                    or straight_tape < 5 - 1e-6):
                    yield f'{location}: less than 5 cm of straight tape in the gap direction before the gap'
                straight_tape, previous_direction = 0., None
            else:
                for direction, length in zip(directions, lengths[nonzero]):
                    if previous_direction is None or not np.allclose(previous_direction, direction, atol=1e-6, rtol=0):
                        straight_tape = 0.
                    straight_tape += length
                    previous_direction = direction


def validate_course(doc) -> CourseValidationReport:
    """Report the first v1 geometry error, or check tile size, tape width and intended-route gaps.

    No rendering or simulation. Passing the checked rules does not certify RCJ compliance.
    """
    try:
        if not isinstance(doc, dict) or type(doc.get('version')) is not int or doc['version'] != 1:
            raise ValueError('expected a version-1 tile course object')
        for key in ('tiles', 'route'):
            if not isinstance(doc.get(key), (list, tuple)) or not all(isinstance(v, dict) for v in doc[key]):
                raise ValueError(f'{key} must be an array of objects')
        dims = doc.get('tile_cm', (30, 30))
        if not _finite_vector(dims, 2) or not _finite_vector([doc.get('tape_cm', 1.8)], 1):
            raise ValueError('tile_cm and tape_cm must use finite numbers')
        library = _verified_library(doc.get('custom_tiles', {}))
        with np.errstate(over='raise', invalid='raise'):
            arena, size, tape, _, _, traversals = _prepare_course(doc, library, verify=True)
            bounds = np.asarray(arena, dtype=float) * size
            if 'start_pose' in doc:
                pose = doc['start_pose']
                if not _finite_vector(pose, 3) or not np.all((0 <= np.asarray(pose[:2])) & (pose[:2] < bounds)):
                    raise ValueError('start_pose must be [x_cm, y_cm, heading_deg] inside the arena')
            violations = []
            if not np.allclose(size, 30, atol=1e-6, rtol=0):
                violations.append('tile dimensions must be 30 × 30 cm')
            if not 1 <= tape <= 2:
                violations.append('tape width must be 1–2 cm')
            violations.extend(_route_gap_rules(traversals))
    except (KeyError, TypeError, ValueError, OverflowError, FloatingPointError) as exc:
        return CourseValidationReport(geometry_errors=(str(exc),))
    return CourseValidationReport(rule_violations=tuple(violations))


def generate_verified_course(seed, custom_tiles=None):
    """Return a v1 document, or raise CourseValidationError if its geometry is invalid.

    Unmarked, single-main-track custom tiles can replace matching interior slots via rotation
    and reversal. Without custom tiles this returns the unchanged legacy seeded document.
    Use validate_course on the result for the separate, advisory rule checks.
    """
    doc = generate_course(seed)
    if custom_tiles is not None:
        try:
            library = _verified_library(custom_tiles)
        except (TypeError, ValueError, OverflowError) as exc:
            raise CourseValidationError(CourseValidationReport(geometry_errors=(str(exc),))) from exc
        rng = random.Random(seed)
        candidates = {}
        for name in sorted(custom_tiles):
            tile = library[name]
            if set(tile.tracks) == {'main'} and not tile.marks:
                pts = tile.tracks['main'].points
                for turns in range(4):
                    ends = tuple(map(tuple, transform([pts[0], pts[-1]], turns, False)))
                    candidates.setdefault(ends, {}).setdefault(name, (turns, False))
                    candidates.setdefault(ends[::-1], {}).setdefault(name, (turns, True))

        for placement, traversal in zip(doc['tiles'][1:-1], doc['route'][1:-1]):
            pts = library[placement['tile']].tracks['main'].points
            ends = tuple(map(tuple, transform([pts[0], pts[-1]], placement['turns'], False)))
            if traversal['reverse']:
                ends = ends[::-1]
            options = candidates.get(ends)
            if options:
                name = rng.choice([placement['tile'], *options])
                if name != placement['tile']:
                    turns, reverse = options[name]
                    placement.update(tile=name, turns=turns)
                    traversal['reverse'] = reverse
        if custom_tiles:
            doc['custom_tiles'] = deepcopy(custom_tiles)

    report = validate_course(doc)
    if not report.geometry_valid:
        raise CourseValidationError(report)
    return doc

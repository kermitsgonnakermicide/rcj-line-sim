"""Generate and verify flat v1 courses without rendering or driving them.

Geometry validity covers the document, placed tape ports, and ordered route to
a red goal. Passing the advisory rule checks does not certify official RCJ
compliance or establish that a physical robot can drive the course.
"""

from collections import defaultdict
from copy import deepcopy
import random

from .tiles import (CourseValidationError, CourseValidationReport, _verified_library,
                    transform, validate_course)

__all__ = ['CourseValidationError', 'CourseValidationReport', 'generate_verified_course', 'validate_course']

_WIDTH, _HEIGHT = 5, 11
_LANES = ('straight', 's-curve', 'zigzag', 'gap', 'double-gap', 'corner', 'curve')


def _layout(rng):
    # At most one horizontal segment per row, so no cell can be revisited.
    col = rng.randrange(_WIDTH)
    cells = [(col, _HEIGHT - 1)]
    switchbacks = set(rng.sample(range(1, _HEIGHT - 2), rng.randint(2, 4)))
    for row in reversed(range(_HEIGHT - 1)):
        cells.append((col, row))
        if row in switchbacks:
            target = rng.choice([x for x in range(_WIDTH) if x != col])
            while col != target:
                col += 1 if target > col else -1
                cells.append((col, row))
    return cells


def _port(cell, neighbor):
    return tuple(.5 + .5 * (b - a) for a, b in zip(cell, neighbor))


def _orientations(library, names):
    by_ports = defaultdict(dict)
    for name in names:
        tile = library[name]
        if len(tile.tracks) != 1 or tile.marks:
            continue
        key, track = next(iter(tile.tracks.items()))
        for turns in range(4):
            ends = tuple(map(tuple, transform([track.points[0], track.points[-1]], turns, False)))
            for reverse in (False, True):
                ports = ends[::-1] if reverse else ends
                by_ports[ports].setdefault(name, (key, turns, reverse))
    return by_ports


def generate_verified_course(seed, custom_tiles=None):
    """Return a structurally valid, seeded v1 course or raise CourseValidationError.

    An eligible custom tile is unmarked and has a single track whose endpoints
    can be oriented to match a slot's two edge midpoints. Include at least one
    eligible custom tile when any fit. Valid definitions that don't fit are
    retained in the document but not placed. The legacy generator is unchanged.
    """
    custom = {} if custom_tiles is None else custom_tiles
    try:
        library = _verified_library(custom)
    except (TypeError, ValueError, OverflowError) as exc:
        raise CourseValidationError(CourseValidationReport(geometry_errors=(str(exc),))) from exc

    rng = random.Random(seed)
    cells = _layout(rng)
    builtins = _orientations(library, _LANES)
    extras = _orientations(library, sorted(custom))
    slots = [(_port(cell, before), _port(cell, after))
             for before, cell, after in zip(cells, cells[1:], cells[2:])]
    eligible = [i for i, ports in enumerate(slots) if extras.get(ports)]
    custom_slot = rng.choice(eligible) if eligible else None

    tiles = [{'cell': list(cells[0]), 'tile': 'start'}]
    route = [{'cell': list(cells[0])}]
    for i, (cell, ports) in enumerate(zip(cells[1:-1], slots)):
        options = extras[ports] if i == custom_slot else {**builtins[ports], **extras.get(ports, {})}
        name = rng.choice(list(options))
        key, turns, reverse = options[name]
        tiles.append({'cell': list(cell), 'tile': name, 'turns': turns})
        route.append({'cell': list(cell), 'track': key, 'reverse': reverse})
    tiles.append({'cell': list(cells[-1]), 'tile': 'goal'})
    route.append({'cell': list(cells[-1])})
    doc = {'version': 1, 'size': [_WIDTH, _HEIGHT], 'tiles': tiles, 'route': route}
    if custom:
        doc['custom_tiles'] = deepcopy(custom)

    report = validate_course(doc)
    if not report.geometry_valid:
        raise CourseValidationError(report)
    return doc

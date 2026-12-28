"""Generate and verify flat v1 courses without rendering or driving them.

Geometry validity covers the document, placed tape ports, and ordered route to
a red goal. Passing the advisory rule checks does not certify official RCJ
compliance or establish that a physical robot can drive the course.
"""

from collections import defaultdict
from copy import deepcopy
import random

from .tiles import (
    E, N, S, W, CourseValidationError, CourseValidationReport,
    _LANES, _custom_orientations, _slots, validate_course,
)

__all__ = ['CourseValidationError', 'CourseValidationReport', 'generate_competition_course',
           'generate_verified_course', 'validate_course']

_WIDTH, _HEIGHT = 5, 11
COMPETITION_SIZE = (14, 12)
_STEPS = ((0, -1), (1, 0), (0, 1), (-1, 0))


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


def _competition_layout(rng):
    width, height = COMPETITION_SIZE
    # Never reuse an edge. Entering a previously visited cell forces the
    # remaining exit, so every junction belongs to the start-to-goal trail.
    for _ in range(1000):
        x, y = rng.randrange(2, width - 2), height - 2
        cells = [(x, y)]
        used = defaultdict(list)
        target = rng.randint(48, 61)
        while True:
            choices = []
            for d, (dx, dy) in enumerate(_STEPS):
                nxt = x + dx, y + dy
                if (d not in used[x, y] and nxt != cells[0]
                        and 1 <= nxt[0] < width - 1 and 1 <= nxt[1] < height - 1):
                    choices.append(d)
            if not choices:
                break
            d = rng.choice(choices) if len(cells) > 1 else 0
            used[x, y].append(d)
            dx, dy = _STEPS[d]
            x, y = x + dx, y + dy
            cells.append((x, y))
            used[x, y].append((d + 2) % 4)
            if len(used) >= target and len(used[x, y]) == 1:
                break
        if len(used) < target or len(used[x, y]) != 1:
            continue
        kinds = {abs(arms[0] - arms[1]) == 2 for arms in used.values() if len(arms) == 4}
        if len(kinds) == 2:
            return cells, used
    raise CourseValidationError(CourseValidationReport(geometry_errors=('no connected competition trail',)))


def generate_competition_course(seed):
    """Build one flat trail with straight crossings and marked turns."""
    rng = random.Random(seed)
    cells, arms = _competition_layout(rng)
    tiles = [{'cell': list(cells[0]), 'tile': 'start'}]
    route = [{'cell': list(cells[0])}]
    for cell, ports in _slots(cells):
        if len(arms[cell]) == 4:
            entry, exit_arm = map((N, E, S, W).index, ports)
            straight = abs(entry - exit_arm) == 2
            # The unrotated green quadrants connect S-E and N-W.
            turns = 0 if straight or {entry, exit_arm} in ({1, 2}, {0, 3}) else 1
            if entry == arms[cell][0]:
                tiles.append({'cell': list(cell), 'tile': 'cross' if straight else 'green-pair', 'turns': turns})
            for arm, reverse in ((entry, False), (exit_arm, True)):
                route.append({'cell': list(cell), 'track': 'nesw'[(arm - turns) % 4], 'reverse': reverse})
        else:
            options = _LANES[ports]
            name = rng.choice(list(options))
            _, turns, reverse = options[name]
            tiles.append({'cell': list(cell), 'tile': name, 'turns': turns})
            route.append({'cell': list(cell), 'reverse': reverse})
    turns = (arms[cells[-1]][0] + 2) % 4
    tiles.append({'cell': list(cells[-1]), 'tile': 'goal', 'turns': turns})
    route.append({'cell': list(cells[-1])})
    doc = {'version': 1, 'size': list(COMPETITION_SIZE), 'tape_cm': 2, 'tiles': tiles, 'route': route}
    report = validate_course(doc)
    if not report.passes_checked_rules:
        raise CourseValidationError(report)
    return doc


def generate_verified_course(seed, custom_tiles=None):
    """Place at least one unmarked, single-track custom tile if any fit the route.

    Keep unused definitions in the document. Raise CourseValidationError for invalid geometry.
    """
    custom = {} if custom_tiles is None else custom_tiles
    extras = _custom_orientations(custom)

    rng = random.Random(seed)
    cells = _layout(rng)
    slots = list(_slots(cells))
    eligible = [cell for cell, ports in slots if ports in extras]
    custom_cell = rng.choice(eligible) if eligible else None

    tiles = [{'cell': list(cells[0]), 'tile': 'start'}]
    route = [{'cell': list(cells[0])}]
    for cell, ports in slots:
        options = extras[ports] if cell == custom_cell else _LANES[ports] | extras.get(ports, {})
        name = rng.choice(list(options))
        key, turns, reverse = options[name]
        tiles.append({'cell': list(cell), 'tile': name, 'turns': turns})
        route.append({'cell': list(cell), 'track': key, 'reverse': reverse})
    tiles.append({'cell': list(cells[-1]), 'tile': 'goal'})
    route.append({'cell': list(cells[-1])})
    doc = {'version': 1, 'size': [_WIDTH, _HEIGHT],
           'tiles': tiles, 'route': route}
    if custom:
        doc['custom_tiles'] = deepcopy(custom)

    report = validate_course(doc)
    if not report.geometry_valid:
        raise CourseValidationError(report)
    return doc

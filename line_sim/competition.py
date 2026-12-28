"""Fixed tile presets and the legacy competition benchmark maps."""
import json
from importlib.resources import files

import cv2
import numpy as np


COMPETITION = ('competition-ring', 'competition-broken')
LEGACY_COMPETITION = tuple(f'legacy-{name}' for name in COMPETITION)


def green_marker(floor, x, y, dx, dy):
    """Draw in the signed quadrant of a junction given in cm (one pixel per mm)."""
    # OpenCV thickness 18 covers the center pixel and nine pixels on each side.
    # Extend both tangent edges under the full square even where the tape curves away.
    quadrant = floor[10*y::dy, 10*x::dx]
    edge, size = 10, 25
    quadrant[:edge, :edge+size] = 24
    quadrant[:edge+size, :edge] = 24
    quadrant[edge:edge+size, edge:edge+size] = (32, 170, 32)


def fixed_course(name):
    if name not in COMPETITION:
        raise ValueError(f'Unknown fixed competition course: {name}')
    return json.loads(files('line_sim').joinpath('presets', f'{name}.json').read_text(encoding='utf-8'))


def course_plan(floor, route, stations):
    scale = 660/floor.shape[1]
    map_view = cv2.resize(floor, (660, round(floor.shape[0]*scale)), interpolation=cv2.INTER_AREA)
    plan = cv2.copyMakeBorder(map_view, 42, 14, 14, 345, cv2.BORDER_CONSTANT, value=(255,)*3)
    title = f'{floor.shape[1]//10} x {floor.shape[0]//10} cm  /  30 cm reference grid'
    cv2.putText(plan, title, (14, 28),
                cv2.FONT_HERSHEY_SIMPLEX, .7, (35,)*3, 1, cv2.LINE_AA)
    cv2.putText(plan, 'Route order', (702, 32), cv2.FONT_HERSHEY_SIMPLEX, .72, (35,)*3, 2, cv2.LINE_AA)
    for n, (index, label) in enumerate(stations, 1):
        x, y = np.rint(route[index]*10*scale).astype(int)
        dx = 26 if n % 2 else -26
        dy = -30 if n == 8 else 0
        anchor = (x+14, y+42)
        badge = (anchor[0]+dx, anchor[1]+dy)
        cv2.line(plan, anchor, badge, (155, 76, 21), 1, cv2.LINE_AA)
        cv2.circle(plan, badge, 11, (155, 76, 21), -1, cv2.LINE_AA)
        cv2.putText(plan, str(n), (badge[0]-(4 if n < 10 else 8), badge[1]+4),
                    cv2.FONT_HERSHEY_SIMPLEX, .42, (255,)*3, 1, cv2.LINE_AA)
        cv2.putText(plan, f'{n:2}. {label}', (702, 70+30*(n-1)),
                    cv2.FONT_HERSHEY_SIMPLEX, .47, (35,)*3, 1, cv2.LINE_AA)
    return plan


def legacy_competition_course(name):
    broken = name == 'legacy-competition-broken'
    floor = np.full((4800, 3900, 3), 245, np.uint8)
    for seam in range(300, floor.shape[0], 300):
        floor[seam, :] = 187
    for seam in range(300, floor.shape[1], 300):
        floor[:, seam] = 187
    route, stations = [], []

    def tape(points):
        pixels = np.int32(np.round(np.asarray(points)*10))
        cv2.polylines(floor, [pixels], False, (24,)*3, 18, cv2.LINE_AA)

    def leg(label, points):
        stations.append((len(route), label))
        points = np.asarray(points, float)
        for a, b in zip(points, points[1:]):
            count = max(1, int(np.ceil(2*np.linalg.norm(b-a))))
            route.extend(np.linspace(a, b, count, endpoint=False))
        tape(points)

    def arc(x, y, radius, first, last):
        angles = np.deg2rad(np.linspace(first, last, int(abs(last-first)/2)+1))
        return np.column_stack((x+radius*np.cos(angles), y+radius*np.sin(angles)))

    start = (45., 455.)
    leg('Undulating opening straight', [(45+12*(1-np.cos(t)),455-130*t/(2*np.pi))
                                        for t in np.linspace(0, 2*np.pi, 184)])
    leg('Start and tape gaps', [(45, 325), (45, 225)])
    leg('Triangle-wave zigzag', [(45, 225), (45, 211), (66, 223), (66, 184),
                                (45, 196), (45, 165)])
    leg('Roundabout approach', [(45, 165), (45, 145)])
    # The two spurs meet the ring radially. The broken version removes the unused quadrant.
    if broken:
        leg('Broken roundabout, long arc', arc(45, 135, 10, 90, 360))
        tape(arc(45, 135, 10, 0, 27))
        tape(arc(45, 135, 10, 65, 90))
    else:
        leg('Complete roundabout, short arc', arc(45, 135, 10, 90, 0))
        tape(arc(45, 135, 10, 0, -270))
    leg('Unmarked crossing and far-side green', [(55, 135), (135, 135)])
    side = -1 if broken else 1
    green_marker(floor, 45, 145, side, 1)
    green_marker(floor, 55, 135, 1, side)
    tape([(90, 120), (90, 150)])
    green_marker(floor, 90, 135, 1, 1)
    tape([(135, 135), (165, 135)])
    leg('Green left and Pac-Man approach', [(135, 135), (135, 85)])
    green_marker(floor, 135, 135, -1, -1)
    # Rosslight's three-quarter tile closes the missing quadrant through the center.
    leg('Pac-Man through the V mouth', [*arc(135, 75, 10, 90, 180), (135, 75),
                                      *arc(135, 75, 10, -90, 0)])
    tape(arc(135, 75, 10, 0, 90))
    leg('Pac-Man exit', [(145, 75), (165, 75)])
    green_marker(floor, 135, 85, -1, 1)
    green_marker(floor, 145, 75, 1, -1)
    t = np.linspace(0, np.pi, 90)
    leg('S bend', np.column_stack((165+45*t/np.pi, 75+15*(1-np.cos(t))/2)))
    leg('Square corner and dead-end approach', [(210, 90), (225, 90), (225, 255)])
    tape([(210, 255), (240, 255)])
    leg('Double-green U-turn and retrace', [(225, 255), (225, 195)])
    leg('Green exit to hairpin', [(225, 195), (270, 195)])
    for side in (-1, 1):
        green_marker(floor, 225, 255, side, -1)
    green_marker(floor, 225, 195, 1, 1)
    leg('Hairpin', arc(270, 180, 15, 90, -90))
    leg('Reflex approach', [(270, 165), (255, 165), (255, 110)])
    leg('150 degree fold', [(255, 110), (273, 141), (302, 124), (302, 60)])
    leg('Final turns and red goal', [(302, 60), (345, 60), (345, 210)])
    route.append((345, 210))
    floor[2088:2113, 3300:3600] = (20, 25, 205)
    for y, length in ((260, 5), (235, 15 if broken else 10)):
        floor[10*y:10*(y+length), 435:465] = 245
    floor[1540:1740, 2235:2265] = 245

    route = np.asarray(route)
    if broken:
        floor = np.ascontiguousarray(floor[:, ::-1])
        route[:, 0] = (floor.shape[1]-1)/10 - route[:, 0]
        start = tuple(route[0])
        stations = [(index, label.replace('Green left', 'Green right')) for index, label in stations]
    return floor, route, start, stations

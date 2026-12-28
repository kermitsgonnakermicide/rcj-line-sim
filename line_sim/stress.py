import cv2
import numpy as np

from .competition import green_marker

STRESS = (
    'sharp-left-120', 'sharp-right-120', 'reflex-left-150', 'reflex-right-150',
    'circle-6', 'circle-10', 'circle-15', 'circle-20',
    'pacman-10', 'pacman-12', 'pacman-15', 'pacman-20',
    'zigzag-90', 'zigzag-120', 'green-skips',
)


def stress_course(name):
    floor = np.full((2000, 1800, 3), 245, np.uint8)
    start = (90., 155.)
    peak = (90., 105.)
    if name.startswith(('sharp-', 'reflex-')):
        _, side, degrees = name.split('-')
        angle = np.deg2rad(int(degrees))
        direction = np.array([np.sin(angle) * (-1 if side == 'left' else 1), -np.cos(angle)])
        points = [start, peak, peak + 55 * direction]
    elif name.startswith('circle-'):
        radius = int(name.split('-')[1])
        phi = np.linspace(0, np.deg2rad(270), 181)
        arc = np.column_stack((90 + radius*(1-np.cos(phi)), 105 - radius*np.sin(phi)))
        points = [start, *arc, arc[-1] + (-45, 0)]
    elif name.startswith('pacman-'):
        radius = int(name.split('-')[1])
        phi = np.linspace(0, 1.5*np.pi, 181)
        arc = np.column_stack((90 + radius*(np.cos(phi)-1), 105 - radius*np.sin(phi)))
        points = [start, *arc, (90-radius, 105), (146, 105)]
    elif name.startswith('zigzag-'):
        angle = np.deg2rad(int(name.split('-')[1]))
        points = [np.array(start), np.array(peak)]
        for heading in (angle, 0, -angle, 0, angle, 0):
            length = 33 if heading == 0 and angle > np.pi/2 else 24
            points.append(points[-1] + length*np.array([np.sin(heading), -np.cos(heading)]))
    else:
        points = [start, (90, 46), (150, 46)]
        # Two after-crossing markers, then a real right turn.
        for y in (118, 84, 46):
            cv2.line(floor, (720,10*y), (1500 if y == 46 else 1080,10*y), (25,)*3, 18)
        cv2.line(floor, (900,460), (900,220), (25,)*3, 18)

    points = np.asarray(points)
    cv2.polylines(floor, [np.int32(np.round(10*points))], False, (25,)*3, 18, cv2.LINE_AA)
    if name == 'green-skips':
        green_marker(floor, 90, 118, -1, -1)
        green_marker(floor, 90, 84, 1, -1)
        green_marker(floor, 90, 46, 1, 1)
    route = [np.linspace(a, b, max(1, int(np.ceil(np.linalg.norm(b-a)*2))), endpoint=False)
             for a, b in zip(points, points[1:])]
    return floor, np.vstack([*route, points[-1:]]), start, []

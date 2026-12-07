import cv2
import numpy as np

from .competition import LEGACY_COMPETITION, legacy_competition_course
from .stress import STRESS, stress_course

DEMO_COURSES = ('offset-straight', 'slalom')
STANDARD_COURSES = (*DEMO_COURSES, 'broken-tape', 'green-left', 'green-right',
                    'square-left', 'square-right', 'endurance')


def endurance():
    floor = np.full((3600, 3600, 3), 245, np.uint8)
    for seam in range(300, 3600, 300):
        floor[seam:seam+2] = 175
        floor[:, seam:seam+2] = 175
    route, stations = [], []

    def section(label, points):
        stations.append((len(route), label))
        points = np.asarray(points, float)
        for a, b in zip(points, points[1:]):
            route.extend(np.linspace(a, b, max(1, int(np.ceil(np.linalg.norm(b-a)*2))), endpoint=False))
        cv2.polylines(floor, [np.int32(np.round(points*10))], False, (24,)*3, 18, cv2.LINE_AA)

    def stripe(a, b):
        cv2.line(floor, tuple(np.multiply(a, 10)), tuple(np.multiply(b, 10)), (24,)*3, 18)

    def marker(x, y):
        x, y = round(10*x), round(10*y)
        floor[y-12:y+13, x-12:x+13] = (32, 170, 32)

    section('offset start and 5 cm gap', [(45,333), (45,290)])
    t = np.linspace(0, 2*np.pi, 181)
    section('S bends', np.column_stack((45+15*(1-np.cos(t)), 290-100*t/(2*np.pi))))
    section('unmarked crossing and green right', [(45,190),(45,130)])
    section('10 and 20 cm gaps', [(45,130),(190,130)])
    section('green left at T', [(190,130),(230,130)])
    section('ignore far-side green', [(230,130),(230,91)])
    section('double green dead end', [(230,91),(230,35)])
    section('retrace to green left', [(230,35),(230,91)])
    section('exit retraced stem', [(230,91),(290,91)])
    t = np.linspace(0, np.pi/2, 61)
    section('tight quarter circle', np.column_stack((290+13*np.sin(t),104-13*np.cos(t))))
    section('repeated gaps before bend', [(303,104),(303,205)])
    t = np.linspace(0, np.pi, 121)
    section('180 degree hairpin', np.column_stack((283+20*np.cos(t),205+20*np.sin(t))))
    section('close parallel return', [(263,205),(263,172)])
    t = np.linspace(0, np.pi/2, 61)
    section('opposite bend', np.column_stack((247+16*np.cos(t),172-16*np.sin(t))))
    section('tile seams and specks to goal', [(247,156),(105,156)])
    route.append((105,156))
    floor[3050:3100,430:470] = 245
    for x, length in [(80,10), (135,20)]:
        floor[1285:1315,10*x:10*(x+length)] = 245
    for y, length in [(158,5),(173,8),(190,7)]:
        floor[10*y:10*(y+length),3015:3045] = 245
    stripe((30,175),(65,175))
    stripe((30,130),(45,130))
    stripe((45,107),(45,130))
    marker(47.25,132.25)
    stripe((230,130),(230,146))
    marker(227.75,127.75)
    stripe((212,91),(230,91))
    marker(232.25,88.75)
    stripe((213,35),(246,35))
    for x in (227.75,232.25):
        marker(x,37.25)
    rng = np.random.default_rng(15)
    for x,y in rng.integers((1250,1500),(2450,1620),size=(160,2)):
        cv2.circle(floor,(int(x),int(y)),2,(45,)*3,-1)
    floor[1410:1710,1040:1065] = (20,25,205)
    return floor, np.asarray(route), (46.,333.), stations


def course(name):
    if name in LEGACY_COMPETITION:
        return legacy_competition_course(name)
    if name in STRESS:
        return stress_course(name)
    if name == 'endurance':
        return endurance()
    floor = np.full((1500, 1400, 3), 245, np.uint8)
    y = np.arange(132., 13., -.5)
    x = np.full_like(y, 70.)
    if name == 'slalom':
        x += 10 * (1 - np.cos((132-y) / 12))
    path = np.stack((x, y), axis=-1)
    cv2.polylines(floor, [np.int32(path*10)], False, (25,)*3, 18, cv2.LINE_AA)
    if name == 'broken-tape':
        for cy in (97, 74, 55):
            floor[cy*10:(cy+3)*10] = 245
    if name.startswith('green-'):
        side = -1 if name == 'green-left' else 1
        cv2.line(floor, (170, 780), (1230, 780), (25,)*3, 18)
        cx = 700 + side*23
        cv2.rectangle(floor, (cx-9, 793), (cx+9, 811), (30, 180, 30), -1)
        path = np.vstack((path[y >= 78], np.stack((np.arange(70, 70+side*54, side*.5),
                                                   np.full(108, 78.)), axis=-1)))
    if name.startswith('square-'):
        side = -1 if name == 'square-left' else 1
        path = np.vstack((path[y >= 78], np.column_stack((70 + side*np.arange(.5, 54, .5), np.full(107, 78)))))
        floor[:] = 245
        cv2.polylines(floor, [np.int32(path*10)], False, (25,)*3, 18, cv2.LINE_AA)
    return floor, path, (71.4 if name == 'offset-straight' else 70., 132.), []

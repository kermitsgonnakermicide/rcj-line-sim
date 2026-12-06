"""Run redesign courses against Luca's simulator without accessing hardware."""
import argparse
import csv
import json
import math
import time
from contextlib import nullcontext
from dataclasses import asdict, dataclass, fields
from pathlib import Path

import cv2
import numpy as np

from .camera_debug import LIGHTING, ArenaLighting, CameraNoise, overlay
from .competition import COMPETITION, LEGACY_COMPETITION, course_plan, fixed_course
from .controller import CONTROL_HZ, GYRO_VARIANTS, VARIANTS, Controller
from .courses import STANDARD_COURSES, course
from .engine import Camera, drive_commands, drivetrain, ideal_drive
from .gyro import GyroSettings, SimGyro
from .plugin import load_controller
from .silver import SILVER_COURSE, STRIP_DEPTH, STRIP_Y, SyntheticSilver, strip_map
from .skid import SkidParams, SkidPlant
from .stress import STRESS
from .tiles import compile_course, load_course


def skid_drive(start, params, yaw_gain, allow_reverse):
    plant = SkidPlant((*start, 0.) if len(start) == 2 else start, params)

    def step(right, left):
        plant.step(*drive_commands(right, left, yaw_gain, allow_reverse))

    return nullcontext((plant.pose, step))


def gyro_settings(args):
    settings = GyroSettings(**{field.name: value for field in fields(GyroSettings)
                               if (value := getattr(args, f'gyro_{field.name}', None)) is not None})
    if (settings != GyroSettings() and not getattr(args, 'controller_file', None)
            and getattr(args, 'controller', 'baseline') not in GYRO_VARIANTS):
        raise ValueError('gyro settings require a gyro controller')
    return settings


@dataclass(frozen=True)
class TickFrame:
    tick: int
    pose: tuple
    progress_pct: float
    error_cm: float
    wheels: tuple
    raw: np.ndarray
    overlay: np.ndarray


def run(name, args, compiled=None, *, on_tick=None, wait_tick=None):
    gyro_config = gyro_settings(args)
    if compiled is None and name in COMPETITION:
        compiled = compile_course(fixed_course(name))
    if compiled is None:
        floor, route, start, stations = course(name)
        finish_index = len(route) - 22
    else:
        floor, route, start, stations = compiled.floor, compiled.route, compiled.start, compiled.stations
        finish_index = compiled.finish_index
    root = args.out.resolve() / name
    root.mkdir(parents=True, exist_ok=True)
    path = root / 'map.png'
    map_image = strip_map(floor) if name == SILVER_COURSE else floor
    cv2.imwrite(str(path), map_image)
    if compiled is None and name in LEGACY_COMPETITION:
        cv2.imwrite(str(root / 'plan.png'), course_plan(floor, route, stations))
    hole_back = getattr(args, 'hole_back', 2.)
    hole_side = getattr(args, 'hole_side', 0.)
    lens_height = getattr(args, 'lens_height', 3.)
    camera = Camera(args.tilt, lens_height, hfov=args.hfov, hole_back=hole_back, hole_side=hole_side)
    yaw_gain = getattr(args, 'yaw_gain', 1.)
    allow_reverse = not getattr(args, 'no_reverse', False)
    skid = getattr(args, 'skid', False)
    skid_params = SkidParams(**getattr(args, 'skid_settings', {})) if skid else None
    record = not getattr(args, 'summary_only', False)
    overlay_scale = getattr(args, 'overlay_scale', 1)
    save_trace = getattr(args, 'trace', False)
    collect_trace = compiled is not None or save_trace
    silver = SyntheticSilver(camera, root if record else None) if compiled is None and name == SILVER_COURSE else None
    silver_checks = []
    noise = CameraNoise(getattr(args, 'noise', 0.), getattr(args, 'seed', 0))
    lighting = ArenaLighting(getattr(args, 'lighting', 'nominal'), noise.seed)

    def render_frame(pose, tick):
        image = silver.render(floor, pose) if silver else camera.frame(floor, pose)
        if lighting.profile != 'nominal':
            image = lighting.apply(image, *camera.floor_coordinates(pose))
        return noise.apply(image, tick)

    variant = getattr(args, 'controller', 'baseline')
    plugin = getattr(args, 'controller_file', None)
    controller = load_controller(plugin, camera, args.speed) if plugin else Controller(camera, args.speed, variant)
    if gyro_config != GyroSettings() and not controller.gyro:
        raise ValueError('controller must request gyro readings to use gyro settings')
    gyro = SimGyro(gyro_config) if controller.gyro else None
    trail, compute, snapshots, tracking, trace = [], [], [], [], []
    status, index = 'timeout', 0
    scale = min(420/floor.shape[1], 600/floor.shape[0]) if compiled is not None else 420/floor.shape[1]
    overview = None
    if args.view or record:
        overview = cv2.resize(map_image, (max(1, round(scale*floor.shape[1])), max(1, round(scale*floor.shape[0]))))
        if overview.shape[0] < 240:
            overview = cv2.copyMakeBorder(overview, 0, 240-overview.shape[0], 0, 0, cv2.BORDER_CONSTANT,
                                          value=(245,)*3)
    stride = 15 if stations else 6
    required_hold = 151 if compiled is not None else 150
    camera_view = junction_view = None
    if skid:
        plant = 'skid'
        drive = skid_drive(start, skid_params, yaw_gain, allow_reverse)
    elif getattr(args, 'ideal', False):
        plant = 'ideal'
        drive = ideal_drive(start, yaw_gain, allow_reverse)
    else:
        plant = 'luca'
        drive = drivetrain(args.engine, path, start, yaw_gain, allow_reverse)
    stopped = 0
    with drive as (pose, step):
        if gyro:
            gyro.zero(lambda: pose()[2], lambda: step(0, 0))
        previous_heading = pose()[2] if gyro else None
        tick_limit = max(5400, 4 * len(route)) if compiled is not None else (5400 if stations else 900)
        for tick in range(tick_limit):
            if wait_tick is not None:
                wait_tick()
            x, y, a = pose()
            yaw_rate = None
            if gyro:
                yaw_rate = gyro.rate(previous_heading, a)
                previous_heading = a
            if overview is not None:
                trail.append((round(x*10), round(y*10)))
            near = route[index:index+12]
            errors = np.hypot(near[:, 0]-x, near[:, 1]-y)
            advance = int(errors.argmin())
            error = float(errors[advance])
            index += advance
            tracking.append(error)
            if collect_trace:
                trace.append([tick, round(x, 4), round(y, 4), round(a, 5), index, round(error, 4), None, None])
                if gyro:
                    trace[-1].append(round(yaw_rate, 4))
            if error > 4:
                status = 'left route'
                if on_tick is not None:
                    frame = render_frame((x, y, a), tick)
                    annotated = overlay(frame, None, None, 0, 0, state='LEFT ROUTE', scale=overlay_scale)
                    progress = 100 * min(1, index / finish_index)
                    on_tick(TickFrame(tick, (x, y, a), progress, error, (0, 0), frame, annotated))
                break
            if silver and y < STRIP_Y - STRIP_DEPTH / 2:
                status = 'missed silver'
                break
            if not stations and not silver and index >= finish_index and error < 2:
                status = 'finished'
                break
            frame = render_frame((x, y, a), tick)
            t0 = time.perf_counter()

            def annotate(right, left, *, tracked=True, scale=overlay_scale):
                state = None
                if not tracked:
                    state = 'SILVER CHECK'
                elif controller.hold:
                    state = 'RED STOP'
                elif controller.pivot_fault:
                    state = 'PIVOT FAULT'
                elif controller.maneuver:
                    state = 'MANEUVER'
                elif right == left == 0:
                    state = 'LINE LOST'
                return overlay(frame, controller.dark if tracked else None,
                               controller.green if tracked else None, right, left,
                               controller.target if tracked else None,
                               junction=controller.junction if tracked else None,
                               turn=controller.junction_turn if tracked else None,
                               silver_box=silver.box if silver else None, state=state,
                               red_mask=getattr(controller, 'red_mask', None) if tracked else None, scale=scale)

            def emit(right, left, *, tracked=True):
                if on_tick is not None:
                    progress = 100 * min(1, index / finish_index)
                    annotated = annotate(right, left, tracked=tracked)
                    on_tick(TickFrame(tick, (x, y, a), progress, error, (right, left), frame, annotated))

            if silver:
                ready = silver.watch.update(frame, look=tick % 4 == 0)
                if silver.watch.note:
                    silver_checks.append(silver.watch.note)
                if silver.watch.found:
                    emit(0, 0, tracked=False)
                    step(0, 0)
                    status = 'finished'
                    break
                if not ready or silver.led_off:
                    emit(0, 0, tracked=False)
                    step(0, 0)
                    continue
            right, left = controller.update(frame, tick, yaw_rate)
            emit(right, left)
            if collect_trace:
                trace[-1][6:8] = [round(float(right), 3), round(float(left), 3)]
            if controller.hold:
                step(0, 0)
                xx, yy, aa = pose()
                moving = math.hypot(xx-x, yy-y) > .0033 or abs(math.remainder(aa-a, math.tau)) > .00058
                stopped = 0 if moving else stopped + 1
                if stopped == required_hold:
                    status = 'finished' if index >= finish_index else 'premature red stop'
                    break
                continue
            if controller.pivot_fault:
                step(0, 0)
                status = controller.pivot_fault
                break
            if right == left == 0 and not controller.maneuver:
                status = 'line lost'
                break
            if record and junction_view is None and controller.junction is not None:
                junction_view = annotate(right, left, scale=4)
            compute.append((time.perf_counter()-t0)*1000)
            if args.view or (record and tick % stride == 0):
                top = overview.copy()
                cv2.polylines(top, [np.int32(np.array(trail)*scale)], False, (255,120,0), 1)
                box = cv2.boxPoints(((x*10*scale, y*10*scale), (150*scale,150*scale), -math.degrees(a)))
                cv2.polylines(top, [box.astype(np.int32)], True, (170,70,0), 2)
                camera_view = annotate(right, left, scale=4)
                top = cv2.copyMakeBorder(top, 0, 0, 0, 320, cv2.BORDER_CONSTANT, value=(245,)*3)
                top[:240,-320:] = cv2.resize(camera_view, (320, 240), interpolation=cv2.INTER_AREA)
                if record and tick % stride == 0:
                    snapshots.append(top)
                if args.view:
                    cv2.imshow('Line sim: '+name, top)
                    if cv2.waitKey(33) == 27:
                        raise KeyboardInterrupt
            step(right, left)
    hold = stopped
    if trace and (save_trace or record or status != 'finished'):
        with (root/'trace.csv').open('w', encoding='utf-8', newline='') as file:
            writer = csv.writer(file)
            columns = ['tick', 'x_cm', 'y_cm', 'heading_rad', 'route_index', 'error_cm', 'right', 'left']
            writer.writerow(columns + (['gyro_deg_s'] if gyro else []))
            writer.writerows(trace)
    if camera_view is not None:
        preview = junction_view if junction_view is not None else camera_view
        cv2.imwrite(str(root/'camera.png'), preview)
    if snapshots:
        from PIL import Image
        images = [Image.fromarray(cv2.cvtColor(im, cv2.COLOR_BGR2RGB)) for im in snapshots]
        images[0].save(root/'replay.gif', save_all=True, append_images=images[1:], duration=round(stride*1000/30), loop=0)
    if args.view:
        cv2.destroyAllWindows()
    return dict(course=name, status=status, tilt_deg=args.tilt, hfov_deg=args.hfov,
                lens_height_cm=lens_height, hole_back_cm=hole_back, hole_side_cm=hole_side,
                yaw_gain=yaw_gain, allow_reverse=allow_reverse, plant=plant,
                controller=str(plugin) if plugin else variant,
                skid_params=asdict(skid_params) if skid_params is not None else None,
                silver={'source': 'synthetic, oracle box', 'checks': silver_checks,
                        'axle_before_strip_cm': round(y - STRIP_Y, 2)} if silver else None,
                base_speed=args.speed, noise=noise.level, seed=noise.seed, lighting=lighting.profile,
                seconds=round((tick + bool(hold))/30, 2),
                max_error_cm=round(max(tracking), 2), rms_error_cm=round(float(np.sqrt(np.mean(np.square(tracking)))), 2),
                decisions=controller.decisions, folds=controller.folds,
                **({'pivots': controller.pivots, 'gyro': {**asdict(gyro_config), 'estimated_bias_deg_s': gyro.offset,
                    'zero_seconds': gyro_config.zero_ticks / CONTROL_HZ}} if gyro else {}), goal_hold_s=hold/30,
                final_pose=[round(x, 3), round(y, 3), round(a, 4)],
                reached=[label for i, label in stations if i <= index],
                progress_pct=None if silver else round(100*min(1, index/finish_index), 1),
                p95_control_ms=round(float(np.percentile(compute, 95)), 2) if compute else None)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--engine', type=Path, default=Path('runs/luca-engine'))
    p.add_argument('--out', type=Path, default=Path('runs/line-sim'))
    maps = p.add_mutually_exclusive_group()
    maps.add_argument('--course', nargs='+',
                      choices=(*STANDARD_COURSES, *STRESS, *COMPETITION, *LEGACY_COMPETITION, SILVER_COURSE),
                      default=STANDARD_COURSES)
    maps.add_argument('--stress', action='store_true', help='run the sharp-turn and intersection stress maps')
    maps.add_argument('--competition', action='store_true', help='run the complete flat competition courses')
    maps.add_argument('--tile-course', type=Path, help='run a versioned tile-course JSON file')
    p.add_argument('--tilt', type=float, default=15., help='forward tilt from vertical in degrees')
    p.add_argument('--hfov', type=float, default=62.2, help='horizontal field of view in degrees (Pi Camera v2 nominal)')
    p.add_argument('--hole-back', type=float, default=2., help='deck hole distance behind front edge in cm')
    p.add_argument('--hole-side', type=float, default=0., help='deck hole offset right of center in cm')
    p.add_argument('--lens-height', type=float, default=3., help='lens height above deck in cm')
    p.add_argument('--yaw-gain', type=float, default=1., help='fraction of ideal wheel-command yaw response, 0 to 1')
    p.add_argument('--no-reverse', action='store_true', help='clamp negative wheel commands to zero')
    drive = p.add_mutually_exclusive_group()
    drive.add_argument('--ideal', action='store_true', help='use bundled ideal differential drive')
    drive.add_argument('--skid', action='store_true', help='use uncalibrated four-contact planar physics')
    drive.add_argument('--skid-config', type=Path, help='use planar physics with SI parameter overrides from JSON')
    p.add_argument('--speed', type=float, default=.6, help='navigator base speed, 0 to 1')
    p.add_argument('--controller', choices=VARIANTS, default='baseline')
    p.add_argument('--controller-file', type=Path, help='execute a trusted local Python controller')
    p.add_argument('--noise', type=float, default=0., help='camera noise level: 0 clean, 1 realistic, 2 extreme')
    p.add_argument('--lighting', choices=LIGHTING, default='nominal', help='arena illumination independent of camera noise')
    p.add_argument('--seed', type=int, default=0, help='repeatable camera noise seed')
    p.add_argument('--gyro-bias', type=float, help='constant gyro bias in degrees/s')
    p.add_argument('--gyro-noise', type=float, help='gyro sample noise standard deviation in degrees/s')
    p.add_argument('--gyro-seed', type=int, help='repeatable gyro noise seed')
    p.add_argument('--gyro-zero-ticks', type=int, help='stationary samples before starting (30/s)')
    p.add_argument('--view', action='store_true')
    p.add_argument('--summary-only', action='store_true', help='skip camera previews and animated replays')
    p.add_argument('--trace', action='store_true', help='save per-tick pose, route progress and wheel requests')
    args = p.parse_args()
    try:
        gyro_settings(args)
    except ValueError as exc:
        p.error(str(exc))
    if args.skid_config:
        try:
            args.skid_settings = load_course(args.skid_config)
            SkidParams(**args.skid_settings)
        except (OSError, ValueError, TypeError) as exc:
            p.error(f'{args.skid_config}: {exc}')
        args.skid = True
    if not 0 < args.speed <= 1:
        p.error('--speed must be in (0, 1]')
    if not 0 < args.hfov < 180:
        p.error('--hfov must be between 0 and 180 degrees')
    if not 0 <= args.hole_back <= 15 or not -7.5 <= args.hole_side <= 7.5:
        p.error('deck hole must lie within the 15 cm square deck')
    if not math.isfinite(args.lens_height) or args.lens_height <= 0 or not -90 < args.tilt < 90:
        p.error('--lens-height must be positive and --tilt must be between -90 and 90 degrees')
    if not 0 <= args.yaw_gain <= 1:
        p.error('--yaw-gain must be between 0 and 1')
    if not math.isfinite(args.noise) or args.noise < 0 or args.seed < 0:
        p.error('--noise and --seed must be finite and nonnegative')
    if args.tile_course:
        try:
            compiled = compile_course(load_course(args.tile_course))
        except (OSError, ValueError, TypeError, KeyError) as exc:
            p.error(f'{args.tile_course}: {exc}')
        result = run(args.tile_course.stem, args, compiled)
        print(json.dumps(result), flush=True)
        (args.out/'results.json').write_text(json.dumps([result], indent=2)+'\n', encoding='utf-8')
        return int(result['status'] != 'finished')
    results = []
    selected = COMPETITION if args.competition else STRESS if args.stress else args.course
    for name in selected:
        result = run(name, args)
        print(json.dumps(result), flush=True)
        results.append(result)
    (args.out / 'results.json').write_text(json.dumps(results, indent=2)+'\n')
    return int(any(r['status'] != 'finished' for r in results))


if __name__ == '__main__':
    raise SystemExit(main())

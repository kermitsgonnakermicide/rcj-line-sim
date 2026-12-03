"""Desktop simulator and replay viewer. Launch with python -m line_sim.studio."""

import json
import math
import tkinter as tk
from argparse import Namespace
from dataclasses import dataclass
from enum import Enum, auto
from io import BytesIO
from pathlib import Path
from queue import Empty, Queue
from tempfile import TemporaryDirectory
from threading import Event, Thread
from time import monotonic
from tkinter import filedialog, messagebox, ttk

import cv2
from PIL import Image, ImageTk

from .__main__ import run
from .competition import COMPETITION
from .controller import CONTROL_HZ, VARIANTS
from .courses import STANDARD_COURSES
from .silver import SILVER_COURSE
from .stress import STRESS
from .tiles import PX_CM, compile_course, load_course, validate_course
from .verified import generate_verified_course


GENERATED = 'Generated (seeded)'
TILE_JSON = 'Custom tile JSON'
PLUGIN = 'Local Python file'
COURSES = (*STANDARD_COURSES, *STRESS, *COMPETITION, SILVER_COURSE, GENERATED, TILE_JSON)
RATES = ('0.25', '0.5', '1', '2', '4')


@dataclass(frozen=True)
class Settings:
    course: str
    seed: int
    speed: float
    noise: float
    tilt: float
    hfov: float
    plant: str
    controller: str
    course_path: Path | None
    controller_path: Path | None
    engine: Path
    advanced_path: Path | None = None

    def prepare(self, out):
        name, compiled, warning = self.course, None, ''
        if self.course in (GENERATED, TILE_JSON):
            if self.course == GENERATED:
                name = f'generated-{self.seed}'
                custom = load_course(self.course_path) if self.course_path else None
                if isinstance(custom, dict) and 'custom_tiles' in custom:
                    custom = custom['custom_tiles']
                doc = generate_verified_course(self.seed, custom)
            else:
                name = 'custom-course'
                doc = load_course(self.course_path)
            report = validate_course(doc)
            if report.geometry_errors:
                raise ValueError('; '.join(report.geometry_errors))
            if report.rule_violations:
                warning = 'Course checks: ' + '; '.join(report.rule_violations)
            compiled = compile_course(doc)
        args = Namespace(out=out, view=False, summary_only=True, tilt=self.tilt, hfov=self.hfov,
                         speed=self.speed, noise=self.noise, seed=self.seed, engine=self.engine,
                         controller=self.controller, controller_file=self.controller_path,
                         skid=self.plant == 'Skid', ideal=self.plant == 'Ideal')
        if self.advanced_path:
            options = json.loads(self.advanced_path.read_text(encoding='utf-8'))
            allowed = {'hole_back', 'hole_side', 'lens_height', 'yaw_gain', 'no_reverse', 'skid_settings',
                       'gyro_bias', 'gyro_noise', 'gyro_seed', 'gyro_zero_ticks'}
            if not isinstance(options, dict) or options.keys() - allowed:
                raise ValueError('Advanced JSON may contain only: ' + ', '.join(sorted(allowed)))
            vars(args).update(options)
        return name, args, compiled, warning


class Playback(Enum):
    IDLE = auto()
    PLAYING = auto()
    PAUSED = auto()
    STEPPING = auto()


@dataclass(frozen=True)
class Arena:
    image: Image.Image
    source_size: tuple[int, int]
    warning: str


@dataclass(frozen=True)
class RecordedTick:
    tick: int
    pose: tuple
    progress_pct: float
    error_cm: float
    wheels: tuple
    raw: bytes
    overlay: bytes

    @classmethod
    def capture(cls, frame):
        def png(bgr):
            ok, buffer = cv2.imencode('.png', bgr)
            if not ok:
                raise ValueError('Unable to encode camera frame')
            return buffer.tobytes()

        return cls(frame.tick, frame.pose, frame.progress_pct, frame.error_cm, frame.wheels,
                   png(frame.raw), png(frame.overlay))


@dataclass(frozen=True)
class End:
    status: str


class RunWorker:
    def __init__(self, settings, runner):
        self.events = Queue()
        self.permit = Event()
        self.cancelled = Event()
        self.pending = False
        Thread(target=self._run, args=(settings, runner), name='line-sim-studio').start()

    def request_tick(self):
        self.pending = True
        self.permit.set()

    def cancel(self):
        self.cancelled.set()
        self.permit.set()

    def _wait_tick(self):
        self.permit.wait()
        self.permit.clear()
        if self.cancelled.is_set():
            raise InterruptedError

    def _run(self, settings, runner):
        end = 'Stopped'
        try:
            with TemporaryDirectory(prefix='line-studio-') as directory:
                name, args, compiled, warning = settings.prepare(Path(directory))
                arena_sent = False

                def on_tick(frame):
                    nonlocal arena_sent
                    if not arena_sent:
                        with Image.open(args.out / name / 'map.png') as floor:
                            original_size = floor.size
                            floor.thumbnail((1200, 1200))
                            self.events.put(Arena(floor.convert('RGB'), original_size, warning))
                        arena_sent = True
                    self.events.put(RecordedTick.capture(frame))

                if not self.cancelled.is_set():
                    result = runner(name, args, compiled, on_tick=on_tick, wait_tick=self._wait_tick)
                    end = result['status']
        except (Exception, SystemExit) as exc:
            if not self.cancelled.is_set():
                end = f'Run error: {exc}'
        finally:
            self.events.put(End(end))


class ImagePane(tk.Canvas):
    def __init__(self, parent, placeholder, redraw):
        super().__init__(parent, background='#142032', highlightthickness=0, width=330, height=330)
        self.placeholder = placeholder
        self.photo = None
        self.bind('<Configure>', lambda _: redraw())

    def show(self, image, *, resample):
        self.delete('all')
        width, height = self.winfo_width(), self.winfo_height()
        if image is None:
            self.photo = None
            self.create_text(width / 2, height / 2, text=self.placeholder, fill='#b8c8db')
            return None
        scale = min(width / image.width, height / image.height)
        size = max(1, round(image.width * scale)), max(1, round(image.height * scale))
        self.photo = ImageTk.PhotoImage(image.resize(size, resample), master=self)
        left, top = (width - size[0]) / 2, (height - size[1]) / 2
        self.create_image(left, top, image=self.photo, anchor='nw')
        return left, top, *size


class Studio:
    def __init__(self, root, runner=run):
        self.root, self.runner = root, runner
        self.root.title('Line Sim Studio')
        self.root.geometry('1040x700')
        self.root.minsize(800, 590)
        self.root.protocol('WM_DELETE_WINDOW', self.close)
        self.job = self.restart = self.arena = self.result = None
        self.frames = []
        self.index = -1
        self.state = Playback.IDLE
        self.due = 0.
        self._build()
        self._refresh()
        self.poll_id = self.root.after(10, self._poll)

    def _build(self):
        outer = ttk.Frame(self.root, padding=12)
        outer.pack(fill='both', expand=True)
        ttk.Label(outer, text='Line Sim Studio', font=('TkDefaultFont', 18, 'bold')).pack(anchor='w')
        ttk.Label(outer, text='Offline desktop simulator  /  Settings apply on Start').pack(anchor='w', pady=(0, 10))
        body = ttk.Frame(outer)
        body.pack(fill='both', expand=True)
        config = ttk.LabelFrame(body, text='Run settings', padding=8)
        config.pack(side='left', fill='y', padx=(0, 10))
        self.values = {}

        def field(key, label, value, choices=None, *, browse=None):
            row = len(self.values)
            var = self.values[key] = tk.StringVar(master=self.root, value=value)
            ttk.Label(config, text=label).grid(row=row, column=0, sticky='w', pady=3, padx=(0, 5))
            control = (ttk.Entry(config, textvariable=var, width=20) if choices is None else
                       ttk.Combobox(config, textvariable=var, values=choices, state='readonly', width=20))
            control.grid(row=row, column=1, sticky='ew', pady=3)
            if browse is not None:
                ttk.Button(config, text='…', width=3, command=lambda: self._browse(var, browse)).grid(
                    row=row, column=2, padx=(3, 0))

        field('course', 'Course', STANDARD_COURSES[0], COURSES)
        field('course_path', 'Course / tile JSON', '', browse=('Tile course or library', '*.json'))
        field('controller', 'Controller', VARIANTS[0], (*VARIANTS, PLUGIN))
        field('controller_path', 'Python file', '', browse=('Python controller', '*.py'))
        field('plant', 'Plant', 'Ideal', ('Ideal', 'Skid', 'Luca'))
        field('engine', 'Luca folder', 'runs/luca-engine', browse=())
        field('seed', 'Seed', '0')
        field('speed', 'Base speed', '0.6')
        field('noise', 'Camera noise', '0')
        field('tilt', 'Tilt (°)', '15')
        field('hfov', 'Horizontal FOV (°)', '62.2')
        field('advanced_path', 'Advanced JSON', '', browse=('Simulator settings', '*.json'))
        ttk.Label(config, text='Skid is uncalibrated.\nOnly load trusted Python files.', justify='left').grid(
            row=len(self.values), column=0, columnspan=3, sticky='w', pady=(8, 0))

        views = ttk.Frame(body)
        views.pack(side='left', fill='both', expand=True)
        views.columnconfigure((0, 1), weight=1, uniform='view')
        views.rowconfigure(1, weight=1)
        camera_header = ttk.Frame(views)
        camera_header.grid(row=0, column=0, sticky='ew')
        ttk.Label(camera_header, text='Camera').pack(side='left')
        self.view = tk.StringVar(master=self.root, value='Overlay')
        for name in ('Raw', 'Overlay'):
            ttk.Radiobutton(camera_header, text=name, value=name, variable=self.view,
                            command=self._render_camera).pack(side='left', padx=(6, 0))
        ttk.Label(views, text='Course map').grid(row=0, column=1, sticky='w', padx=6)
        self.camera_pane = ImagePane(views, 'No camera frame', self._render_camera)
        self.camera_pane.grid(row=1, column=0, sticky='nsew', pady=(5, 0))
        self.map_pane = ImagePane(views, 'No course loaded', self._render_map)
        self.map_pane.grid(row=1, column=1, sticky='nsew', padx=(6, 0), pady=(5, 0))
        self.warning = ttk.Label(views, foreground='#8b4a04', wraplength=470)
        self.warning.grid(row=2, column=0, columnspan=2, sticky='w')
        self.telemetry = ttk.Label(views)
        self.telemetry.grid(row=3, column=0, columnspan=2, sticky='w', pady=(5, 0))

        controls = ttk.Frame(outer)
        controls.pack(fill='x', pady=(10, 5))
        self.buttons = {}
        for name, action in (('Start', self.start), ('Pause', self.pause), ('Play', self.play), ('Step', self.step)):
            self.buttons[name] = ttk.Button(controls, text=name, command=action)
            self.buttons[name].pack(side='left', padx=(0, 4))
        ttk.Label(controls, text='Playback speed (×)').pack(side='left', padx=(8, 3))
        self.rate = tk.StringVar(master=self.root, value='1')
        rate_box = ttk.Combobox(controls, textvariable=self.rate, values=RATES, state='readonly', width=5)
        rate_box.pack(side='left')
        rate_box.bind('<<ComboboxSelected>>', lambda _: self._reset_clock())
        self.status = ttk.Label(controls)
        self.status.pack(side='left', padx=12)
        self.cursor = tk.IntVar(master=self.root)
        self.timeline = tk.Scale(outer, orient='horizontal', showvalue=False, from_=0, to=1,
                                 resolution=1, variable=self.cursor)
        self.cursor.trace_add('write', self._scrub)
        self.timeline.pack(fill='x')
        self.position = ttk.Label(outer)
        self.position.pack(anchor='w')

    def _browse(self, var, filetype):
        args = dict(parent=self.root)
        path = (filedialog.askopenfilename(**args, filetypes=[filetype]) if filetype else
                filedialog.askdirectory(**args))
        if path:
            var.set(path)

    def _settings(self):
        v = {key: var.get().strip() for key, var in self.values.items()}
        speed, noise, tilt, hfov = (float(v[key]) for key in ('speed', 'noise', 'tilt', 'hfov'))
        seed = int(v['seed'])
        if not 0 < speed <= 1 or not math.isfinite(noise) or noise < 0 or seed < 0:
            raise ValueError('Base speed must be in (0, 1]. Noise and seed must be nonnegative.')
        if not -90 < tilt < 90 or not 0 < hfov < 180:
            raise ValueError('Tilt must be between −90° and 90°; FOV must be between 0° and 180°.')
        if v['course'] == TILE_JSON and not v['course_path']:
            raise ValueError('Select a tile course JSON file.')
        if v['controller'] == PLUGIN and not v['controller_path']:
            raise ValueError('Select a trusted Python controller file.')
        return Settings(v['course'], seed, speed, noise, tilt, hfov, v['plant'],
                        'baseline' if v['controller'] == PLUGIN else v['controller'],
                        Path(v['course_path']).resolve() if v['course_path'] and v['course'] in (TILE_JSON, GENERATED) else None,
                        Path(v['controller_path']).resolve() if v['controller'] == PLUGIN else None,
                        Path(v['engine']).resolve(),
                        Path(v['advanced_path']).resolve() if v['advanced_path'] else None)

    def start(self):
        try:
            settings = self._settings()
        except ValueError as exc:
            messagebox.showerror('Check run settings', str(exc), parent=self.root)
            return
        if settings.controller_path and not messagebox.askyesno(
                'Run local Python code?', f'{settings.controller_path}\n\nRun only code you trust.', parent=self.root):
            return
        if self.job is not None:
            self.restart = settings
            self.job.cancel()
            self.state = Playback.IDLE
            self._refresh()
        else:
            self._launch(settings)

    def _launch(self, settings):
        self.frames.clear()
        self.index = -1
        self.arena = self.result = None
        self.state = Playback.PLAYING
        self.warning.configure(text='')
        self.job = RunWorker(settings, self.runner)
        self._reset_clock()
        self._render()
        self._refresh()

    def _reset_clock(self):
        self.due = monotonic()

    def pause(self):
        if self.state is Playback.PLAYING:
            self.state = Playback.PAUSED
            self._refresh()

    def play(self):
        if self.state is not Playback.PAUSED:
            return
        if self.job is None and self.frames and self.index == len(self.frames) - 1:
            self.index = 0
            self._render()
        self.state = Playback.PLAYING
        self._reset_clock()
        self._refresh()

    def step(self):
        if self.state is Playback.PAUSED:
            self.state = Playback.STEPPING
            self._advance()
            self._refresh()

    def _scrub(self, *_):
        index = self.cursor.get()
        if self.restart is None and 0 <= index < len(self.frames) and index != self.index:
            self.state = Playback.PAUSED
            self.index = index
            self._render()
            self._refresh()

    def _advance(self):
        if self.index + 1 < len(self.frames):
            self.index += 1
            self._display_tick()
        elif self.job is not None:
            if not self.job.pending:
                self.job.request_tick()
        else:
            self.state = Playback.PAUSED
            self._refresh()

    def _display_tick(self):
        if self.state is Playback.STEPPING:
            self.state = Playback.PAUSED
        self._render()
        self._refresh()
        self.due = max(monotonic(), self.due + 1 / (CONTROL_HZ * float(self.rate.get())))

    def _poll(self):
        if self.job is not None:
            while True:
                try:
                    event = self.job.events.get_nowait()
                except Empty:
                    break
                if isinstance(event, End):
                    self.job = None
                    if self.restart is not None:
                        settings, self.restart = self.restart, None
                        self._launch(settings)
                    else:
                        self.result = event.status
                        if self.state is not Playback.PLAYING or self.index + 1 >= len(self.frames):
                            self.state = Playback.PAUSED
                        self._refresh()
                    break
                if self.restart is not None:
                    continue
                if isinstance(event, Arena):
                    self.arena = event
                    self.warning.configure(text=event.warning)
                    self._render_map()
                else:
                    self.job.pending = False
                    self.frames.append(event)
                    if self.index == -1 or (self.state in (Playback.PLAYING, Playback.STEPPING)
                                            and self.index + 2 == len(self.frames)):
                        self.index += 1
                        self._display_tick()
                    else:
                        self._refresh()
        if self.state is Playback.PLAYING and monotonic() >= self.due:
            self._advance()
        delay_ms = 2 if self.job is not None or self.state is Playback.PLAYING else 25
        self.poll_id = self.root.after(delay_ms, self._poll)

    def _refresh(self):
        running = self.state is Playback.PLAYING
        paused = self.state is Playback.PAUSED
        ahead = self.index + 1 < len(self.frames) or self.job is not None
        enabled = {'Start': self.restart is None, 'Pause': running,
                   'Play': paused and (ahead or len(self.frames) > 1), 'Step': paused and ahead}
        for key, allow in enabled.items():
            self.buttons[key].state(['!disabled' if allow else 'disabled'])
        label = {Playback.IDLE: 'Ready', Playback.PLAYING: 'Playing',
                 Playback.PAUSED: 'Paused', Playback.STEPPING: 'Stepping'}[self.state]
        if self.restart is not None:
            label = 'Restarting…'
        elif self.result is not None:
            label = f'{label}  |  {self.result}' if running else self.result
        self.status.configure(text=label)
        self.timeline.configure(to=max(1, len(self.frames) - 1),
                                state='normal' if len(self.frames) > 1 and self.restart is None else 'disabled')
        self.cursor.set(max(0, self.index))
        if self.index < 0:
            self.telemetry.configure(text='Route progress and motor commands appear after Start.')
            self.position.configure(text='No frames recorded')
        else:
            frame = self.frames[self.index]
            right, left = frame.wheels
            self.telemetry.configure(text=f'Route {frame.progress_pct:.1f}%    Error {frame.error_cm:.2f} cm'
                                          f'    Motor R {right:.0f} / L {left:.0f}')
            self.position.configure(text=f'Tick {frame.tick}  /  {frame.tick / CONTROL_HZ:.2f} s'
                                         f'    ·    {len(self.frames)} frames recorded')

    def _render(self):
        self._render_camera()
        self._render_map()

    def _render_camera(self):
        image = None
        if self.index >= 0:
            frame = self.frames[self.index]
            with Image.open(BytesIO(frame.raw if self.view.get() == 'Raw' else frame.overlay)) as decoded:
                image = decoded.convert('RGB')
        self.camera_pane.show(image, resample=Image.Resampling.NEAREST)

    def _render_map(self):
        bounds = self.map_pane.show(self.arena.image if self.arena else None, resample=Image.Resampling.BILINEAR)
        if bounds is None or self.index < 0:
            return
        left, top, width, height = bounds
        source_w, source_h = self.arena.source_size
        sx, sy = width * PX_CM / source_w, height * PX_CM / source_h
        x, y, heading = self.frames[self.index].pose
        cx, cy = left + x * sx, top + y * sy
        radius = max(4, 7.5 * min(sx, sy))
        trail = [(left + p.pose[0] * sx, top + p.pose[1] * sy)
                 for p in self.frames[max(0, self.index - 120):self.index:4]]
        if trail:
            trail.append((cx, cy))
            self.map_pane.create_line(*trail, fill='#1682c4', width=2)
        self.map_pane.create_oval(cx-radius, cy-radius, cx+radius, cy+radius, outline='#164c88', width=2)
        self.map_pane.create_line(cx, cy, cx-radius*math.sin(heading), cy-radius*math.cos(heading),
                                  fill='#164c88', width=2, arrow='last')

    def close(self):
        self.root.after_cancel(self.poll_id)
        if self.job is not None:
            self.job.cancel()
        self.root.destroy()


def main():
    root = tk.Tk()
    Studio(root)
    root.mainloop()


if __name__ == '__main__':
    main()

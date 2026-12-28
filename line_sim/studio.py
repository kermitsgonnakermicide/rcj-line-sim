"""Desktop simulator and replay viewer. Launch with python -m line_sim.studio."""

import json
import math
import tkinter as tk
from argparse import Namespace
from dataclasses import dataclass
from enum import Enum
from io import BytesIO
from pathlib import Path
from queue import Empty, Queue
from secrets import randbits
from tempfile import TemporaryDirectory
from threading import Event, Semaphore, Thread
from time import monotonic
from tkinter import filedialog, messagebox

import customtkinter as ctk
import cv2
from PIL import Image, ImageChops, ImageDraw, ImageTk

from .__main__ import run
from .camera_debug import (
    LIGHTING,
    MARKER,
    ROUTE,
    TAPE,
    TARGET,
    ArenaLighting,
    CameraNoise,
)
from .competition import COMPETITION, fixed_course
from .controller import DEFAULT_CONTROLLER
from .courses import DEMO_COURSES, course
from .engine import CONTROL_HZ, Camera
from .tiles import PX_CM, CompiledCourse, compile_course
from .verified import generate_competition_course

GENERATED = 'Random competition course'
PLUGIN = 'Local Python file'
COURSES = (*DEMO_COURSES, 'green-left', 'green-right', 'green-skips', *COMPETITION, GENERATED)
RATES = ('0.25×', '0.5×', '1×', '2×', '4×')
STACK_WIDTH = 1040
STACK_HEIGHT = 720
BG = '#10191f'
PANEL = '#1b2931'
INSET = '#101a22'
CONTROL = '#344750'
HOVER = '#48616b'
TEXT = '#eef5f7'
MUTED = '#b0c5cb'
ACCENT = '#68e1c4'
ACCENT_HOVER = '#98efda'
GOAL_COLOR = '#ffa194'
TILE_CM = 30
OVERLAY_LEGEND = (('Tape', TAPE), ('Markers', MARKER), ('Turn', ROUTE), ('Steering', TARGET))
PREVIEW_METRICS = ('Route length', 'Camera pixels', 'Tilt', 'Horizontal FOV')
RUN_METRICS = ('Progress', 'Line error', 'Left motor', 'Right motor')


@dataclass(frozen=True)
class Settings:
    course: str
    seed: int = 0
    speed: float = .6
    noise: float = 0
    tilt: float = 15
    hfov: float = 62.2
    plant: str = 'Ideal'
    controller_path: Path | None = None
    advanced_path: Path | None = None
    lighting: str = 'nominal'

    @property
    def layout(self):
        return self.course, self.seed

    @property
    def course_label(self):
        return f'Seed {self.seed}' if self.course == GENERATED else self.course

    def prepare(self, out, compiled=None):
        name = self.course
        if self.course == GENERATED:
            name = f'competition-seed-{self.seed}'
            if compiled is None:
                compiled = compile_course(generate_competition_course(self.seed))
        args = Namespace(out=out, view=False, summary_only=True, overlay_scale=4, tilt=self.tilt, hfov=self.hfov,
                         speed=self.speed, noise=self.noise, lighting=self.lighting, seed=self.seed,
                         controller_file=self.controller_path,
                         skid=self.plant == 'Skid', ideal=self.plant == 'Ideal')
        if self.advanced_path:
            options = json.loads(self.advanced_path.read_text(encoding='utf-8'))
            allowed = {'hole_back', 'hole_side', 'lens_height', 'yaw_gain', 'no_reverse', 'skid_settings',
                       'gyro_bias', 'gyro_noise', 'gyro_seed', 'gyro_zero_ticks'}
            if not isinstance(options, dict) or options.keys() - allowed:
                raise ValueError('Advanced JSON may contain only: ' + ', '.join(sorted(allowed)))
            vars(args).update(options)
        return name, args, compiled


class Playback(Enum):
    IDLE = 'Preview'
    PLAYING = 'Playing'
    PAUSED = 'Paused'
    STEPPING = 'Stepping'


@dataclass(frozen=True)
class Arena:
    image: Image.Image
    source_size: tuple[int, int]
    start: tuple[float, float]
    goal: tuple[float, float] | None

    @classmethod
    def from_floor(cls, floor, start):
        source_size = floor.shape[1], floor.shape[0]
        scale = 1600 / max(source_size)
        if scale < 1:
            floor = cv2.resize(floor, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA)
        image = Image.fromarray(cv2.cvtColor(floor, cv2.COLOR_BGR2RGB))
        width_cm, height_cm = (pixels / PX_CM for pixels in source_size)
        red, green, blue = image.split()
        # Both fixed and generated competition floors have a single painted red stop strip.
        red_strip = ImageChops.subtract(red, ImageChops.lighter(green, blue)).point(
            lambda value: 255 if value > 80 else 0)
        box = red_strip.getbbox()
        goal = None if box is None else ((box[0] + box[2]) / 2 * width_cm / image.width,
                                        (box[1] + box[3]) / 2 * height_cm / image.height)

        seams = Image.new('L', image.size)
        draw = ImageDraw.Draw(seams)
        for x in range(TILE_CM, math.ceil(width_cm), TILE_CM):
            px = round(x / width_cm * image.width)
            draw.line((px, 0, px, image.height), fill=255)
        for y in range(TILE_CM, math.ceil(height_cm), TILE_CM):
            py = round(y / height_cm * image.height)
            draw.line((0, py, image.width, py), fill=255)
        # Paint seams only on pale floor, not over tape, markers, or the goal.
        pale = ImageChops.darker(red, ImageChops.darker(green, blue)).point(
            lambda value: 255 if value > 210 else 0)
        image.paste('#b6c4be', mask=ImageChops.multiply(seams, pale))
        return cls(image, source_size, tuple(start), goal)


@dataclass(frozen=True)
class Preview:
    settings: Settings
    arena: Arena
    camera: Image.Image
    compiled: CompiledCourse | None
    route_cm: float

    @classmethod
    def build(cls, settings, previous=None):
        reuse = previous is not None and previous.settings.layout == settings.layout
        name, args, compiled = settings.prepare(None, previous.compiled if reuse else None)
        if compiled is None and name in COMPETITION:
            compiled = compile_course(fixed_course(name))
        if compiled is None:
            floor, route, start, _ = course(name)
        else:
            floor, route, start = compiled.floor, compiled.route, compiled.start
        camera = Camera(args.tilt, getattr(args, 'lens_height', 3.), hfov=args.hfov,
                        hole_back=getattr(args, 'hole_back', 2.), hole_side=getattr(args, 'hole_side', 0.))
        pose = tuple(map(float, start)) if len(start) == 3 else (*map(float, start), 0.)
        noise = CameraNoise(args.noise, args.seed)
        image = camera.frame(floor, pose, ArenaLighting(args.lighting, noise.seed))
        if noise.level:
            image = noise.apply(image, 0)
        arena = previous.arena if reuse else Arena.from_floor(floor, start[:2])
        length = previous.route_cm if reuse else cv2.arcLength(route.astype('float32'), False)
        return cls(settings, arena, Image.fromarray(cv2.cvtColor(image, cv2.COLOR_BGR2RGB)), compiled, length)


def build_preview(settings, previous, results):
    try:
        results.put(Preview.build(settings, previous))
    except Exception as exc:  # noqa: BLE001
        results.put(str(exc))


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
    def __init__(self, settings, runner, preview=None):
        self.events = Queue()
        self.permit = Semaphore(0)
        self.cancelled = Event()
        self.pending = 0
        self.thread = Thread(target=self._run, args=(settings, runner, preview), name='line-sim-studio')
        self.thread.start()

    def request_tick(self, count=1):
        self.pending = count
        self.permit.release(count)

    def cancel(self):
        self.cancelled.set()
        self.permit.release()

    def close(self):
        self.cancel()
        self.thread.join(timeout=.25)

    def _wait_tick(self):
        self.permit.acquire()
        if self.cancelled.is_set():
            raise InterruptedError

    def _run(self, settings, runner, preview):
        end = 'Stopped'
        try:
            with TemporaryDirectory(prefix='line-studio-') as directory:
                cached = preview.compiled if preview else None
                name, args, compiled = settings.prepare(Path(directory), cached)

                def on_arena(floor, start):
                    if cached is None:
                        self.events.put(Arena.from_floor(floor, start))

                def on_tick(frame):
                    self.events.put(RecordedTick.capture(frame))

                if not self.cancelled.is_set():
                    result = runner(name, args, compiled, on_arena=on_arena, on_tick=on_tick, wait_tick=self._wait_tick)
                    end = result['status']
        except (Exception, SystemExit) as exc:  # noqa: BLE001 (report runner failures to Studio)
            if not self.cancelled.is_set():
                end = f'Run error: {exc}'
        finally:
            self.events.put(End(end))


class ImagePane(tk.Canvas):
    def __init__(self, parent, placeholder, redraw):
        super().__init__(parent, background=INSET, highlightthickness=0, width=1, height=1)
        self.placeholder = placeholder
        self.photo = None
        self.fit = None
        self.resize_id = None

        def resize(_):
            if self.resize_id:
                self.after_cancel(self.resize_id)
            self.resize_id = self.after(35, redraw)

        self.bind('<Configure>', resize)

    def show(self, image, *, resample):
        width, height = self.winfo_width(), self.winfo_height()
        if image is None:
            self.delete('all')
            self.photo = None
            self.fit = None
            self.create_text(width / 2, height / 2, text=self.placeholder, fill=MUTED,
                             width=max(1, width - 24), justify='center')
            return None
        scale = min(width / image.width, height / image.height)
        size = max(1, round(image.width * scale)), max(1, round(image.height * scale))
        left, top = (width - size[0]) / 2, (height - size[1]) / 2
        if self.fit is None or self.fit[0] is not image or self.fit[1:] != (size, resample):
            self.delete('all')
            self.photo = ImageTk.PhotoImage(image.resize(size, resample), master=self)
            self.create_image(left, top, image=self.photo, anchor='nw', tags='pane-image')
            self.fit = (image, size, resample)
        else:
            self.coords('pane-image', left, top)
        return left, top, *size


class Studio:
    def __init__(self, root, runner=run):
        self.root, self.runner = root, runner
        self.root.title('RCJ Line Studio')
        # Tk reports screen pixels; CTk geometry takes logical units.
        screen_width = root._reverse_window_scaling(root.winfo_screenwidth())
        screen_height = root._reverse_window_scaling(root.winfo_screenheight())
        width = min(1600, round(screen_width * .91))
        height = min(960, round(screen_height * .88))
        self.root.geometry(f'{width}x{height}')
        self.root.minsize(min(width, 780), min(height, 560))
        self.root.configure(fg_color=BG)
        self.root.protocol('WM_DELETE_WINDOW', self.close)
        self.job = self.restart = self.arena = self.result = None
        self.stacked = None
        self.frames = []
        self.index = -1
        self.state = Playback.IDLE
        self.due = 0.
        self.values = {key: tk.StringVar(master=root, value=value) for key, value in {
            'course': DEMO_COURSES[0], 'seed': '', 'speed': Settings.speed, 'noise': Settings.noise,
            'tilt': Settings.tilt, 'hfov': Settings.hfov, 'lighting': Settings.lighting,
            'plant': Settings.plant, 'controller': DEFAULT_CONTROLLER, 'controller_path': '', 'advanced_path': '',
        }.items()}
        self.preview = self.preview_queue = self.preview_due = None
        self.random_seed = randbits(32)
        self.next_draw = 0.
        self.controls_key = None
        self._build()
        for key in ('course', 'seed', 'lighting', 'noise', 'tilt', 'hfov', 'advanced_path'):
            self.values[key].trace_add('write', self._schedule_preview)
        self._schedule_preview()
        self._refresh()
        self.poll_id = self.root.after(10, self._poll)

    def _build(self):
        outer = ctk.CTkFrame(self.root, fg_color='transparent')
        outer.pack(fill='both', expand=True, padx=14, pady=12)
        outer.columnconfigure(0, weight=1)
        outer.rowconfigure(1, weight=1)
        header = ctk.CTkFrame(outer, fg_color='transparent')
        header.grid(row=0, sticky='ew', pady=(0, 12))
        self._label(header, 'RCJ Line Studio', size=22, bold=True).pack(side='left')
        self.status = self._label(header, '', color=ACCENT, size=14, bold=True, wraplength=310)
        self.status.pack(side='left', padx=20)
        self._label(header, 'Space   Play / pause       ←  →   Step frames', size=13, color=MUTED).pack(side='right')

        body = ctk.CTkFrame(outer, fg_color='transparent')
        body.grid(row=1, sticky='nsew')
        body.rowconfigure(0, weight=1)
        body.columnconfigure(1, weight=1)
        self.sidebar = self._panel(body)
        self.sidebar.grid(row=0, column=0, sticky='ns', padx=(0, 12))
        self._build_sidebar()
        workspace = ctk.CTkFrame(body, fg_color='transparent')
        workspace.grid(row=0, column=1, sticky='nsew')
        workspace.columnconfigure(0, weight=1)
        workspace.rowconfigure(0, weight=1)
        self.views = ctk.CTkFrame(workspace, fg_color='transparent')
        self.views.grid(row=0, sticky='nsew')
        self.inspector = ctk.CTkFrame(self.views, fg_color='transparent')
        self.inspector.columnconfigure(0, weight=1)
        self.inspector.rowconfigure(0, weight=1)
        self._build_camera()
        self._build_map()
        self._build_metrics()
        self._build_transport(outer)
        self._layout_views(False)
        self.root.bind('<Configure>', self._resize, add='+')
        for key in ('space', 'Left', 'Right'):
            self.root.bind(f'<{key}>', self._shortcut, add='+')

    def _build_camera(self):
        camera = self._panel(self.inspector)
        camera.grid(row=0, sticky='nsew')
        camera_header = ctk.CTkFrame(camera, fg_color='transparent')
        camera_header.pack(fill='x', padx=12, pady=10)
        self.camera_title = self._label(camera_header, 'Camera', size=16, bold=True)
        self.camera_title.pack(side='left')
        self.view = tk.StringVar(master=self.root, value='Overlay')
        self.switch = ctk.CTkSegmentedButton(camera_header, values=['Raw', 'Overlay'], variable=self.view,
                               fg_color=INSET, unselected_color=INSET, unselected_hover_color=HOVER,
                               selected_color='#216759', selected_hover_color=HOVER, text_color=TEXT,
                               command=lambda _: self._render_camera())
        self.camera_pane = ImagePane(camera, 'Preparing camera…', self._render_camera)
        self.camera_pane.pack(fill='both', expand=True, padx=8, pady=(0, 8))
        self.camera_legend = ctk.CTkFrame(camera, fg_color='transparent')
        for name, bgr in OVERLAY_LEGEND:
            color = '#' + bytes(reversed(bgr)).hex()
            self._label(self.camera_legend, '●', color=color).pack(side='left', padx=(5, 2))
            self._label(self.camera_legend, name, size=12).pack(side='left', padx=(0, 5))
        self.camera_legend.pack(pady=(0, 10))
        self.raw_legend = self._label(camera, 'Raw camera feed', color=MUTED, size=12)

    def _build_map(self):
        overview = self.map_panel = self._panel(self.views)
        map_header = ctk.CTkFrame(overview, fg_color='transparent', height=28)
        map_header.pack(fill='x', padx=12, pady=10)
        map_header.pack_propagate(False)
        self.course_label = self._label(map_header, '', size=16, bold=True)
        self.course_label.pack(side='left')
        self.dimensions = self._label(map_header, '', size=12, color=MUTED)
        self.dimensions.pack(side='right')
        self.map_pane = ImagePane(overview, 'Building course…', self._render_map)
        self.map_pane.pack(fill='both', expand=True, padx=8, pady=(0, 8))
        self.map_key = self._label(overview, '', size=12, color=MUTED, height=18)
        self.map_key.pack(pady=(0, 10))

    def _build_metrics(self):
        metrics = self.metrics_panel = self._panel(self.inspector)
        metrics.columnconfigure((0, 1), weight=1, uniform='metrics')
        self.metrics = []
        self.metric_titles = []
        for col, name in enumerate(PREVIEW_METRICS):
            row, column = divmod(col, 2)
            title = self._label(metrics, name, size=13, color=MUTED)
            title.grid(row=2*row, column=column, pady=(8, 0))
            self.metric_titles.append(title)
            value = self._label(metrics, '—', size=21, bold=True, color=ACCENT if col == 0 else TEXT)
            value.grid(row=2*row+1, column=column, pady=(0, 8))
            self.metrics.append(value)

    def _build_transport(self, outer):
        self.transport = transport = self._panel(outer)
        transport.grid(row=2, sticky='ew', pady=(12, 0))
        self.timeline = self._slider(transport, 0, 1, self._scrub)
        self.timeline.pack(fill='x', padx=14, pady=(6, 0))
        controls = ctk.CTkFrame(transport, fg_color='transparent')
        controls.pack(fill='x', padx=14, pady=(3, 8))
        self.back_button = self._button(controls, '←  Previous', self.previous, width=98)
        self.play_button = self._button(controls, 'Play', self._toggle_playback, width=86)
        self.step_button = self._button(controls, 'Next  →', self.step, width=98)
        for button in (self.back_button, self.play_button, self.step_button):
            button.pack(side='left', padx=(0, 6))
        self.position = self._label(controls, '', color=MUTED, size=12)
        self.position.pack(side='left', padx=8)
        speed = ctk.CTkFrame(controls, fg_color='transparent')
        speed.pack(side='right')
        self._label(speed, 'Playback', size=12, color=MUTED).pack(side='left', padx=(0, 8))
        self.rate = tk.StringVar(master=self.root, value='1×')
        self._option(speed, self.rate, RATES, width=76, command=lambda _: self._reset_clock()).pack(side='left')

    def _shortcut(self, event):
        if isinstance(event.widget, tk.Entry):
            return
        if event.keysym == 'space':
            self._toggle_playback()
        else:
            self.pause()
            if event.keysym == 'Left':
                self.previous()
            else:
                self.step()

    def _resize(self, event):
        if event.widget == self.root:
            logical = self.root._reverse_window_scaling
            self._layout_views(logical(event.width) < STACK_WIDTH and logical(event.height) >= STACK_HEIGHT)

    def _layout_views(self, stacked):
        if stacked == self.stacked:
            return
        self.stacked = stacked
        self.views.columnconfigure(0, weight=1 if stacked else 8, uniform='view')
        self.views.columnconfigure(1, weight=0 if stacked else 5, uniform='' if stacked else 'view')
        self.views.rowconfigure(0, weight=1, uniform='view' if stacked else '')
        self.views.rowconfigure(1, weight=int(stacked), uniform='view' if stacked else '')
        self.map_panel.grid(row=0, column=0, sticky='nsew', padx=(0, 0 if stacked else 10),
                            pady=(0, 8 if stacked else 0))
        self.inspector.grid(row=int(stacked), column=0 if stacked else 1, sticky='nsew')
        self.metrics_panel.grid(row=0 if stacked else 1, column=int(stacked), sticky='ew',
                                padx=(10 if stacked else 0, 0), pady=(0 if stacked else 10, 0))

    @staticmethod
    def _label(parent, text, *, size=14, bold=False, color=TEXT, **kwargs):
        kwargs.setdefault('height', 0)
        return ctk.CTkLabel(parent, text=text, text_color=color,
                            font=ctk.CTkFont(family='Segoe UI', size=size, weight='bold' if bold else 'normal'), **kwargs)

    @staticmethod
    def _button(parent, text, action, *, primary=False, **kwargs):
        return ctk.CTkButton(parent, text=text, command=action, height=32,
                             fg_color=ACCENT if primary else CONTROL, hover_color=ACCENT_HOVER if primary else HOVER,
                             text_color=BG if primary else TEXT, text_color_disabled=MUTED, **kwargs)

    @staticmethod
    def _panel(parent):
        return ctk.CTkFrame(parent, fg_color=PANEL, corner_radius=6, width=1, height=1)

    @staticmethod
    def _slider(parent, low, high, command):
        return ctk.CTkSlider(parent, from_=low, to=high, command=command, fg_color=CONTROL,
                             progress_color=ACCENT, button_color=ACCENT, button_hover_color=ACCENT_HOVER)

    @staticmethod
    def _option(parent, var, choices, **kwargs):
        return ctk.CTkOptionMenu(parent, variable=var, values=list(choices), dynamic_resizing=False,
                                 fg_color=CONTROL, button_color=HOVER, button_hover_color=INSET,
                                 dropdown_fg_color=PANEL, **kwargs)

    def _build_sidebar(self):
        self._label(self.sidebar, 'Run settings', size=18, bold=True).pack(anchor='w', padx=14, pady=(12, 2))
        self.start_button = self._button(self.sidebar, 'Start run', self.start, primary=True)
        self.start_button.pack(side='bottom', fill='x', padx=14, pady=(0, 14))
        self.preview_button = self._button(self.sidebar, 'Return to preview', self.show_preview)
        config = ctk.CTkScrollableFrame(self.sidebar, width=224, fg_color='transparent', scrollbar_button_color=HOVER)
        config.pack(fill='both', expand=True, padx=8, pady=8)
        config.columnconfigure(0, weight=1)

        def field(key, label, *, choices=None, browse=None, scale=None, parent=config):
            row = ctk.CTkFrame(parent, fg_color='transparent')
            row.grid(sticky='ew', padx=4, pady=(2, 6))
            row.columnconfigure(0, weight=1)
            self._label(row, label, size=12, color=MUTED).grid(row=0, column=0, columnspan=2, sticky='w', pady=(0, 3))
            var = self.values[key]
            if choices:
                self._option(row, var, choices).grid(row=1, column=0, columnspan=2, sticky='ew')
            else:
                entry = ctk.CTkEntry(row, textvariable=var, fg_color=INSET, border_color=CONTROL,
                                     width=62 if scale else 110)
                entry.grid(row=1, column=1 if scale else 0, sticky='ew')
                if browse is not None:
                    self._button(row, 'Browse', lambda: self._browse(var, browse), width=60).grid(
                        row=1, column=1, padx=(6, 0))
                if scale:
                    low, high = scale
                    slider = self._slider(row, low, high, lambda value: var.set(f'{value:.2f}'))
                    slider.configure(width=120)
                    slider.grid(row=1, column=0, sticky='ew', padx=(0, 8))

                    def sync(*_):
                        try:
                            value = float(var.get())
                        except ValueError:
                            return
                        if math.isfinite(value):
                            slider.set(min(high, max(low, value)))

                    var.trace_add('write', sync)
                    sync()
            return row

        field('course', 'Course', choices=COURSES)
        seed_row = field('seed', 'Seed')
        self._button(seed_row, 'Shuffle', lambda: self.values['seed'].set(str(randbits(32))), width=68).grid(
            row=1, column=1, padx=(6, 0))
        field('controller', 'Controller', choices=(DEFAULT_CONTROLLER, PLUGIN))
        plugin_file = field('controller_path', 'Python file', browse=('Trusted Python controller', '*.py'))
        field('plant', 'Drive model', choices=('Ideal', 'Skid'))
        note = self._label(config, 'Skid model is not calibrated.', size=11, color=MUTED)
        note.grid(sticky='w', padx=4, pady=(0, 4))
        field('lighting', 'Arena lighting', choices=LIGHTING)
        field('speed', 'Robot base speed', scale=(.01, 1))
        self.advanced = ctk.CTkFrame(config, fg_color='transparent')
        self.advanced.columnconfigure(0, weight=1)

        def toggle_advanced():
            if self.advanced.winfo_manager():
                self.advanced.grid_remove()
                self.advanced_button.configure(text='Show advanced settings')
            else:
                self.advanced.grid()
                self.advanced_button.configure(text='Hide advanced settings')

        self.advanced_button = self._button(config, 'Show advanced settings', toggle_advanced)
        self.advanced_button.grid(sticky='ew', padx=4, pady=(6, 4))
        self.advanced.grid(sticky='ew')
        self.advanced.grid_remove()
        field('noise', 'Camera noise', scale=(0, 2), parent=self.advanced)
        field('tilt', 'Tilt (°)', scale=(-89, 89), parent=self.advanced)
        field('hfov', 'Horizontal FOV (°)', scale=(1, 179), parent=self.advanced)
        field('advanced_path', 'Advanced JSON', browse=('Simulator settings', '*.json'), parent=self.advanced)

        def update_fields(*_):
            plant = self.values['plant'].get()
            for widget, visible in (
                (seed_row, self.values['course'].get() == GENERATED),
                (plugin_file, self.values['controller'].get() == PLUGIN),
                (note, plant == 'Skid'),
            ):
                if visible:
                    widget.grid()
                else:
                    widget.grid_remove()

        for key in ('course', 'controller', 'plant'):
            self.values[key].trace_add('write', update_fields)
        update_fields()

    def _browse(self, var, filetype):
        path = filedialog.askopenfilename(parent=self.root, filetypes=[filetype])
        if path:
            var.set(path)

    def _schedule_preview(self, *_):
        if self.state is Playback.IDLE and self.restart is None:
            self.preview_due = monotonic() + .16
            self.status.configure(text='Preparing preview…')

    def show_preview(self):
        self.preview_button.pack_forget()
        if self.job:
            self.job.cancel()
            self.job = None
        self.frames.clear()
        self.index = -1
        self.result = self.arena = None
        self.state = Playback.IDLE
        self._refresh()
        self._schedule_preview()
        self._render()

    def _poll_preview(self):
        if self.preview_queue is not None:
            try:
                result = self.preview_queue.get_nowait()
            except Empty:
                return
            self.preview_queue = None
            if self.preview_due is None and self.state is Playback.IDLE and self.restart is None:
                if isinstance(result, Preview):
                    self.preview = result
                    self.arena = result.arena
                    self.status.configure(text='Preview')
                    self._refresh()
                else:
                    self.map_pane.placeholder = result
                    self.status.configure(text='Check preview settings')
                self._render()
        if self.preview_due is None or monotonic() < self.preview_due:
            return
        self.preview_due = self.arena = None
        self._refresh()
        self.map_pane.placeholder = 'Building course…'
        try:
            settings = self._settings(preview=True)
        except ValueError as exc:
            self.course_label.configure(text=self.values['course'].get())
            self.map_pane.placeholder = str(exc)
            self.status.configure(text='Check preview settings')
        else:
            self.course_label.configure(text=settings.course_label)
            self.preview_queue = Queue()
            Thread(target=build_preview, args=(settings, self.preview, self.preview_queue), daemon=True).start()
        self._render()

    def _settings(self, *, preview=False):
        v = {key: var.get().strip() for key, var in self.values.items()}
        speed = Settings.speed if preview else float(v['speed'])
        noise, tilt, hfov = (float(v[key]) for key in ('noise', 'tilt', 'hfov'))
        seed = 0
        if v['course'] == GENERATED:
            seed = int(v['seed']) if v['seed'] else self.random_seed
        if not 0 < speed <= 1 or not math.isfinite(noise) or noise < 0 or seed < 0:
            raise ValueError('Base speed must be in (0, 1]. Noise and seed must be nonnegative.')
        if not -90 < tilt < 90 or not 0 < hfov < 180:
            raise ValueError('Tilt must be between −90° and 90°; FOV must be between 0° and 180°.')
        controller = None
        if not preview and v['controller'] == PLUGIN:
            if not v['controller_path']:
                raise ValueError('Select a trusted Python controller file.')
            controller = Path(v['controller_path']).resolve()
        return Settings(course=v['course'], seed=seed, speed=speed, noise=noise, tilt=tilt, hfov=hfov,
                        plant=v['plant'], controller_path=controller, lighting=v['lighting'],
                        advanced_path=Path(v['advanced_path']).resolve() if v['advanced_path'] else None)

    def start(self):
        try:
            settings = self._settings()
        except ValueError as exc:
            messagebox.showerror('Check run settings', str(exc), parent=self.root)
            return
        if settings.controller_path and not messagebox.askyesno(
                'Run local Python code?', f'{settings.controller_path}\n\nRun only code you trust.', parent=self.root):
            return
        self.preview_due = None
        if self.job is not None:
            self.restart = settings
            self.job.cancel()
            self.state = Playback.IDLE
            self._refresh()
        else:
            self._launch(settings)

    def _launch(self, settings):
        self.preview_button.pack(side='bottom', fill='x', padx=14, pady=(0, 8))
        self.random_seed = randbits(32)
        self.next_draw = 0.
        self.root.focus_set()
        self.frames.clear()
        self.index = -1
        self.result = None
        preview = self.preview
        if preview and preview.settings.layout != settings.layout:
            preview = None
        self.arena = preview.arena if preview else None
        self.preview = None
        self.map_pane.placeholder = 'Building course…'
        self.state = Playback.PLAYING
        self.course_label.configure(text=settings.course_label)
        self.job = RunWorker(settings, self.runner, preview)
        self._reset_clock()
        self._render()
        self._refresh()

    def _reset_clock(self):
        self.due = monotonic()

    def _toggle_playback(self):
        if self.state is Playback.PLAYING:
            self.pause()
        else:
            self.play()

    def pause(self):
        if self.state is Playback.PLAYING:
            self.state = Playback.PAUSED
            self._render()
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

    def previous(self):
        if self.state is Playback.PAUSED:
            self._seek(self.index - 1)

    def _scrub(self, fraction):
        self._seek(round(fraction * (len(self.frames) - 1)))

    def _seek(self, index):
        if self.restart is None and 0 <= index < len(self.frames):
            self.state = Playback.PAUSED
            self.index = index
            self._render()
            self._refresh()

    def _tick_period(self):
        return 1 / (CONTROL_HZ * float(self.rate.get().removesuffix('×')))

    def _advance(self):
        count = 1
        if self.state is Playback.PLAYING:
            overdue = max(0, monotonic() - self.due)
            count = min(4, 1 + int(overdue / self._tick_period()))
        if self.index + 1 < len(self.frames):
            count = min(count, len(self.frames) - 1 - self.index)
            self.index += count
            self._display_tick(count)
        elif self.job is not None:
            if not self.job.pending:
                self.job.request_tick(count)
        else:
            self.state = Playback.PAUSED
            self._render()
            self._refresh()

    def _display_tick(self, count=1):
        if self.state is Playback.STEPPING:
            self.state = Playback.PAUSED
        now = monotonic()
        if self.state is not Playback.PLAYING or now >= self.next_draw:
            self._render()
            self._refresh()
            self.next_draw = now + 1 / 45
        self.due = max(now - .05, self.due + count * self._tick_period())

    def _finish_run(self, status):
        self.job = None
        if self.restart is not None:
            settings, self.restart = self.restart, None
            self._launch(settings)
            return
        self.result = status
        if self.state is not Playback.PLAYING or self.index + 1 >= len(self.frames):
            self.state = Playback.PAUSED
        self._render()
        self._refresh()

    def _poll_run(self):
        while self.job is not None:
            try:
                event = self.job.events.get_nowait()
            except Empty:
                return
            if isinstance(event, End):
                self._finish_run(event.status)
                return
            if self.restart is not None:
                continue
            if isinstance(event, Arena):
                self.arena = event
                self._render_map()
                continue

            self.job.pending -= 1
            at_latest = self.index == len(self.frames) - 1
            self.frames.append(event)
            if self.index == -1 or (at_latest and self.state in (Playback.PLAYING, Playback.STEPPING)):
                self.index += 1
                self._display_tick()
            else:
                self._refresh()

    def _poll(self):
        self._poll_preview()
        self._poll_run()
        if self.state is Playback.PLAYING and monotonic() >= self.due:
            self._advance()
        active = self.state in (Playback.PLAYING, Playback.STEPPING) or (self.job and self.job.pending)
        delay_ms = 3 if active else 25
        self.poll_id = self.root.after(delay_ms, self._poll)

    def _refresh_controls(self):
        running = self.state is Playback.PLAYING
        paused = self.state is Playback.PAUSED
        ahead = self.index + 1 < len(self.frames) or self.job is not None
        key = (self.state, ahead, bool(self.job), bool(self.restart), self.result, self.index > 0,
               bool(self.frames), len(self.frames) > 1)
        if key == self.controls_key:
            return
        self.controls_key = key
        titles = PREVIEW_METRICS if self.state is Playback.IDLE else RUN_METRICS
        for label, text in zip(self.metric_titles, titles):
            label.configure(text=text)
        self.preview_button.configure(state='disabled' if self.restart else 'normal')
        self.start_button.configure(text='Restart run' if self.job else 'Start run',
                                    state='normal' if self.restart is None else 'disabled')
        self.back_button.configure(state='normal' if paused and self.index > 0 else 'disabled')
        play_label = 'Replay' if self.frames and not ahead else 'Play'
        self.play_button.configure(text='Pause' if running else play_label,
                                   state='normal' if running or paused and (ahead or len(self.frames) > 1)
                                   else 'disabled')
        self.step_button.configure(state='normal' if paused and ahead else 'disabled')
        label = self.state.value
        if self.restart is not None:
            label = 'Restarting…'
        elif self.result is not None:
            label = f'{label}  |  Result: {self.result}' if ahead else self.result
        self.status.configure(text=label)
        self.timeline.configure(state='normal' if len(self.frames) > 1 and self.restart is None else 'disabled')

    def _refresh(self):
        self._refresh_controls()
        self.timeline.set(max(0, self.index) / max(1, len(self.frames) - 1))
        if self.index < 0:
            metrics = ('—',) * 4
            if self.state is Playback.IDLE and self.arena and self.preview:
                settings = self.preview.settings
                width, height = self.preview.camera.size
                metrics = (f'{self.preview.route_cm / 100:.2f} m', f'{width} × {height}',
                           f'{settings.tilt:g}°', f'{settings.hfov:g}°')
            self.position.configure(text='0.00 s   ·   Tick 0')
        else:
            frame = self.frames[self.index]
            right, left = frame.wheels
            metrics = (f'{frame.progress_pct:.1f}%', f'{frame.error_cm:.2f} cm', f'{left:.0f}', f'{right:.0f}')
            self.position.configure(text=f'{frame.tick / CONTROL_HZ:.2f} s   ·   Tick {frame.tick}'
                                         f'   ·   Frame {self.index + 1} / {len(self.frames)}')
        for label, text in zip(self.metrics, metrics):
            label.configure(text=text)

    def _render(self):
        self._render_camera()
        self._render_map()

    def _render_camera(self):
        if self.state is Playback.IDLE:
            self.switch.pack_forget()
            self.camera_title.configure(text='Start camera')
            self.camera_legend.pack_forget()
            self.raw_legend.configure(text='Raw image at the starting pose')
            self.raw_legend.pack(pady=(0, 10))
            image = self.preview.camera if self.arena and self.preview else None
            self.camera_pane.show(image, resample=Image.Resampling.NEAREST)
            return
        if not self.switch.winfo_manager():
            self.camera_title.configure(text='Camera')
            self.switch.pack(side='right')
            self.raw_legend.configure(text='Raw camera feed')
        image = None
        raw = self.view.get() == 'Raw'
        legend, hidden = (self.raw_legend, self.camera_legend) if raw else (self.camera_legend, self.raw_legend)
        if not legend.winfo_manager():
            hidden.pack_forget()
            legend.pack(pady=(0, 10))
        if self.index >= 0:
            frame = self.frames[self.index]
            with Image.open(BytesIO(frame.raw if raw else frame.overlay)) as decoded:
                image = decoded.convert('RGB')
        self.camera_pane.show(image, resample=Image.Resampling.NEAREST if raw else Image.Resampling.BILINEAR)

    def _render_map(self):
        pane = self.map_pane
        bounds = pane.show(self.arena.image if self.arena else None, resample=Image.Resampling.BILINEAR)
        if bounds is None:
            self.dimensions.configure(text='')
            self.map_key.configure(text='')
            return
        pane.delete('robot')
        left, top, width, height = bounds
        source_w, source_h = self.arena.source_size
        sx, sy = width * PX_CM / source_w, height * PX_CM / source_h

        def project(point):
            return left + point[0] * sx, top + point[1] * sy

        map_bounds = (bounds, self.state is Playback.IDLE)
        if not pane.find_withtag('map-overlay') or map_bounds != self.map_bounds:
            self.map_bounds = map_bounds
            pane.delete('map-overlay')
            self.dimensions.configure(text=f'{source_w/PX_CM:g} × {source_h/PX_CM:g} cm')
            key = f'{TILE_CM} cm grid'
            if self.state is not Playback.IDLE:
                key += '     •     Blue path: robot trail'
            elif self.arena.goal:
                key += '     •     Red stop strip'
            self.map_key.configure(text=key)
            for point, label, color in ((self.arena.start, 'Start', ACCENT),
                                        (self.arena.goal, 'Goal', GOAL_COLOR)):
                if point is not None:
                    self._map_marker(project(point), bounds, label, color)
        if self.index < 0:
            return
        x, y, heading = self.frames[self.index].pose
        cx, cy = project((x, y))
        radius = max(4, 7.5 * min(sx, sy))
        trail = [project(frame.pose) for frame in self.frames[max(0, self.index - 120):self.index:4]]
        if trail:
            trail.append((cx, cy))
            pane.create_line(*trail, fill='#1682c4', width=3, tags='robot')
        pane.create_oval(cx-radius, cy-radius, cx+radius, cy+radius, outline='#163553', fill='#1378cc', width=2,
                         tags='robot')
        pane.create_line(cx, cy, cx-radius*math.sin(heading), cy-radius*math.cos(heading),
                         fill='white', width=2, arrow='last', tags='robot')

    def _map_marker(self, point, bounds, label, color):
        pane = self.map_pane
        x, y = point
        left, top, width, height = bounds
        direction = 1 if x < left + width / 2 else -1
        tx = x + direction * 18
        ty = y + (14 if y < top + height / 2 else -14)
        tag = 'map-overlay'
        pane.create_line(x, y, tx, ty, fill=BG, width=2, tags=tag)
        pane.create_oval(x-4, y-4, x+4, y+4, fill=color, outline=BG, tags=(tag, label.lower()))
        text = pane.create_text(tx, ty, anchor='w' if direction > 0 else 'e', text=label, fill=color, tags=tag)
        x0, y0, x1, y1 = pane.bbox(text)
        badge = pane.create_rectangle(x0-4, y0-1, x1+4, y1+1, fill=BG, outline='', tags=tag)
        pane.tag_lower(badge, text)

    def close(self):
        self.root.after_cancel(self.poll_id)
        if self.job is not None:
            self.job.close()
        self.root.destroy()


def main():
    cv2.setNumThreads(1)
    ctk.set_appearance_mode('dark')
    root = ctk.CTk()
    Studio(root)
    root.mainloop()


if __name__ == '__main__':
    main()

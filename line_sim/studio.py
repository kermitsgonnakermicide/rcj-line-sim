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
from secrets import randbits
from tempfile import TemporaryDirectory
from threading import Event, Thread
from time import monotonic
from tkinter import filedialog, messagebox

import customtkinter as ctk
import cv2
from PIL import Image, ImageChops, ImageDraw, ImageTk

from .__main__ import run
from .camera_debug import LIGHTING
from .competition import COMPETITION
from .controller import CONTROL_HZ, SKID_VARIANT, VARIANTS
from .tiles import PX_CM, compile_course
from .verified import generate_competition_course

GENERATED = 'Random competition course'
PLUGIN = 'Local Python file'
COURSES = (*COMPETITION, GENERATED)
RATES = ('0.25×', '0.5×', '1×', '2×', '4×')
STACK_WIDTH = 1040
STACK_HEIGHT = 720
BG = '#111416'
PANEL = '#1a1f22'
INSET = '#0d1012'
CONTROL = '#293135'
HOVER = '#384347'
TEXT = '#eff4f2'
MUTED = '#a7b4b2'
ACCENT = '#81e6be'
ACCENT_HOVER = '#a6efd4'
GOAL_COLOR = '#ffa194'
TILE_CM = 30
MAP_LEGEND = f'{TILE_CM} cm tiles  ·  Start  /  Red goal'
OVERLAY_LEGEND = 'Violet: tape  ·  Yellow: markers\nGreen: turn  ·  Amber: steering'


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
    controller_path: Path | None
    engine: Path
    advanced_path: Path | None = None
    lighting: str = 'nominal'

    def prepare(self, out):
        name, compiled = self.course, None
        if self.course == GENERATED:
            name = f'competition-seed-{self.seed}'
            compiled = compile_course(generate_competition_course(self.seed))
        args = Namespace(out=out, view=False, summary_only=True, overlay_scale=4, tilt=self.tilt, hfov=self.hfov,
                         speed=self.speed, noise=self.noise, lighting=self.lighting, seed=self.seed, engine=self.engine,
                         controller=self.controller, controller_file=self.controller_path,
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
    IDLE = auto()
    PLAYING = auto()
    PAUSED = auto()
    STEPPING = auto()


@dataclass(frozen=True)
class Arena:
    image: Image.Image
    source_size: tuple[int, int]
    start: tuple[float, float]
    goal: tuple[float, float] | None

    @classmethod
    def from_floor(cls, floor, start):
        source_size = floor.size
        image = floor.convert('RGB')
        image.thumbnail((1600, 1600), Image.Resampling.LANCZOS)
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
        self.thread = Thread(target=self._run, args=(settings, runner), name='line-sim-studio')
        self.thread.start()

    def request_tick(self):
        self.pending = True
        self.permit.set()

    def cancel(self):
        self.cancelled.set()
        self.permit.set()

    def close(self):
        self.cancel()
        self.thread.join(timeout=.25)

    def _wait_tick(self):
        self.permit.wait()
        self.permit.clear()
        if self.cancelled.is_set():
            raise InterruptedError

    def _run(self, settings, runner):
        end = 'Stopped'
        try:
            with TemporaryDirectory(prefix='line-studio-') as directory:
                name, args, compiled = settings.prepare(Path(directory))
                arena_sent = False

                def on_tick(frame):
                    nonlocal arena_sent
                    if not arena_sent:
                        with Image.open(args.out / name / 'map.png') as floor:
                            self.events.put(Arena.from_floor(floor, frame.pose[:2]))
                        arena_sent = True
                    self.events.put(RecordedTick.capture(frame))

                if not self.cancelled.is_set():
                    result = runner(name, args, compiled, on_tick=on_tick, wait_tick=self._wait_tick)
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
        self.bind('<Configure>', lambda _: redraw())

    def show(self, image, *, resample):
        width, height = self.winfo_width(), self.winfo_height()
        if image is None:
            self.delete('all')
            self.photo = None
            self.fit = None
            self.create_text(width / 2, height / 2, text=self.placeholder, fill=MUTED)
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
            'course': COMPETITION[0], 'seed': '', 'speed': '0.6', 'noise': '0', 'tilt': '15', 'hfov': '62.2',
            'plant': 'Ideal', 'controller': SKID_VARIANT, 'engine': 'runs/luca-engine',
            'controller_path': '', 'advanced_path': '',
            'lighting': 'nominal',
        }.items()}
        self._build()
        self._refresh()
        self.poll_id = self.root.after(10, self._poll)

    def _build(self):
        outer = ctk.CTkFrame(self.root, fg_color='transparent')
        outer.pack(fill='both', expand=True, padx=20, pady=16)
        outer.columnconfigure(0, weight=1)
        outer.rowconfigure(1, weight=1)
        header = ctk.CTkFrame(outer, fg_color='transparent')
        header.grid(row=0, sticky='ew', pady=(0, 12))
        self._label(header, 'RCJ Line Studio', size=26, bold=True).pack(side='left')
        self._label(header, 'Rescue Line simulator', size=13, color=MUTED).pack(side='left', padx=14)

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
        camera = self.camera_panel = self._panel(self.views)
        camera_header = ctk.CTkFrame(camera, fg_color='transparent')
        camera_header.pack(fill='x', padx=12, pady=10)
        self._label(camera_header, 'Robot camera', size=16, bold=True).pack(side='left')
        self.view = tk.StringVar(master=self.root, value='Overlay')
        ctk.CTkSegmentedButton(camera_header, values=['Raw', 'Overlay'], variable=self.view,
                               fg_color=INSET, unselected_color=INSET, unselected_hover_color=HOVER,
                               selected_color=HOVER, selected_hover_color=HOVER, text_color=TEXT,
                               command=lambda _: self._render_camera()).pack(side='right')
        self.camera_pane = ImagePane(camera, 'Start a run to see the camera', self._render_camera)
        self.camera_pane.pack(fill='both', expand=True, padx=8, pady=(0, 8))
        self.camera_legend = self._label(camera, OVERLAY_LEGEND, color=MUTED, size=12, height=30)
        self.camera_legend.pack(pady=(0, 8))

        overview = self.map_panel = self._panel(self.views)
        map_header = ctk.CTkFrame(overview, fg_color='transparent', height=28)
        map_header.pack(fill='x', padx=12, pady=10)
        map_header.pack_propagate(False)
        self._label(map_header, 'Map', size=16, bold=True).pack(side='left')
        self.course_label = self._label(map_header, '', size=12, color=MUTED)
        self.course_label.pack(side='right', padx=(6, 0))
        self.map_pane = ImagePane(overview, 'No course loaded', self._render_map)
        self.map_pane.pack(fill='both', expand=True, padx=8, pady=(0, 8))
        self._label(overview, MAP_LEGEND, size=12, color=MUTED, height=30).pack(pady=(0, 8))

        metrics = self._panel(workspace)
        metrics.grid(row=1, sticky='ew', pady=(8, 0))
        metrics.columnconfigure(tuple(range(4)), weight=1, uniform='metrics')
        self.metrics = []
        for col, name in enumerate(('Progress', 'Line error', 'Left motor', 'Right motor')):
            self._label(metrics, name, size=11, color=MUTED).grid(row=0, column=col, pady=(5, 0))
            value = self._label(metrics, '—', size=17, bold=True)
            value.grid(row=1, column=col, pady=(0, 5))
            self.metrics.append(value)

        self.transport = transport = self._panel(outer)
        transport.grid(row=2, sticky='ew', pady=(12, 0))
        info = ctk.CTkFrame(transport, fg_color='transparent')
        info.pack(fill='x', padx=14, pady=(8, 0))
        self.position = self._label(info, '', color=MUTED, size=12)
        self.position.pack(side='left')
        self.status = self._label(info, '', color=ACCENT, size=12, wraplength=460, justify='right')
        self.status.pack(side='right')
        self.timeline = self._slider(transport, 0, 1, self._scrub)
        self.timeline.pack(fill='x', padx=14)
        controls = ctk.CTkFrame(transport, fg_color='transparent')
        controls.pack(fill='x', padx=14, pady=(3, 8))
        self.start_button = self._button(controls, 'Start run', self.start, primary=True, width=102)
        self.play_button = self._button(controls, 'Play', self._toggle_playback, width=76)
        self.step_button = self._button(controls, 'Step frame', self.step, width=88)
        for button in (self.start_button, self.play_button, self.step_button):
            button.pack(side='left', padx=(0, 6))
        speed = ctk.CTkFrame(controls, fg_color='transparent')
        speed.pack(side='right')
        self._label(speed, 'Playback speed', size=12, color=MUTED).pack(side='left', padx=(0, 8))
        self.rate = tk.StringVar(master=self.root, value='1×')
        self._option(speed, self.rate, RATES, width=76, command=lambda _: self._reset_clock()).pack(side='left')
        self._layout_views(False)
        self.root.bind('<Configure>', self._resize, add='+')

    def _resize(self, event):
        if event.widget == self.root:
            logical = self.root._reverse_window_scaling
            self._layout_views(logical(event.width) < STACK_WIDTH and logical(event.height) >= STACK_HEIGHT)

    def _layout_views(self, stacked):
        if stacked == self.stacked:
            return
        self.stacked = stacked
        self.views.columnconfigure(0, weight=1 if stacked else 6, uniform='view')
        self.views.columnconfigure(1, weight=0 if stacked else 5, uniform='' if stacked else 'view')
        self.views.rowconfigure(0, weight=1, uniform='view' if stacked else '')
        self.views.rowconfigure(1, weight=int(stacked), uniform='view' if stacked else '')
        self.camera_panel.grid(row=0, column=0, sticky='nsew', padx=(0, 0 if stacked else 10),
                               pady=(0, 8 if stacked else 0))
        self.map_panel.grid(row=int(stacked), column=0 if stacked else 1, sticky='nsew')

    @staticmethod
    def _label(parent, text, *, size=14, bold=False, color=TEXT, **kwargs):
        kwargs.setdefault('height', 0)
        return ctk.CTkLabel(parent, text=text, text_color=color,
                            font=ctk.CTkFont(size=size, weight='bold' if bold else 'normal'), **kwargs)

    @staticmethod
    def _button(parent, text, action, *, primary=False, **kwargs):
        return ctk.CTkButton(parent, text=text, command=action, height=32,
                             fg_color=ACCENT if primary else CONTROL, hover_color=ACCENT_HOVER if primary else HOVER,
                             text_color=BG if primary else TEXT, text_color_disabled=MUTED, **kwargs)

    @staticmethod
    def _panel(parent):
        return ctk.CTkFrame(parent, fg_color=PANEL, corner_radius=10)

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
        self._label(self.sidebar, 'Changes apply to the next run.', size=12, color=MUTED).pack(anchor='w', padx=14)
        config = ctk.CTkScrollableFrame(self.sidebar, width=224, fg_color='transparent', scrollbar_button_color=HOVER)
        config.pack(fill='both', expand=True, padx=8, pady=8)
        config.columnconfigure(0, weight=1)

        def field(key, label, *, choices=None, browse=None, scale=None, hint=None, parent=config):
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
                if hint:
                    self._label(row, hint, size=11, color=MUTED).grid(row=2, column=0, sticky='w', pady=(3, 0))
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
        seed_row = field('seed', 'Seed', hint='Leave blank for a new layout.')
        field('controller', 'Controller', choices=(*VARIANTS, PLUGIN))
        plugin_file = field('controller_path', 'Python file', browse=('Trusted Python controller', '*.py'))
        field('plant', 'Drive model', choices=('Ideal', 'Skid', 'Luca'))
        note = self._label(config, 'Skid model is not calibrated.', size=11, color=MUTED)
        note.grid(sticky='w', padx=4, pady=(0, 4))
        engine = field('engine', 'Luca folder', browse=())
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

        def show_relevant_paths(*_):
            plant = self.values['plant'].get()
            for widget, visible in (
                (seed_row, self.values['course'].get() == GENERATED),
                (plugin_file, self.values['controller'].get() == PLUGIN),
                (engine, plant == 'Luca'), (note, plant == 'Skid'),
            ):
                widget.grid() if visible else widget.grid_remove()

        for key in ('course', 'controller', 'plant'):
            self.values[key].trace_add('write', show_relevant_paths)
        show_relevant_paths()

    def _browse(self, var, filetype):
        args = {'parent': self.root}
        path = (filedialog.askopenfilename(**args, filetypes=[filetype]) if filetype else
                filedialog.askdirectory(**args))
        if path:
            var.set(path)

    def _settings(self):
        v = {key: var.get().strip() for key, var in self.values.items()}
        speed, noise, tilt, hfov = (float(v[key]) for key in ('speed', 'noise', 'tilt', 'hfov'))
        seed = (int(v['seed']) if v['seed'] else randbits(32)) if v['course'] == GENERATED else 0
        if not 0 < speed <= 1 or not math.isfinite(noise) or noise < 0 or seed < 0:
            raise ValueError('Base speed must be in (0, 1]. Noise and seed must be nonnegative.')
        if not -90 < tilt < 90 or not 0 < hfov < 180:
            raise ValueError('Tilt must be between −90° and 90°; FOV must be between 0° and 180°.')
        if v['controller'] == PLUGIN and not v['controller_path']:
            raise ValueError('Select a trusted Python controller file.')
        return Settings(v['course'], seed, speed, noise, tilt, hfov, v['plant'],
                        'baseline' if v['controller'] == PLUGIN else v['controller'],
                        Path(v['controller_path']).resolve() if v['controller'] == PLUGIN else None,
                        Path(v['engine']).resolve(),
                        Path(v['advanced_path']).resolve() if v['advanced_path'] else None,
                        lighting=v['lighting'])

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
        course_label = f'Seed {settings.seed}' if settings.course == GENERATED else settings.course
        self.course_label.configure(text=course_label)
        self.job = RunWorker(settings, self.runner)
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

    def _scrub(self, fraction):
        index = round(fraction * (len(self.frames) - 1))
        if self.restart is None and 0 <= index < len(self.frames):
            self.state = Playback.PAUSED
            if index != self.index:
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
        rate = float(self.rate.get().removesuffix('×'))
        self.due = max(monotonic(), self.due + 1 / (CONTROL_HZ * rate))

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
        active = self.state in (Playback.PLAYING, Playback.STEPPING) or (self.job and self.job.pending)
        delay_ms = 5 if active else 25
        self.poll_id = self.root.after(delay_ms, self._poll)

    def _refresh(self):
        running = self.state is Playback.PLAYING
        paused = self.state is Playback.PAUSED
        ahead = self.index + 1 < len(self.frames) or self.job is not None
        self.start_button.configure(text='Restart run' if self.job else 'Start run',
                                    state='normal' if self.restart is None else 'disabled')
        self.play_button.configure(text='Pause' if running else 'Play',
                                   state='normal' if running or paused and (ahead or len(self.frames) > 1)
                                   else 'disabled')
        self.step_button.configure(state='normal' if paused and ahead else 'disabled')
        label = {Playback.IDLE: 'Ready', Playback.PLAYING: 'Playing',
                 Playback.PAUSED: 'Paused', Playback.STEPPING: 'Stepping'}[self.state]
        if self.restart is not None:
            label = 'Restarting…'
        elif self.result is not None:
            label = f'{label}  |  {self.result}' if running else self.result
        self.status.configure(text=label)
        self.timeline.configure(state='normal' if len(self.frames) > 1 and self.restart is None else 'disabled')
        self.timeline.set(max(0, self.index) / max(1, len(self.frames) - 1))
        if self.index < 0:
            metrics = ('—',) * 4
            self.position.configure(text='0.00 s   ·   No frames recorded')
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
        image = None
        raw = self.view.get() == 'Raw'
        self.camera_legend.configure(text='Unannotated camera' if raw else OVERLAY_LEGEND)
        if self.index >= 0:
            frame = self.frames[self.index]
            with Image.open(BytesIO(frame.raw if raw else frame.overlay)) as decoded:
                image = decoded.convert('RGB')
        self.camera_pane.show(image, resample=Image.Resampling.NEAREST if raw else Image.Resampling.BILINEAR)

    def _render_map(self):
        pane = self.map_pane
        bounds = pane.show(self.arena.image if self.arena else None, resample=Image.Resampling.BILINEAR)
        if bounds is None:
            return
        pane.delete('map-overlay')
        left, top, width, height = bounds
        source_w, source_h = self.arena.source_size
        sx, sy = width * PX_CM / source_w, height * PX_CM / source_h

        def project(point):
            return left + point[0] * sx, top + point[1] * sy

        pane.create_rectangle(left, top, left + width - 1, top + height - 1,
                              outline='#687c75', tags='map-overlay')
        if self.index < 0:
            return
        x, y, heading = self.frames[self.index].pose
        cx, cy = project((x, y))
        radius = max(4, 7.5 * min(sx, sy))
        trail = [project(frame.pose) for frame in self.frames[max(0, self.index - 120):self.index:4]]
        if trail:
            trail.append((cx, cy))
            pane.create_line(*trail, fill='#1682c4', width=2, tags='map-overlay')
        if pane.winfo_width() >= 110 and height >= 32:
            for point, label, color in ((self.arena.start, 'START', ACCENT),
                                        (self.arena.goal, 'GOAL', GOAL_COLOR)):
                if point is not None:
                    self._map_marker(project(point), bounds, label, color)
        pane.create_oval(cx-radius, cy-radius, cx+radius, cy+radius, outline='#164c88', width=2,
                         tags='map-overlay')
        pane.create_line(cx, cy, cx-radius*math.sin(heading), cy-radius*math.cos(heading),
                         fill='#164c88', width=2, arrow='last', tags='map-overlay')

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

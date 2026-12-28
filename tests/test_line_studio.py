import time
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event

import numpy as np
from PIL import Image, ImageDraw

try:
    import tkinter as tk
except ImportError:
    tk = None
else:
    import customtkinter as ctk

    from line_sim.__main__ import TickFrame, run
    from line_sim.studio import COURSES, GENERATED, Arena, Playback, Preview, RunWorker, Settings, Studio


@unittest.skipIf(tk is None, 'Tk is not installed')
class ArenaTest(unittest.TestCase):
    def test_green_previews_match_first_camera_frame(self):
        class FirstFrame(Exception):
            pass

        for name in ('green-left', 'green-right', 'green-skips'):
            with self.subTest(course=name), TemporaryDirectory() as directory:
                self.assertIn(name, COURSES)
                settings = Settings(name, noise=.3, lighting='shadow')
                preview = Preview.build(settings)

                def check(frame, preview=preview):
                    np.testing.assert_array_equal(np.asarray(preview.camera), frame.raw[:, :, ::-1])
                    raise FirstFrame

                with self.assertRaises(FirstFrame):
                    run(*settings.prepare(Path(directory)), on_tick=check)

    def test_tile_seams_preserve_course_paint(self):
        floor = Image.new('RGB', (900, 600), '#f5f5f5')
        draw = ImageDraw.Draw(floor)
        draw.line((100, 0, 100, 599), fill='#181818', width=17)
        draw.rectangle((290, 320, 310, 340), fill='#20aa20')
        draw.rectangle((500, 440, 699, 459), fill='#cd1914')

        arena = Arena.from_floor(np.asarray(floor)[:, :, ::-1], (10., 55.))
        self.assertEqual(arena.start, (10., 55.))
        self.assertEqual(arena.goal, (60., 45.))
        self.assertNotEqual(arena.image.getpixel((300, 10)), floor.getpixel((300, 10)))
        for point in ((100, 300), (300, 330), (600, 450)):
            self.assertEqual(arena.image.getpixel(point), floor.getpixel(point))

    def test_goal_is_optional(self):
        self.assertIsNone(Arena.from_floor(np.full((600, 300, 3), 255, np.uint8), (15., 50.)).goal)

    def test_downsampled_map_keeps_goal_in_world_coordinates(self):
        floor = np.full((600, 2400, 3), 245, np.uint8)
        floor[120:180, 1700:1900] = (20, 25, 205)
        arena = Arena.from_floor(floor, (15., 45.))
        self.assertEqual(arena.source_size, (2400, 600))
        self.assertEqual(arena.image.size, (1600, 400))
        np.testing.assert_allclose(arena.goal, (180., 15.), atol=.1)


@unittest.skipIf(tk is None, 'Tk is not installed')
class StudioSmokeTest(unittest.TestCase):
    def test_closing_wakes_paused_worker(self):
        waiting = Event()

        def runner(*args, wait_tick, **kwargs):
            waiting.set()
            wait_tick()

        job = RunWorker(Settings('offset-straight'), runner)
        self.addCleanup(job.close)
        self.assertTrue(waiting.wait(2))
        job.close()
        self.assertFalse(job.thread.is_alive())

    def open_studio(self, runner):
        try:
            ctk.set_appearance_mode('dark')
            root = ctk.CTk()
        except tk.TclError as exc:
            self.skipTest(f'Tk display unavailable: {exc}')

        studio = Studio(root, runner)
        self.addCleanup(studio.close)
        root.update()
        return studio

    def wait_for(self, studio, predicate):
        deadline = time.monotonic() + 4
        while time.monotonic() < deadline:
            studio.root.update()
            if predicate():
                return
            time.sleep(.002)
        self.fail(f'Timed out at {studio.status.cget("text")}, frame {studio.index}')

    def check_preview_and_settings(self, studio):
        self.assertEqual(studio.values['controller'].get(), 'contour-p')
        self.assertTrue(studio.sidebar.winfo_viewable())
        self.wait_for(studio, lambda: studio.arena is not None)
        self.assertIs(studio.state, Playback.IDLE)
        self.assertIsNotNone(studio.camera_pane.photo)
        self.assertTrue(studio.map_pane.coords('start'))
        self.assertIsNone(studio.job)
        self.assertFalse(studio.advanced.winfo_manager())
        studio.advanced_button.invoke()
        self.assertEqual(studio.advanced.winfo_manager(), 'grid')
        studio.advanced_button.invoke()
        self.assertFalse(studio.advanced.winfo_manager())

        studio.values['course'].set(GENERATED)
        self.assertEqual(studio._settings(preview=True).seed, studio._settings().seed)
        studio.values['seed'].set('27')
        self.assertEqual(studio._settings().layout, (GENERATED, 27))
        studio.values['course'].set('offset-straight')
        studio.values['plant'].set('Skid')
        _, args, _ = studio._settings().prepare(None)
        self.assertTrue(args.skid)
        self.assertFalse(args.ideal)
        studio.values['plant'].set('Ideal')

    def test_playback_and_views(self):
        continue_run = Event()

        def runner(name, args, compiled, *, on_arena, on_tick, wait_tick):
            self.assertEqual((name, args.speed, args.ideal, args.lighting), ('offset-straight', 0.5, True, 'shadow'))
            floor = np.full((720, 300, 3), 240, dtype=np.uint8)
            floor[90:110, 160:240] = (20, 25, 205)
            on_arena(floor, (12., 32.))
            raw = np.zeros((24, 32, 3), dtype=np.uint8)
            overlay = np.full_like(raw, (0, 0, 255))
            for tick in range(8):
                if tick == 1:
                    continue_run.wait()
                wait_tick()
                on_tick(TickFrame(tick, (12., 32. - tick, 0.), tick * 10., .25, (5, 8), raw, overlay))
            return {'status': 'finished'}

        studio = self.open_studio(runner)
        root = studio.root
        self.addCleanup(continue_run.set)

        def camera_pixel():
            return root.tk.call(str(studio.camera_pane.photo), 'get', 0, 0)

        self.check_preview_and_settings(studio)
        studio.values['speed'].set('0.5')
        studio.values['lighting'].set('shadow')
        studio.rate.set('0.25×')
        studio.start_button.invoke()
        self.wait_for(studio, lambda: studio.index == 0)
        studio.play_button.invoke()
        self.assertIs(studio.state, Playback.PAUSED)
        self.assertIsNotNone(studio.map_pane.photo)
        self.assertEqual(camera_pixel(), (255, 0, 0))
        self.assertEqual(studio.arena.goal, (20., 10.))

        def marker_position(tag):
            x0, y0, x1, y1 = studio.map_pane.coords(tag)
            left, top = studio.map_pane.coords('pane-image')
            photo = studio.map_pane.photo
            return ((x0 + x1 - 2 * left) / 2 / photo.width() * 30,
                    (y0 + y1 - 2 * top) / 2 / photo.height() * 72)

        original_geometry = root.geometry()
        for size in (original_geometry, '780x560', original_geometry):
            root.geometry(size)
            root.update()
            if size == '780x560':
                # Hosted Windows desktops can cap the window below the stacking threshold.
                for height in (760, 560):
                    root.event_generate('<Configure>', width=780, height=height)
                    root.update_idletasks()
                    if height == 760:
                        self.assertGreater(studio.inspector.winfo_y(), studio.map_panel.winfo_y())
                    else:
                        self.assertGreater(studio.inspector.winfo_x(), studio.map_panel.winfo_x())
            self.assertTrue(studio.step_button.winfo_viewable())
            self.assertTrue(studio.timeline.winfo_viewable())
            self.assertLess(studio.sidebar.winfo_x(), studio.views.master.winfo_x())
            self.assertLess(studio.sidebar.winfo_rooty(), studio.transport.winfo_rooty())
            self.wait_for(studio, lambda: studio.map_pane.photo.height() == studio.map_pane.winfo_height())
            for tag, (x, y) in (('start', (12, 32)), ('goal', (20, 10))):
                world_x, world_y = marker_position(tag)
                self.assertAlmostEqual(world_x, x)
                self.assertAlmostEqual(world_y, y)

        studio.view.set('Raw')
        studio._render_camera()
        self.assertEqual(camera_pixel(), (0, 0, 0))

        map_photo = studio.map_pane.photo
        studio.step_button.invoke()
        continue_run.set()
        self.wait_for(studio, lambda: studio.index == 1 and studio.state is Playback.PAUSED)
        self.assertEqual(studio.metrics[0].cget('text'), '10.0%')
        self.assertIs(studio.map_pane.photo, map_photo)
        studio._scrub(0)
        self.assertEqual(studio.index, 0)
        studio.step_button.invoke()
        self.assertEqual((studio.index, len(studio.frames)), (1, 2))
        studio.back_button.invoke()
        self.assertEqual((studio.index, len(studio.frames)), (0, 2))
        self.assertEqual(studio.back_button.cget('state'), 'disabled')

        studio.rate.set('4×')
        studio.play_button.invoke()
        self.wait_for(studio, lambda: studio.result == 'finished')
        self.assertEqual((studio.index, len(studio.frames)), (7, 8))
        self.assertEqual(studio.play_button.cget('text'), 'Replay')
        studio.play_button.invoke()
        self.assertEqual(studio.index, 0)
        studio.values['course'].set('green-right')
        studio.preview_button.invoke()
        self.wait_for(studio, lambda: studio.arena is not None)
        self.assertEqual(studio.preview.settings.course, 'green-right')
        self.assertEqual(studio.frames, [])


if __name__ == '__main__':
    unittest.main()

import time
import unittest
from threading import Event

import cv2
import numpy as np
from PIL import Image, ImageDraw

try:
    import tkinter as tk
except ImportError:
    tk = None


@unittest.skipIf(tk is None, 'Tk is not installed')
class ArenaTest(unittest.TestCase):
    def test_tile_seams_preserve_course_paint(self):
        from line_sim.studio import Arena

        floor = Image.new('RGB', (900, 600), '#f5f5f5')
        draw = ImageDraw.Draw(floor)
        draw.line((100, 0, 100, 599), fill='#181818', width=17)
        draw.rectangle((290, 320, 310, 340), fill='#20aa20')
        draw.rectangle((500, 440, 699, 459), fill='#cd1914')

        arena = Arena.from_floor(floor, (10., 55.))
        self.assertEqual(arena.start, (10., 55.))
        self.assertEqual(arena.goal, (60., 45.))
        self.assertNotEqual(arena.image.getpixel((300, 10)), floor.getpixel((300, 10)))
        for point in ((100, 300), (300, 330), (600, 450)):
            self.assertEqual(arena.image.getpixel(point), floor.getpixel(point))

    def test_goal_is_optional(self):
        from line_sim.studio import Arena

        self.assertIsNone(Arena.from_floor(Image.new('RGB', (300, 600), 'white'), (15., 50.)).goal)


@unittest.skipIf(tk is None, 'Tk is not installed')
class StudioSmokeTest(unittest.TestCase):
    def test_closing_wakes_paused_worker(self):
        from line_sim.studio import RunWorker

        waiting = Event()

        class Settings:
            def prepare(self, directory):
                return 'example', None, None

        def runner(name, args, compiled, *, on_tick, wait_tick):
            waiting.set()
            wait_tick()

        job = RunWorker(Settings(), runner)
        self.addCleanup(job.close)
        self.assertTrue(waiting.wait(2))
        job.close()
        self.assertFalse(job.thread.is_alive())

    def test_playback_and_views(self):
        from line_sim.__main__ import TickFrame
        from line_sim.studio import GENERATED, Playback, Studio, ctk

        try:
            ctk.set_appearance_mode('dark')
            root = ctk.CTk()
        except tk.TclError as exc:
            self.skipTest(f'Tk display unavailable: {exc}')

        continue_run = Event()

        def runner(name, args, compiled, *, on_tick, wait_tick):
            self.assertEqual((name, args.speed, args.ideal, args.lighting), ('competition-ring', 0.5, True, 'shadow'))
            path = args.out / name / 'map.png'
            path.parent.mkdir()
            floor = np.full((720, 300, 3), 240, dtype=np.uint8)
            floor[90:110, 160:240] = (20, 25, 205)
            cv2.imwrite(str(path), floor)
            raw = np.zeros((24, 32, 3), dtype=np.uint8)
            overlay = np.full_like(raw, (0, 0, 255))
            for tick in range(8):
                if tick == 1:
                    continue_run.wait()
                wait_tick()
                on_tick(TickFrame(tick, (12., 32. - tick, 0.), tick * 10., .25, (5, 8), raw, overlay))
            return {'status': 'finished'}

        studio = Studio(root, runner)
        self.assertEqual(studio.values['controller'].get(), 'lighting-skid-gyro')
        self.addCleanup(studio.close)
        self.addCleanup(continue_run.set)
        root.update()

        def wait_for(predicate):
            deadline = time.monotonic() + 4
            while time.monotonic() < deadline:
                root.update()
                if predicate():
                    return
                time.sleep(.002)
            self.fail(f'Timed out at {studio.status.cget("text")}, frame {studio.index}')

        def camera_pixel():
            return root.tk.call(str(studio.camera_pane.photo), 'get', 0, 0)

        self.assertTrue(studio.sidebar.winfo_viewable())
        self.assertFalse(studio.advanced.winfo_manager())
        studio.advanced_button.invoke()
        self.assertEqual(studio.advanced.winfo_manager(), 'grid')
        studio.advanced_button.invoke()
        self.assertFalse(studio.advanced.winfo_manager())
        studio.values['course'].set(GENERATED)
        studio.values['seed'].set('27')
        self.assertEqual((studio._settings().course, studio._settings().seed), (GENERATED, 27))
        studio.values['course'].set('competition-ring')
        studio.values['speed'].set('0.5')
        studio.values['lighting'].set('shadow')
        studio.rate.set('0.25×')
        studio.start_button.invoke()
        wait_for(lambda: studio.index == 0)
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
        for size in (original_geometry, '780x560', '780x760', original_geometry):
            root.geometry(size)
            root.update()
            self.assertTrue(studio.step_button.winfo_viewable())
            self.assertTrue(studio.timeline.winfo_viewable())
            self.assertLess(studio.sidebar.winfo_x(), studio.views.master.winfo_x())
            self.assertLess(studio.sidebar.winfo_rooty(), studio.transport.winfo_rooty())
            if size == '780x760':
                self.assertGreater(studio.map_panel.winfo_y(), studio.camera_panel.winfo_y())
            if size == '780x560':
                self.assertGreater(studio.map_panel.winfo_x(), studio.camera_panel.winfo_x())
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
        wait_for(lambda: studio.index == 1 and studio.state is Playback.PAUSED)
        self.assertEqual(studio.metrics[0].cget('text'), '10.0%')
        self.assertIs(studio.map_pane.photo, map_photo)
        studio._scrub(0)
        wait_for(lambda: studio.index == 0)
        studio.step_button.invoke()
        self.assertEqual((studio.index, len(studio.frames)), (1, 2))

        studio.rate.set('4×')
        studio.play_button.invoke()
        wait_for(lambda: studio.result == 'finished')
        self.assertEqual((studio.index, len(studio.frames)), (7, 8))
        studio.play_button.invoke()
        self.assertEqual(studio.index, 0)


if __name__ == '__main__':
    unittest.main()

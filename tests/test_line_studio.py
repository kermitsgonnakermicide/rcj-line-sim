import time
import unittest

import cv2
import numpy as np

try:
    import tkinter as tk
except ImportError:
    tk = None


@unittest.skipIf(tk is None, 'Tk is not installed')
class StudioSmokeTest(unittest.TestCase):
    def test_playback_and_views(self):
        from line_sim.__main__ import TickFrame
        from line_sim.studio import Playback, Studio

        try:
            root = tk.Tk()
        except tk.TclError as exc:
            self.skipTest(f'Tk display unavailable: {exc}')
        root.withdraw()

        def runner(name, args, compiled, *, on_tick, wait_tick):
            self.assertEqual((name, args.speed, args.ideal), ('offset-straight', 0.5, True))
            path = args.out / name / 'map.png'
            path.parent.mkdir()
            cv2.imwrite(str(path), np.full((450, 300, 3), 240, dtype=np.uint8))
            raw = np.zeros((24, 32, 3), dtype=np.uint8)
            overlay = np.full_like(raw, (0, 0, 255))
            for tick in range(8):
                wait_tick()
                on_tick(TickFrame(tick, (12., 32. - tick, 0.), tick * 10., .25, (5, 8), raw, overlay))
            return {'status': 'finished'}

        studio = Studio(root, runner)
        self.addCleanup(studio.close)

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

        studio.values['speed'].set('0.5')
        studio.rate.set('0.25')
        studio.buttons['Start'].invoke()
        wait_for(lambda: studio.index == 0)
        studio.buttons['Pause'].invoke()
        self.assertIs(studio.state, Playback.PAUSED)
        self.assertIsNotNone(studio.map_pane.photo)
        self.assertEqual(camera_pixel(), (255, 0, 0))
        studio.view.set('Raw')
        studio._render_camera()
        self.assertEqual(camera_pixel(), (0, 0, 0))

        studio.buttons['Step'].invoke()
        wait_for(lambda: studio.index == 1 and studio.state is Playback.PAUSED)
        studio.timeline.set(0)
        wait_for(lambda: studio.index == 0)
        studio.buttons['Step'].invoke()
        self.assertEqual((studio.index, len(studio.frames)), (1, 2))

        studio.rate.set('4')
        studio.buttons['Play'].invoke()
        wait_for(lambda: studio.result == 'finished')
        self.assertEqual((studio.index, len(studio.frames)), (7, 8))
        studio.buttons['Play'].invoke()
        self.assertEqual(studio.index, 0)


if __name__ == '__main__':
    unittest.main()

# Simulator CLI and controller API

From the repository root with Python 3.12 or later and stable Rust:

```sh
python -m pip install .
python -m line_sim --summary-only
python -m line_sim --course slalom --view
python -m line_sim --skid --course offset-straight --summary-only
```

The default run uses the bundled contour example and ideal drive on `offset-straight` and `slalom`. Use `--competition`, `--stress`, or `--tile-course` to exercise harder layouts with your own controller. See [assumptions](../SIMULATION_ASSUMPTIONS.md) and the [tile format](TILES.md).

Runs write maps and results to `runs/line-sim/` by default. Use `--out` to choose a directory, `--trace` for per-tick poses and wheel commands, and `--summary-only` to skip maps, previews and animated replay. A failed course returns a nonzero exit code. The judge tracks ordered route progress independently of the controller. A compiled tile course also requires a stationary hold at the red goal.

## Controller API

The [bundled example](controller.py) doubles as a standalone plugin. A `.py` controller file must define `create_controller(camera, speed)`. The factory receives the camera calibration and requested base speed in `(0, 1]`. The returned object implements `update(frame, tick, yaw_rate=None)`. It receives a BGR `uint8` frame and a tick counter at 30 Hz. Return finite wheel commands in `(right, left)` order, with full power at ±255. Positive commands move the wheels forward.

- Return `(0, 0)` to signal line loss. A truthy `maneuver` allows a temporary stop without ending the run. A truthy `hold` asks the judge to check for a stationary red-goal stop.
- Set `gyro = True` to receive the previous tick's clockwise yaw rate in degrees per second. Use `--gyro-bias`, `--gyro-noise`, `--gyro-seed` and `--gyro-zero-ticks` to vary the simulated readings.
- Set `dark`, `green`, or `red_mask` to provide overlay masks. Use `(x, y)` pixels for `target` or `junction` and set `junction_turn` to `left`, `right`, or `u_turn` to annotate a branch choice.

Load plugins explicitly with `--controller-file path/to/controller.py`. They run with your permissions. Do not load untrusted code.

## Camera and drive settings

Use `--lighting`, `--noise` and `--seed` to vary the rendered camera image. Tilt is forward from vertical, FOV is horizontal, and mount distances (`--hole-back`, `--hole-side`, `--lens-height`) are in cm. Positive `hole_side` moves the camera right. `--yaw-gain` scales commanded differential steering and `--no-reverse` clamps negative requests. `--skid-config` takes SI parameter overrides in JSON. Studio's **Advanced JSON** also accepts `hole_back`, `hole_side`, `lens_height`, `yaw_gain`, `no_reverse`, `skid_settings`, `gyro_bias`, `gyro_noise`, `gyro_seed`, and `gyro_zero_ticks`.

## Generate a course

Use a seed to reproduce a Studio competition layout. Skip `--competition` for a smaller practice course.

```sh
python -m line_sim.course_check --competition --seed 7 --save-course course.json --preview course.png
python -m line_sim --tile-course course.json --controller-file your_controller.py
```

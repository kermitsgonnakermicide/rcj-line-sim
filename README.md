# RCJ Line Studio

A desktop simulator for RoboCupJunior Rescue Line. It runs Python controllers against synthetic camera frames and reports progress against a separate ordered route. It does not connect to a robot.

```sh
python -m pip install .
python -m line_sim.studio
python -m line_sim --ideal --course square-right
```

Python 3.12+ and Tk are required for the source app. Some Linux systems package Tk separately as `python3-tk`. Use the source install when a controller needs extra libraries: install them in the same Python environment. Select only trusted `.py` files. They execute with your permissions, with no sandbox. See the [controller example](examples/line_follower.py).

The app runs at fixed simulation ticks. Playback speed changes wall-clock pacing, not simulated time or control gains. Scrubbing displays previous frames without rolling back controller state. The camera, map, and telemetry are separate. CLI runs can export PNG maps, GIFs, CSV traces, and JSON results.

[Tile format](line_sim/TILES.md) · [CLI and experiments](line_sim/README.md) · [Benchmarks](BENCHMARKS.md) · [Roadmap](MASTER_PLAN.md)

Generated courses and custom tile files use the same validator. A passing geometry check does not certify referee legality or prove that a particular robot can drive the course. Terrain, collisions, evacuation and real sensor calibration are not validated by the flat model.

Choose **Generated (seeded)** to build a route from the tile library. Optionally select a custom tile library in the **Course / tile JSON** field, or use **Custom tile JSON** to load a complete authored course. **Advanced JSON** accepts `hole_back`, `hole_side`, `lens_height`, `yaw_gain`, `no_reverse`, `skid_settings`, `gyro_bias`, `gyro_noise`, `gyro_seed`, and `gyro_zero_ticks` with the same units as the CLI; `skid_settings` takes the SI overrides used by `--skid-config`.

To require a candidate to pass the checked rules and finish with one of the bundled plants and controllers, run `python -m line_sim.course_check --seed 7 --drive ideal --save-course course.json`. Use `--course` to check an authored route instead. A failed check exits nonzero and does not save the candidate. A drive pass applies only to the selected plant, controller, and settings.

## Performance

Keep controllers in Python. A two-course ideal-drive profile spent 11.4 of 12.9 wall-clock seconds building two corner template banks. Camera rendering took 0.16 seconds across 776 ticks. The reported warm-path p95 controller time was 1.04–1.33 ms on that desktop, below the 33 ms tick budget. This was a CLI profile, not an app or skid-plant latency test. Reuse or precompute the template banks before considering a Rust extension; profile heavier plants and camera models separately.

## Windows app

```sh
python -m pip install ".[build]"
python -m PyInstaller --noconfirm --windowed --paths . --name RCJLineStudio scripts/studio_launcher.py
```

Run `dist/RCJLineStudio/RCJLineStudio.exe` and keep its adjacent files. The app bundles Python and the simulator dependencies. It is not the recommended runtime for plugins that use arbitrary third-party packages. A [GitHub Actions template](scripts/github-actions.example.yml) is available for test and build automation.

## License and optional integrations

Original code is MIT licensed. The legacy Luca engine, robot code, and trained model are not redistributed here. The bundled ideal and skid plants run without them. The Luca adapter and silver experiments are optional compatibility paths for people who supply those dependencies separately. Third-party Python libraries retain their own licenses.

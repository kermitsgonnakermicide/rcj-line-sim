# RCJ Line Studio

A desktop simulator for RoboCupJunior Rescue Line. It runs Python controllers against synthetic camera frames and reports progress against a separate ordered route. It is an independent project, not an official RoboCupJunior tool, and does not connect to a robot.

![RCJ Line Studio showing a right-turn decision in the camera overlay, the full-size course map, run settings, and playback controls](docs/images/studio-junction.png)

*The controller reads a green marker and chooses the right turn on random course seed 7.*

## Get started

**Windows x64:** Check [GitHub Releases](https://github.com/kermitsgonnakermicide/rcj-line-sim/releases) for the portable ZIP. Extract the entire archive and run `RCJLineStudio.exe` inside it. Keep the `_internal` folder next to the executable. The ZIP does not require Python or an installer. Preview builds are unsigned.

**From source:** In a checkout of this repository, use Python 3.12 or later in a virtual environment:

```sh
python -m pip install .
python -m line_sim.studio
python -m line_sim --ideal --controller lighting-skid-gyro --course competition-ring --summary-only
```

The Studio window requires Tk. On some Linux distributions, you need to install it separately, for example with `python3-tk` on Debian or Ubuntu. Use `python -m tkinter` to check your install. The Windows ZIP is the only prebuilt download; other platforms use the source install.

Use the source install when a controller needs extra libraries: install them in the same Python environment. Select only trusted `.py` files. They execute with your permissions, with no sandbox. See the [controller example](examples/line_follower.py).

## Run a course

Select a course and drive model in the **Settings** sidebar, then click **Start run** in the bottom control bar. There is no separate settings dialog or **Done** button.

Use the bottom controls to pause or resume, step one frame at a time, scrub the timeline, or choose a playback speed. The camera and map sit side by side in short or wide windows and stack in tall, narrow windows.

<details>
<summary>See the compact layout</summary>

![Compact RCJ Line Studio window with the camera and map side by side and playback controls along the bottom](docs/images/studio-compact.png)

</details>

The app runs at fixed simulation ticks. Playback speed changes wall-clock pacing, not simulated time or control gains. Scrubbing displays previous frames without rolling back controller state. CLI runs can export PNG maps, GIFs, CSV traces, and JSON results.

Switch the camera between **Raw** and **Overlay**. Overlay always shows a status, aim coordinates when available, and motor commands or the chosen turn. Violet outlines the tape, yellow boxes the green markers, and amber shows steering. A green arrow marks the chosen junction exit. Raw has no annotations.

[Tile format](line_sim/TILES.md) · [CLI and experiments](line_sim/README.md) · [Benchmarks](BENCHMARKS.md) · [Roadmap](MASTER_PLAN.md)

Generated courses and custom tile files use the same validator. A passing geometry check does not certify referee legality or prove that a particular robot can drive the course. Terrain, collisions, evacuation and real sensor calibration are not validated by the flat model.

Studio offers two fixed courses and **Random competition course**. All use a 4.2 × 3.6 m floor and 30 × 30 cm tiles. The fixed `competition-ring` and `competition-broken` each use 53 route tiles and differ in which roundabout comes first and where the zigzags, gaps, and junctions appear. The older layouts are available in the CLI as `legacy-competition-ring` and `legacy-competition-broken`. Random courses use at least 46 route tiles. Leave **Seed** blank for a new random layout, or enter the seed shown in the header to replay one. These courses do not simulate evacuation or raised terrain.

**Arena lighting** (CLI: `--lighting`) offers nominal, dim, warm, cool, shadow, and glare presets. The seed places the shadow and glare bands on the floor. Lighting changes the camera pixels, not the map or the physics. The experimental controllers `lighting-adaptive` and `sharp-fold` let you test adaptive exposure handling and sharper zigzag turns separately. `lighting-sharp-fold` combines them.

Studio defaults to `lighting-skid-gyro`, with `baseline` still selectable for comparison. The preset slows tape following, increases differential steering, and uses gyro feedback to finish pivots. Leave wheel reverse enabled. This tuning has not been tested on the robot.

**Advanced JSON** accepts `hole_back`, `hole_side`, `lens_height`, `yaw_gain`, `no_reverse`, `skid_settings`, `gyro_bias`, `gyro_noise`, `gyro_seed`, and `gyro_zero_ticks` with the same units as the CLI; `skid_settings` takes the SI overrides used by `--skid-config`.

To export a random Studio layout, run `python -m line_sim.course_check --competition --seed 7 --save-course course.json`. For a fixed layout, replace `--competition --seed 7` with `--fixed competition-ring` or `--fixed competition-broken`. Add `--drive ideal --controller lighting-skid-gyro` to require a reference drive to finish. A failed check exits nonzero and does not save the course.

## Development

From the repository root, run `python -m unittest discover -s tests` after installing. GUI tests need a graphical desktop and skip if Tk cannot open a window.

Use `python -m line_sim.replay_regressions NEW_OUTPUT SAVED_COHORT [SAVED_COHORT ...]` to replay saved `trial-*/case.json` and `result.json` pairs. A lost finish fails the command even if more courses finish overall. Add `--require-all` to require a finish on every course, including previously failing courses.

See [release notes](CHANGELOG.md) for known issues and [release instructions](RELEASE.md) to build and verify the packages. To [report a problem](https://github.com/kermitsgonnakermicide/rcj-line-sim/issues), include the app version, course or seed, controller, drive model, lighting and noise settings, and steps to reproduce it.

## License and optional integrations

Original code is MIT licensed. The legacy Luca engine, robot code, and trained model are not redistributed here. The bundled ideal and skid plants run without them. The Luca adapter and silver experiments are optional compatibility paths for people who supply those dependencies separately. Third-party Python libraries retain their own licenses.

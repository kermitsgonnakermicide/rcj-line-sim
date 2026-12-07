# RCJ Line Studio

A desktop simulator for RoboCupJunior Rescue Line. It runs Python controllers against synthetic camera frames and reports progress against a separate ordered route. It is an independent project, not an official RoboCupJunior tool, and does not connect to a robot.

![RCJ Line Studio showing the contour target, wheel commands, and route progress on the slalom](docs/images/studio-demo.png)

## Get started

**Windows x64:** Check [GitHub Releases](https://github.com/kermitsgonnakermicide/rcj-line-sim/releases) for the portable ZIP. Extract the entire archive and run `RCJLineStudio.exe` inside it. Keep the `_internal` folder next to the executable. The ZIP does not require Python or an installer. Preview builds are unsigned.

**From source:** In a checkout of this repository, use Python 3.12 or later in a virtual environment:

```sh
python -m pip install .
python -m line_sim.studio
python -m line_sim --summary-only
```

The Studio window requires Tk. On some Linux distributions, you need to install it separately, for example with `python3-tk` on Debian or Ubuntu. Use `python -m tkinter` to check your install. The Windows ZIP is the only prebuilt download; other platforms use the source install.

## Run a course

Start with `offset-straight` or `slalom` and the ideal drive. Select a course and drive model in the **Run settings** sidebar, then click **Start run**.

Use the bottom controls to pause or resume, step one frame at a time, scrub the timeline, or choose a playback speed. The camera and map sit side by side in short or wide windows and stack in tall, narrow windows.

The app runs at fixed simulation ticks. Playback speed changes wall-clock pacing, not simulated time or control gains. Scrubbing displays previous frames without rolling back controller state. CLI runs can export PNG maps, GIFs, CSV traces, and JSON results.

Switch the camera between **Raw** and **Overlay**. The example outlines the thresholded tape in violet, draws the aim point in amber, and reports wheel commands. A custom controller can also supply marker masks and its chosen junction exit.

[Tile format](line_sim/TILES.md) · [CLI guide](line_sim/README.md) · [Benchmarks](BENCHMARKS.md)

Generated courses and custom tile files use the same validator. A passing geometry check does not certify referee legality or prove that a particular robot can drive the course. Terrain, collisions, evacuation and real sensor calibration are not validated by the flat model.

Studio also offers `competition-ring`, `competition-broken`, and **Random competition course**. These use a 4.2 × 3.6 m floor and 30 × 30 cm tiles. Leave **Seed** blank for a new random layout or enter the seed shown in the header to replay one. Use a custom controller to attempt these courses.

**Arena lighting** (CLI: `--lighting`) offers nominal, dim, warm, cool, shadow, and glare presets. The seed places the shadow and glare bands on the floor. Lighting changes the camera pixels, not the map or the physics.

## Write a controller

The bundled [example controller](line_sim/controller.py), `contour-p`, thresholds the lower half of the frame, finds the largest dark contour, and steers in proportion to its horizontal offset from center. It stops when the contour disappears. It does not handle gaps, green junction markers, sharp turns, or red goals.

Copy the example to a `.py` file and select **Local Python file** in Studio, or run it from the checkout:

```sh
python -m line_sim --course slalom --controller-file line_sim/controller.py --summary-only
```

Select only trusted files. They execute with your permissions and are not sandboxed. Use a source install if your controller needs extra libraries. See the [plugin API](line_sim/README.md#controller-api).

To export a random Studio layout, run `python -m line_sim.course_check --competition --seed 7 --save-course course.json`. For a fixed layout, use `--fixed competition-ring` or `--fixed competition-broken` instead. Add `--drive ideal --controller-file your_controller.py` to require a drive to finish before saving.

## Development

From the repository root, run `python -m unittest discover -s tests` after installing. GUI tests need a graphical desktop and skip if Tk cannot open a window.

Use `python -m line_sim.replay_regressions NEW_OUTPUT SAVED_COHORT [SAVED_COHORT ...]` to replay saved `trial-*/case.json` and `result.json` pairs. A lost finish fails the command even if more courses finish overall. Add `--require-all` to require a finish on every course, including previously failing courses.

See [release notes](CHANGELOG.md) for known issues and [release instructions](RELEASE.md) to build and verify the packages. To [report a problem](https://github.com/kermitsgonnakermicide/rcj-line-sim/issues), include the app version, course or seed, controller, drive model, lighting and noise settings, and steps to reproduce it.

## License and optional integrations

Original code is MIT licensed. The optional Luca engine is not redistributed here. Third-party libraries retain their own licenses.

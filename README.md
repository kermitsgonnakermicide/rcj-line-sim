# RCJ Line Studio

Test a Python line follower on a simulated RoboCupJunior Rescue Line course. Rust runs the drive physics, camera projection and route tracking. Step through the camera feed to see why a turn failed.

![Studio showing the camera overlay, course map and playback controls](docs/images/studio-demo.png)

## Run Studio

From a checkout with Python 3.12+, Tk and [stable Rust](https://rustup.rs/):

```sh
python -m pip install .
python -m line_sim.studio
```

On Windows, you can also check [Releases](https://github.com/kermitsgonnakermicide/rcj-line-sim/releases) for a portable ZIP. Extract it and run `RCJLineStudio.exe`.

Try `slalom` first. Then run `green-skips` to see the [example controller](line_sim/controller.py) ignore two markers beyond crossings and turn right at the third.

## Random courses

Choose **Random competition course** and click **Shuffle** to preview a new layout, or enter a seed below. The [tile catalog](line_sim/TILES.md#competition-courses) lists the German Open print sheets used for these layouts.

| Seed 7 | Seed 23 | Seed 42 |
| :---: | :---: | :---: |
| ![Course 7](docs/images/course-7.png) | ![Course 23](docs/images/course-23.png) | ![Course 42](docs/images/course-42.png) |

The example follows tape and reads green markers. To tackle gaps and stop at the red goal, [write your own controller](line_sim/README.md#controller-api). Only load Python files you trust.

[CLI guide](line_sim/README.md) · [Tile format](line_sim/TILES.md) · [Benchmarks](BENCHMARKS.md) · [Contributing](CONTRIBUTING.md) · [MIT license](LICENSE)

Independent project. The [flat-floor simulation](SIMULATION_ASSUMPTIONS.md) does not implement official scoring.

# Progress

- Checkpointed the existing simulator and controller at `line-sim-baseline-v1` on local branch `sim/platform`. No deployment or physical trial.
- Audited the two desktop simulation paths, robot configuration, 2026 line rules and RCJA/Rosslight tile references. See [assumptions](SIMULATION_ASSUMPTIONS.md).
- Implemented the [tile format](line_sim/TILES.md), renderer and separate ordered judge. The frame-only controller keeps the legacy navigation logic. Added parallel benchmark manifests and failure traces, plus an opt-in four-contact planar plant. These are local desktop tools.
- Tested a stronger smooth-arc alternative. It recovered both long courses and 14/15 stress cases while retaining the clean generated passes. Pac-Man 12 still fails, so the default stays unchanged.
- Added a scripted silver benchmark that uses the bundled NCNN detector with no oracle box. It confirmed 5/10 positive synthetic trials. See [BENCHMARKS.md](BENCHMARKS.md) and [FAILURES.md](FAILURES.md).
- Added `corner-arms`, which checks for separate tape evidence on both sides of a fitted vertex before overriding steering history. It resolves the clean Pac-Man 12 failure and finishes 32/32 clean and 23/32 exploratory held-out courses with no lost baseline passes.
- Tested yaw feedback and a visual guard on the fallback turn. `corner-gyro-edge` finished 15/16 exploratory development cases and two of the three four-contact turn fixtures that `corner-arms` missed. It regresses on clean `circle-6`, so it remains opt-in. The baseline stays the default.
- Applied the arc veto to the initial fit in `corner-gyro-arc`. It passed 16/16 clean and 16/16 exploratory development cases, all 15 clean stress cases, and 32/32 clean and 30/32 exploratory held-out cases. Four-contact Pac-Man 12 still leaves the course at 74.9% with default contact parameters.
- Shortened the clipped-tape fallback to 95° in `corner-gyro-arc-95`. It completes both Pac-Man fixtures on the default four-contact model with ideal gyro samples. Simulated gyro bias and noise bring back the Pac-Man 12 failure.
- Added a reproducible gyro sensor model and optional stationary zeroing. Two seconds of samples recovered all three runs lost to constant ±3°/s bias and 2°/s noise in the paired four-contact test.

## Next action

Test bias that changes after startup and check whether visual confirmation can end a clipped-tape pivot without selecting the wrong branch. Use development and stress courses, not validation seeds, to change the controller.

```sh
python -m line_sim.benchmark --split validation --profile exploratory --controller corner-gyro-arc --out runs/gyro-arc-validation-random
python -m line_sim --skid --course pacman-12 --controller corner-gyro-arc --trace --out runs/gyro-arc-skid-replay
python -m line_sim.silver_benchmark
python -m unittest tests.test_line_gyro tests.test_line_corner_arc tests.test_line_silver tests.test_line_tiles tests.test_line_skid tests.test_line_endurance
```

Remaining: episode-based or GUI runner, timed camera and persistent disturbances, closed-loop silver and real recordings, physical terrain and obstacles, hardware fits, and official score events. Acceptance targets are not met.

# Rescue Line simulation platform

Build a desktop-only test platform for repeatable failure diagnosis and hardware calibration. A simulated pass is not evidence of competition reliability. Do not deploy or command the robot as part of this project.

## Architecture and audit

| Layer | Existing code | Next boundary |
| --- | --- | --- |
| Competition robot | `line_vision` and `robot/run.py` use camera frames, encoder/gyro maneuvers, ToF and board commands. `tests/sim.py` exercises parts of this stack with an estimated camera and idealized drive. | Add an offline adapter around the production perception and decision API; keep board and camera access outside it. |
| Redesign baseline | `line_sim` uses `ContourFollower`, a corner mask bank, open-loop pivots, a synthetic overhead floor and Luca's drive. Mirage is a separate experiment. | Freeze `line-sim-baseline-v1`; extract a frame-to-command interface without changing decisions. |
| Arena | Current hand-built maps combine tape, visual defects and ordered scoring routes. | Tile documents keep paint, track geometry and traversal order distinct. Only sensors feed the controller. |
| Dynamics and optics | Ideal yaw, flat pinhole, 30 Hz, independent exposure/noise, synthetic silver with an oracle box. | Qualify a planar four-contact plant first, then terrain and calibrated camera timing. Discover silver from pixels. |
| Verification | Legacy endurance/stress runs and two long courses; seed-dependent failures already exist. | Version manifests, freeze validation before tuning, save failed configs and replay only selected failures. |

## Backlog in dependency order

1. **Baseline and course format.** Checkpoint the old simulator. Validate rotated/mirrored tile ports and ordered traversals, render a custom JSON course, then run seeded courses against the baseline. Freeze initial seeds before changing controller behavior.
2. **Benchmark harness.** Verify route ordering, correct branch execution and goal hold. Add signed sensor/plant traces, transition and adversarial cases, failure replay selection, independent seeds for geometry and each disturbance, and distributions by condition. Report approximations separately from RCJ referee scores.
3. **Four-wheel drive and terrain.** Qualify contact forces with straight, stall, pivot and arc fixtures. Fit to measured data when available. Compare turn strategies, then implement slopes, ramps, bumps, collisions and the seesaw. Verify reacquisition using simulated sensors rather than route geometry.
4. **Image model and silver.** Separate mount calibration from environment settings. Add persistent texture/defects, lighting and shadow, lens pose and timing, realistic camera presets, reflective distractors and pixel-only silver proposals. Compare synthetic and real recordings before changing thresholds. Sweep mounts against several tasks, then report the non-dominated mounts and their tradeoffs.
5. **Controller.** Use development courses to fix adaptive segmentation and lookahead, turn feasibility, gaps, intersections and reacquisition. Compare the production and redesign controllers on identical conditions. Keep changes only when focused regressions and independent randomized comparisons support them.
6. **Editor and viewer.** Use the same validated JSON format; build tile drag/drop and transforms, then controls for stepping and scrubbing, raw/processed feeds, overhead trajectory and separate telemetry. Export the same configs and traces the CLI consumes. Keep camera overlays text-free.
7. **Release evidence.** Build element and transition matrices, then thousands of deterministic runs. Require 100% clean, 99.5% realistic and 95% difficult completion, plus separate marker, route, timing and physical feasibility gates. Evaluate fresh unseen seeds after optimization. Validate real operation separately with approved bench recordings.

Read [PROGRESS.md](PROGRESS.md) for the next command, [BENCHMARKS.md](BENCHMARKS.md) for the test split, and [FAILURES.md](FAILURES.md) for open reproductions.

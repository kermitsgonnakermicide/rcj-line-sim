# Redesign line simulator

Platform development: [master plan](../MASTER_PLAN.md), [progress](../PROGRESS.md), [benchmarks](../BENCHMARKS.md) and [tile format](TILES.md).

For a standalone run from the repository root with Python 3.12 or later:

```sh
python -m pip install .
python -m line_sim --ideal --controller lighting-skid-gyro --course competition-ring
```

The older experiments below use the optional Luca engine unless they specify `--ideal` or `--skid`. Install the engine separately to reproduce those runs:

```sh
git clone https://github.com/lucaSartore/Robocup-Rescue-Line-simulation runs/luca-engine
git -C runs/luca-engine checkout b0f336560b0893e80d841d55bc2efc80647af76e
python -m pip install numpy opencv-python pillow
python -m line_sim
```

Use `python -m line_sim --ideal --course slalom --view` to watch one run. The standard line courses use OpenCV without a model download.

Each course writes its map and an animated replay (camera inset, blue axle trace) to `runs/line-sim/<course>/`. `results.json` records finish or failure, simulated seconds, maximum axle distance from the expected route, decisions and desktop control time. A failure returns a nonzero exit code. The judge checks ordered progress, fails over 4 cm off route, and leaves 10 cm of tape beyond the finish so the camera can still see ahead. The controller does not get the reference route.

Luca's drive runs at 60 Hz. The camera renders a 160 × 120 floor projection at 30 Hz. The simulated 15 × 15 cm chassis has a central axle and a hole 2 cm behind the front edge. The lens is 3 cm above the deck, the deck is 1 cm above the floor, and the optical axis passes through the hole. The trial uses 15° forward tilt from vertical (`--tilt`) and the Pi Camera v2's nominal 62.2° horizontal field of view (`--hfov`). Hole clipping and slip are not modeled. Full wheel speed is 40 cm/s. Compute times are desktop wall time, separate from driving time.

The [BioBrause poster](https://robocup-junior.github.io/rcj-rescue-docs-site/2026/line/biobrause/) describes black-contour geometry, green masks, and a steering reference point. This trial adapts those ideas: pick the incoming contour, target a point farther along it using pure pursuit, and use green patches relative to the incoming stem to choose a branch. It does not reproduce their entire line-state machine or use their 200° lens.

## Endurance course

`python -m line_sim --course endurance --speed .8 --view` runs a roughly 10 m route on a 3.6 × 3.6 m map. It combines an offset start, S-bends, 5–20 cm gaps, repeated gaps before a bend, an unmarked crossing, green left and right at T and four-way intersections, a far-side marker to ignore, a double-green U-turn that retraces tape, a tight quarter turn, a hairpin, seams, speckle and a five-second red-goal stop. The two `square-*` maps isolate unmarked 90° corners. To assert the endurance route and turn sequence, run `python -m unittest tests.test_line_endurance`.

This is a flat line-following test. It does not score ramps, speed bumps, seesaws, physical obstacle detours or the evacuation zone.

## Turn stress maps

For the current fixed layouts, use `python -m line_sim --ideal --controller lighting-skid-gyro --competition`. To replay the original layouts described below, pass `--course legacy-competition-ring legacy-competition-broken` instead. `--noise 0` is clean, `1` adds simulated exposure and color changes, sensor noise and light blur, and `2` increases each effect. `--seed` repeats the same sequence for a given level. `camera.png` shows a junction decision when available.

Both 3.9 × 4.8 m courses use the [RCJA complete and broken roundabout](https://rcja.app/rcj_cms/line/tiles/) topology and the [Rosslight three-quarter roundabout](https://www.robotics-rosslight.de/shop/rescue-arena-tiles-corners-29/rcj-arena-resc-tile-3-4-roundabout-1-0-tile-three-quarter-roundabout-assembly-1375) for Pac-Man: a 270° ring closed through its center with two radial spurs. These are original layouts on a 30 cm reference grid, not printable replicas or sanctioned match courses. The older `pacman-*` and `circle-*` remain synthetic stress fixtures, not reference tile designs.

Run `python -m line_sim --stress --speed .8 --out runs/turn-stress-fast` to test all 15 maps and save a replay of each. The stress suite returns nonzero if any map fails. To watch one, run `python -m line_sim --course pacman-10 --view`.

At 15° tilt and 62.2° horizontal FOV, all 15 maps pass at `.6` and `.8`. They include left and right 120° and 150° heading changes, 90° and 120° zigzags, 270° arcs with radii of 6–20 cm, four Pac-Man layouts, and two far-side greens followed by a valid right turn. The 120° zigzag spaces its corners apart so later tape does not create an unmarked intersection at an earlier vertex.

The corner fitter compares the camera mask to projected tape shapes. When two arms fit better than a smooth arc, the follower aims for their vertex before pivoting. In a tight bend with the tape clipped by the camera edge, it uses recent steering direction and the last visible part of the tape. The clipped-tape maneuver re-enables corner detection early enough to catch the second corner of a Pac-Man mouth. Neither method sees the reference route.

## Camera mount trial

`--hole-back`, `--hole-side` and `--lens-height` set the mount dimensions in cm. Positive `--hole-side` moves the hole to the robot's right. `--tilt` is measured forward from vertical. The camera projection changes with the mount, but controller gains and turn timing stay fixed. Aperture clipping is not modeled.

```sh
python -m line_sim --course legacy-competition-ring legacy-competition-broken --tilt 5 --noise 2 --seed 7 --summary-only --out runs/redesign-camera/tilt5
```

One dimension changed at a time. Both courses ran at speed `.6` with the ideal drive. Cells are peak axle error in cm for finishes, or the failure and percent of route reached. All finishes held the red goal for five seconds.

| Mount | Seed 7: ring / broken | Seed 13: ring / broken |
| --- | --- | --- |
| Baseline, 15° | 2.17 / 2.11 | 2.14 / off route at 44% |
| 5° tilt | 1.43 / 1.46 | premature red stop at 62% / 1.45 |
| 25° tilt | 2.24 / 2.21 | Not run |
| Hole 4 cm behind front edge | 1.22 / 1.36 | 1.22 / 1.36 |
| Lens 4 cm above deck | 2.12 / 1.91 | Not run |
| Hole 1 cm to the right | off route at 35% / off route at 31% | Not run |

The 4 cm setback tracked best across both seeds, but missed the synthetic silver strip. Keep the baseline as a reference and test the setback on an adjustable, centered mount before drilling.

## Synthetic silver entrance

```sh
python -m line_sim --course synthetic-silver --noise 1 --seed 7 --out runs/redesign-silver/normal-7
```

This fixture projects view-angle-dependent LED glints onto a 30 × 2.5 cm strip. The light-off frame retains ambient reflection. The optional `SilverWatch` integration checks that separate saturated spots disappear when the LEDs are blanked. The fixture supplies the strip box from the rendered geometry, so this does not measure object detection performance or validate hardware timing. The course stops on confirmation and does not enter an evacuation zone.

The baseline confirmed clean and both noise-1 seeds. At noise 2, seed 13 confirmed and seed 7 missed. Confirmed runs stopped with the axle 6.9 cm before the strip center. At noise 1, seed 7, 5° also confirmed; 25° and the 4 cm setback missed. These are outcomes for the chosen glint and exposure model, not measurements of foil on the robot. For real validation, get stationary LED-on/off pairs and an approach recording on the intended tile. Keep `run/version` or the log's `code <sha>` with them.

## Four-wheel turning sensitivity

```sh
python -m line_sim --course square-right sharp-right-120 reflex-right-150 pacman-10 --noise 2 --seed 7 --yaw-gain .8 --out runs/redesign-drive/gain080
```

`--yaw-gain` scales the difference between the two wheel commands in the plant, leaving their mean unchanged. `--no-reverse` clamps negative requests to zero before that scaling. The controller still uses its original 15 cm track width and times its turns for ideal yaw. No gains, turn times or scoring rules changed.

| Drive response | 90° | 120° | 150° | Pac-Man 10 cm |
| --- | --- | --- | --- | --- |
| Ideal | Pass | Pass | Pass | Pass |
| 90% yaw | Pass | Pass | Pass | Pass |
| 80% yaw | Pass | Pass | Pass | Off route |
| 65% yaw | Pass | Off route | Off route | Off route |
| Forward only, ideal yaw gain | Off route | Off route | Off route | Off route |

An isolated sequence of 90°, 120°, 150° and 180° pivot commands in the same simulator produced 83.8°, 115.5°, 146.8° and 177.8° at ideal gain. At 80% gain, the same commands produced 66.8°, 92.0°, 117.0° and 141.7°. Both cases still pivoted with zero center drift by construction. With reverse clamped, the nominal 90° command gave 41.9° with 5.4 cm of drift. Slowing the simulated yaw does not model tire scrub, and clamping reverse is not a test of a controller designed to turn in arcs.

Four fixed longitudinal wheels must slide sideways to pivot. Grip, front-to-rear wheel spacing, track width, weight distribution, motor torque and tile surface determine whether they can do so without stalling or drifting. See the [skid-steer kinematics measurements](https://pmc.ncbi.nlm.nih.gov/articles/PMC4481911/) and [hard-floor turning losses](https://doi.org/10.1109/IROS.2010.5649292). Test the assembled chassis on the intended tile at match weight: start with short, low-speed counter-rotation pulses in both directions, then try 90°, 120°, 150° and 180° if it moves cleanly. Record wheel commands, gyro yaw, center drift from overhead video, and current if available. Gyro feedback can correct a repeatable yaw shortfall, but cannot fix a stalled or drifting pivot. If the chassis needs a rolling or multi-point turn, test a controller that plans that motion and check whether it fits the Pac-Man mouth.

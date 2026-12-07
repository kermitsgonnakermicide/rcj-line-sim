# Controller benchmarks

Use a controller that handles gaps, junctions, and red-goal stops for the generated tile benchmarks. The bundled `contour-p` example is meant for the two simple demo courses. Results from earlier bundled controllers do not apply to it.

```sh
python -m line_sim.benchmark --controller-file your_controller.py --split development --profile clean
python -m line_sim.benchmark --controller-file your_controller.py --split validation --profile exploratory
python -m line_sim.benchmark --controller-file your_controller.py --case runs/tile-benchmark/clean-2/case.json --out runs/replay
```

The development and validation splits use disjoint seeds. Use development runs to tune and validation runs to assess the result. The exploratory profile varies starting pose, camera tilt, image noise, and ideal-drive yaw response. It is not calibrated on hardware.

Each run records its course, seed, settings, and controller label. Supply the trusted controller file explicitly when replaying a saved plugin case. A manifest never selects Python code to execute. The tool exits nonzero if any course fails.

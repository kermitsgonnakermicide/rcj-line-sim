# Controller benchmarks

Run `python -m scripts.bench_ticks` from a source checkout after installing the package. It measures the median of seven batches of five 150-tick slalom runs, including camera projection, OpenCV sampling, Python controller updates and motor integration. It excludes course construction, route judging, disk and UI work. The rate measures throughput, not course completion.

For completion benchmarks, use a controller that handles gaps, junctions and red-goal stops. New benchmark cases use the same competition layouts as Studio. Saved cases use their embedded course documents.

```sh
python -m line_sim.benchmark --controller-file your_controller.py --split development --profile clean
python -m line_sim.benchmark --controller-file your_controller.py --split validation --profile exploratory
python -m line_sim.benchmark --controller-file your_controller.py --case runs/tile-benchmark/clean-2/case.json --out runs/replay
```

The development and validation splits use disjoint seeds. Use development runs to tune and validation runs to assess the result. The exploratory profile varies starting pose, camera tilt, image noise, and ideal-drive yaw response. It is not calibrated on hardware.

Each run records its course, seed, settings, and controller label. Supply the trusted controller file explicitly when replaying a saved plugin case. A manifest never selects Python code to execute. The tool exits nonzero if any course fails.

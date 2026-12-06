# Failure ledger

| Reproduction at `line-sim-baseline-v1` | Observation | Open question |
| --- | --- | --- |
| `python -m line_sim --course legacy-competition-broken --noise 2 --seed 13 --summary-only` | Off route at 44% with default mount. | Find first perception or turn divergence. |
| `python -m line_sim --course legacy-competition-ring --tilt 5 --noise 2 --seed 13` | Premature red latch at 62%. | Inspect raw pre-latch frames; test temporal qualification against real goal stops. |
| `python -m line_sim --course pacman-10 --yaw-gain .8 --noise 2 --seed 7` | Off route at the mouth. | Measure pivot drift, then compare heading feedback and bounded arcs. |
| `python -m line_sim --course synthetic-silver --noise 2 --seed 7` | Misses even with geometric box. | Separate failure to propose from failure to confirm; capture real footage. |
| Windows `python -m unittest discover -s tests` | Existing UTF-8, directory fsync and exit/zone failures; `scripts/test.py` expects `fork`. | Run canonical checks on supported Linux; keep simulator checks portable. |

| Platform reproduction | Observation | Next test |
| --- | --- | --- |
| `python -m line_sim.benchmark --course-seed 2 --out runs/zigzag-baseline` | Clean baseline leaves at 8.4%. At tick 41, a -95° fold fits the image with the steering prior relaxed. | Compare fit residuals for a straight-to-straight vertex and a tight arc across frames. |
| `python -m line_sim --course circle-6 --speed .8 --controller corner-reversal --out runs/arc-regression` | The experimental retry falsely pivots during the tight arc. | Add this negative case to the zigzag regression before trying another classifier. |
| `python -m line_sim --skid --course square-right --out runs/skid-square` | Baseline leaves the track; the estimated chassis turns too slowly for the open-loop timing. | Separate approach distance from turn angle; compare sensed heading and drift at a fixed corner. |
| `python -m line_sim --course pacman-12 --speed .8 --controller corner-arc --trace --out runs/arc-mouth` | The new smooth bank still accepts a 155° override near the arc-to-spur transition, and the robot leaves at 67%. A tangent exit bank did not change the verdict. | Inspect support for both fitted arms near the alleged vertex. |
| `python -m line_sim.benchmark --course-seed 2 --profile exploratory --controller corner-arms --out runs/arms-exploratory-2` | Leaves the route at 58.9%. Yaw feedback alone does not help. The edge guard vetoes a false 105° turn and the course finishes. | Keep as a development regression. |
| `python -m line_sim.benchmark --course-seed 9 --profile exploratory --controller corner-gyro-edge --out runs/gyro-edge-seed-9` | Reaches 74.1%, versus 28.0% with `corner-arms`. `corner-gyro-arc` rejects the false 135° fold and finishes. | Keep as a development regression. |
| `python -m line_sim --course circle-6 --speed .8 --controller corner-gyro-edge --trace --out runs/gyro-edge-circle-replay` | Leaves the route at 81.1% after a false fold on the arc. `corner-gyro-arc` finishes without a fold. | Check higher-noise runs separately. |
| `python -m line_sim --skid --course pacman-12 --controller corner-gyro-arc --trace --out runs/gyro-arc-skid-replay` | Leaves at 74.9% even after rejecting the false 135° fold that stopped `corner-gyro-edge` earlier. | Identify whether approach offset or turn selection causes the later exit failure. |
| `python -m line_sim.silver_benchmark` | Four silver misses have no box above threshold, one fails the lit-highlight gate. | Add verified robot frames before changing either threshold. |

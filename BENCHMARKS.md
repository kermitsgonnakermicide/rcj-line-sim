# Benchmarks

These are historical development runs, not acceptance results for the current Studio release. References to `runs/` point to local outputs that are not distributed with the source.

- Legacy baseline: `python -m unittest tests.test_line_endurance` at `line-sim-baseline-v1` with Luca checkout `b0f336560b0893e80d841d55bc2efc80647af76e`. This covers the old endurance route, 15 stress maps, two seed-7 noisy flat courses and the oracle silver fixture.
- Freeze initial tile-generator seed splits before controller tuning: development `0–15`, validation `1000–1031`. Do not use validation failures to pick controller parameter values. The visible validation manifest is a repeatable holdout, not blind final evaluation; allocate fresh seeds for that later.
- Compare clean and randomized trials separately, always with the same explicit manifest, simulator revision and controller revision across candidates. Tick-level scores must be deterministic; wall-clock processing times are not.
- Initial tile suite scope: flat synthetic course diagnostic. No extrapolation to realistic or difficult acceptance rates without calibrated parameters, larger samples and more legal elements.

## First comparison

| Suite | Baseline | Corner-reversal trial |
| --- | ---: | ---: |
| Generated clean development | 5/16 | 16/16 |
| Generated exploratory development | 2/16 | 10/16 |
| Generated clean validation | 8/32 | 32/32 |
| Legacy clean turn stress | 15/15 | 11/15 |
| Legacy long courses, noise 2 and seed 7 | 2/2 | 0/2 |

The `corner-reversal` variant retries a visually supported corner without the recent steering direction as a prior. It fixes quick zigzag reversals but misclassifies tight arcs. It remains a named experimental variant, not a default change. The exploratory profile perturbs tilt, offset, starting pose, camera noise and ideal-model yaw response; it is not hardware-calibrated.

The follow-up `corner-persistence` trial required two consecutive agreeing fits before overriding the steering prior. It kept all 16 generated clean development passes and recovered one of the two legacy long courses. It still misclassified `circle-6`, `circle-10` and the broken roundabout. It is retained only for reproduction; it did not qualify for held-out evaluation or promotion.

`corner-arc` compares a steering override against smooth arcs and tangent straight-to-arc shapes. It finished 16/16 clean and 10/16 exploratory development courses, 14/15 legacy stress courses and both legacy noisy long courses. It recovered `circle-6`, `circle-10` and `pacman-10` from the first trial, but `pacman-12` still failed at 67% progress. `circle-6` also finished with three corner calls on the arc. The baseline remains the default; the candidate was not run on the held-out split. Desktop timings from concurrent tests are not hardware latency measurements.

`corner-arms` requires separate tape pixels for both fitted arms before it overrides steering history. It finished all 15 clean stress courses, both noisy long courses at seed 7, 16/16 clean development runs, and 10/16 exploratory development runs. Pac-Man 12 reached the finish with 0.71 cm maximum axle error and no fold calls. The six exploratory failures remain unchanged.

| Held-out profile | Baseline | `corner-arms` | New passes | Lost passes |
| --- | ---: | ---: | ---: | ---: |
| [Clean](runs/arms-validation/results.json) | 8/32 | 32/32 | 24 | 0 |
| [Exploratory](runs/arms-validation-random/results.json) | 6/32 | 23/32 | 17 | 0 |

The manifest hashes matched within each pair. Exploratory progress improved on 19 seeds and stayed unchanged on 13. In the nine cases that still failed, seeds 1016 and 1017 gained 39.4 and 50.0 percentage points respectively; the other seven stopped at the same progress. No controller parameters were chosen using these failures.

In the [development ablation](runs/arms-ablation/results.json), restoring only ideal yaw made seeds 2, 9, and 11 finish. Removing camera noise alone or restoring the nominal mount alone left them at 58.9%, 28.0%, and 92.7%. This changes the entire steering response, including line following, not just the scripted pivots.

```sh
python -m line_sim --course pacman-12 --speed .8 --controller corner-arms --trace --out runs/arms-mouth
python -m line_sim --stress --speed .8 --controller corner-arms --trace --summary-only --out runs/arms-stress
python -m line_sim.benchmark --split validation --controller corner-arms --out runs/arms-validation
```

## Silver from camera pixels

Run `python -m line_sim.silver_benchmark` with the desktop NCNN dependencies. It drives the checked-in model and `SilverWatch` with synthetic video from a scripted straight approach. It pauses the approach during the light check. Detection receives only pixels, and the scene label is used for scoring. The older `synthetic-silver` course remains an oracle-box confirmation fixture.

The model confirmed 5/10 silver approaches and 0/15 distractor approaches. Four misses never had a box above the default 0.5 threshold. One had a box but failed the lit-highlight gate. No moving distractor produced a box at that threshold.

Separate stationary checks render directly at 640 × 480 and simulate one stale lit frame after the blank command. They confirmed flat foil, ignored plain floor, and rejected persistent glare after the real model proposed the same box as for foil. The negative shares the foil's lit image but retains a glint when the robot LEDs go off. These synthetic checks do not establish field precision, recall, or evacuation behavior.

```sh
python -m line_sim.benchmark --split development --profile clean --out runs/tile-dev-clean
python -m line_sim.benchmark --split development --profile clean --controller corner-reversal --out runs/tile-dev-reversal
python -m line_sim.benchmark --split validation --profile clean --out runs/tile-val-clean
python -m line_sim.benchmark --case runs/tile-dev-clean/clean-2/case.json --out runs/tile-diagnostic-baseline
```

The manifest hash covers course documents and disturbances, independent of controller variant. Failed runs retain per-tick pose, ordered progress, error and wheel requests. `--case` replays a single recorded case and writes a map, GIF and trace. Keep benchmark reports under separate output directories.

## Planar drive comparison

`python -m line_sim --skid --course offset-straight square-right sharp-right-120 pacman-10 --summary-only --out runs/platform-skid` finished the straight and failed the three turns using default uncalibrated contact parameters. `python -m line_sim.turn_probe` compares fixed pulses: for the nominal ideal 90° pulse at full command differential, all three primitives turned about 28° after braking. The center moved 0 cm for the symmetric pivot, 5.93 cm for the reverse-assisted turn, and 11.87 cm for the forward arc. These are equal-command, equal-time pulses, not equivalent 90° trajectories. Neither a multi-point turn nor a sensed-angle controller was tested.

## Simulated gyro pivots

`corner-gyro` replaces fixed-duration pivots with integrated yaw rate and stops on a missing sample or a four-second pivot timeout. The runner supplies ideal gyro samples at 30 Hz. The controller still estimates the turn and approach from the camera, with no route or pose input. `corner-gyro-edge` also requires the visible stem to bend in the proposed direction before making the fallback 105° turn. On exploratory seed 2, the old fallback turned right even though the stem was nearly straight and the course continued along the incoming heading.

| Suite | `corner-arms` | `corner-gyro` | `corner-gyro-edge` |
| --- | ---: | ---: | ---: |
| Generated clean development | 16/16 | Not run | 16/16 |
| Generated exploratory development | 10/16 | 10/16 | 15/16 |
| Legacy clean stress | 15/15 | 14/15 | 14/15 |
| Legacy long courses, noise 2 and seed 7 | 2/2 | 2/2 | 2/2 |
| Four-contact straight, square, 120° turn and Pac-Man 12 | 1/4 | 3/4 | 3/4 |

The [exploratory runs](runs/gyro-edge-dev-random/results.json) used the same manifest. The edge guard recovered seeds 0, 2, 6, 8 and 11 without losing a pass, and seed 9 improved from 28.0% to 74.1%. Both gyro variants still fail clean `circle-6` at 81.1%. Neither was tuned or evaluated on held-out seeds.

The edge guard with timed pivots (`corner-arms-edge`) kept [15/15 clean stress passes](runs/arms-edge-stress/results.json) and raised [exploratory development](runs/arms-edge-dev-random/results.json) to 14/16. Seed 8 was only recovered when both the edge guard and gyro were active.

The [four-contact runs](runs/gyro-edge-skid/results.json) recovered the square and the 120° turn. On the square, the opposed-wheel command reached 88.5° in 2.4 s with feedback versus 27.1° in 0.6 s without it. In a command replay starting from the same moving approach, the axle stopped 2.28 cm past the vertex. Braking for ten ticks at the pivot entry still ended 2.29 cm past; starting the brake three ticks earlier reduced the offset to 0.28 cm. Pac-Man 12 still fails at 48.2%, and the pivots drift 1.85–2.36 cm. The plant is uncalibrated and the gyro has no noise or bias; these runs do not establish physical feasibility.

`corner-gyro-arc` also applies the existing tight-arc veto to the initial corner fit. The previous variant applied it only when relaxing a strong steering prior. The initial fit accepted false folds in the recorded `circle-6`, seed 9, and four-contact Pac-Man 12 frames. The veto rejected all three and retained the real 120° zigzag frame. The [focused reruns](runs/gyro-arc-focused/results.json) finished `circle-6` with no fold calls and preserved the zigzag and ideal-drive Pac-Man 12 passes. The full run passed [16/16 clean](runs/gyro-arc-dev-clean/results.json), [16/16 exploratory](runs/gyro-arc-dev-random/results.json), and [15/15 stress](runs/gyro-arc-stress/results.json). [Four-contact Pac-Man 12](runs/gyro-arc-skid/results.json) improved to 74.9% but still failed.

Held-out completion was [32/32 clean](runs/gyro-arc-validation-clean/results.json) and [30/32 exploratory](runs/gyro-arc-validation-random/results.json). Both manifests matched the corresponding `corner-arms` reports. On exploratory courses, seven failures became passes, no pass was lost, seed 1026 improved from 71.0% to 90.8%, and seed 1024 regressed from 93.6% to 18.8%. The candidate also passed [both noisy long courses at seed 7](runs/gyro-arc-competition/results.json) and [all three noisy arc fixtures at seed 13](runs/gyro-arc-perturbed/results.json).

On the four-contact plant, `corner-gyro-arc` passed the straight, square and 120° turn at the default grip. Changing only the lateral friction coefficient to .30 let Pac-Man 12 finish with 2.95 cm peak error. At .55 and .70 it failed at 74.9% and 75.7%. This is simulation sensitivity, not a measured friction range.

Changing the follower speed from .6 to .4, .5, .7 or .8 did not recover Pac-Man 12 at default grip. Requiring 15–30 supported image rows before attempting the clipped-tape turn also did not recover it. Shortening that fallback alone from 105° to 95° did: `corner-gyro-arc-95` passed [all five focused four-contact courses](runs/gyro-arc-95-skid/results.json). The two Pac-Man courses also passed at lateral friction coefficients .30 and .70. They took about 23 seconds at default grip. Smaller angles did not reliably recover both courses. The 95° variant kept [16/16 exploratory development](runs/gyro-arc-95-dev/results.json) and [15/15 clean stress](runs/gyro-arc-95-stress/results.json) passes. These are synthetic results with ideal gyro samples.

In a separate [gyro sensitivity probe](runs/gyro-arc-95-sensor-diagnostic/results.json), a constant bias of −3 or +3°/s and 2°/s standard deviation of Gaussian sample noise were added during pivots. Both biases preserved the square and 120° turn passes, but Pac-Man 12 left at 73.5% and 72.8%. In the follow-up, noise alone passed, −1 and +1°/s bias alone passed, and −3 and +3°/s bias alone reproduced the failure at 73.5% and 72.6%. These disturbances are illustrative, not measured gyro error.

The 95° variant kept the same [30/32 exploratory held-out passes](runs/gyro-arc-95-validation-random/results.json) on the matching manifest, and passed both noisy long courses at seed 7. In [paired four-contact trials](runs/gyro-arc-skid-paired/results.json) on Pac-Man 10 and 12, it passed 10/10 versus 1/10 for `corner-gyro-arc`. Those pairs varied speed, grip, camera tilt, and camera noise, but kept the gyro ideal.

### Stationary gyro zeroing

The simulator can now inject a constant bias and seeded sample noise at 30 Hz. `--gyro-zero-ticks 60` averages two seconds of simulated gyro readings with the plant commanded to stay still, then subtracts that estimate during the run. Calibration time is reported separately from course time. The controller receives only the corrected angular rate. The driving noise sequence is identical between paired runs.

| Injected bias | No zeroing | Two-second zeroing | Estimated bias |
| --- | ---: | ---: | ---: |
| −3°/s | [3/4](runs/gyro-zero-b-3-z0/results.json) | [4/4](runs/gyro-zero-b-3-z60/results.json) | −3.04°/s |
| +3°/s | [2/4](runs/gyro-zero-b3-z0/results.json) | [4/4](runs/gyro-zero-b3-z60/results.json) | +2.96°/s |

Both pairs used `corner-gyro-arc-95`, 2°/s sample noise, and the default four-contact parameters. Zeroing recovered all three lost runs. It also passed 12/12 four-contact Pac-Man trials across both bias signs and gyro seeds 7, 31, and 87 with camera noise enabled, and [15/15 ideal-drive stress courses](runs/gyro-zero-stress/results.json) with +3°/s bias and gyro seed 13. It assumes a stationary start and constant bias. These tests do not cover bias drift, vibration during startup, or real gyro samples.

```sh
python -m line_sim --skid --course square-right sharp-right-120 pacman-10 pacman-12 --controller corner-gyro-arc-95 --gyro-bias 3 --gyro-noise 2 --gyro-seed 13 --gyro-zero-ticks 60 --trace --summary-only --out runs/gyro-zero-b3-z60
```

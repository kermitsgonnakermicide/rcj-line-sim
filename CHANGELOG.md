# RCJ Line Studio 0.2.0

- Preview a seeded course before running it. Competition presets and benchmarks now use connected routes through German Open tile shapes. Previous seeds produce different layouts.
- Rust now runs both drive models, camera projection and route tracking. Source installs require Cargo. Controllers still run in Python.
- Download the portable Windows x64 ZIP and its SHA-256 checksum, or install the Python wheel. The source distribution is also attached.
- Extract the entire ZIP before starting `RCJLineStudio.exe`. The Windows preview is unsigned. Only load trusted Python controllers, which run with your permissions.
- Try `green-left`, `green-right` and `green-skips` with `contour-p`. It reads green junction markers, including double green for a U-turn. Full competition courses still need a custom controller.
- Step through Studio with the arrow keys and toggle playback with Space. Maps now load directly from memory.
- Export a course image with `python -m line_sim.course_check --competition --seed 7 --preview course.png`.
- The external `--engine` adapter has been removed. Use the built-in ideal or skid drive.

# RCJ Line Studio 0.1.0

First packaged preview for Windows x64, with a Python source install for development.

- Run fixed and seeded random Rescue Line courses with the ideal or four-contact skid model. Both fixed maps have 53 route tiles on the same 4.2 × 3.6 m floor as random courses. Both include gaps, sharp zigzags, marked junctions, and a red finish. The old fixed maps remain available as `legacy-competition-ring` and `legacy-competition-broken` in the CLI.
- Configure runs in the Settings sidebar without a separate dialog or Done button. The bottom control bar holds the run and playback controls, timeline, and playback speed menu.
- Inspect the raw camera, controller overlay, map and telemetry. The camera and map stack vertically in tall, narrow windows.
- Compare controller presets and lighting, or load a trusted local Python controller. Controller plugins execute with your permissions and are not sandboxed.
- Validate authored tile layouts and export CLI run traces.

## Known limits

This is an independent flat-floor simulator. It does not model evacuation, ramps, collisions, or official scoring. The skid model is not validated on hardware. The Windows bundle is unsigned.

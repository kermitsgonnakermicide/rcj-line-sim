# RCJ Line Studio 0.2.0

- Replace the bundled navigation presets with `contour-p`, a copyable OpenCV example for the new default demo courses. Use a local Python controller for competition layouts.
- Keep the arena, route judge, drive models, lighting presets, and Python controller interface.

# RCJ Line Studio 0.1.0

First packaged preview for Windows x64, with a Python source install for development.

- Run fixed and seeded random Rescue Line courses with the ideal or four-contact skid model. Both fixed maps have 53 route tiles on the same 4.2 × 3.6 m floor as random courses. Both include gaps, sharp zigzags, marked junctions, and a red finish. The old fixed maps remain available as `legacy-competition-ring` and `legacy-competition-broken` in the CLI.
- Configure runs in the Settings sidebar without a separate dialog or Done button. The bottom control bar holds the run and playback controls, timeline, and playback speed menu.
- Inspect the raw camera, controller overlay, map and telemetry. The camera and map stack vertically in tall, narrow windows.
- Compare controller presets and lighting, or load a trusted local Python controller. Controller plugins execute with your permissions and are not sandboxed.
- Validate authored tile layouts and export CLI run traces.

## Known limits

This is an independent flat-floor simulator. It does not model evacuation, ramps, collisions, or official scoring. The skid model is not validated on hardware. The Windows bundle is unsigned.

# RCJ Line Studio 0.1.0

First packaged preview for Windows x64, with a Python source install for development.

- Run fixed and seeded random Rescue Line courses with the ideal or four-contact skid model. Both fixed maps have 53 route tiles on the same 4.2 × 3.6 m floor as random courses. Both include gaps, sharp zigzags, marked junctions, and a red finish. The old fixed maps remain available as `legacy-competition-ring` and `legacy-competition-broken` in the CLI.
- Configure runs in the Settings sidebar without a separate dialog or Done button. The bottom control bar holds the run and playback controls, timeline, and playback speed menu.
- Inspect the raw camera, controller overlay, map and telemetry. The camera and map stack vertically in tall, narrow windows.
- Compare controller presets and lighting, or load a trusted local Python controller. Controller plugins execute with your permissions and are not sandboxed.
- Validate authored tile layouts and export CLI run traces.

## Known limits

This is an independent flat-floor simulator. It does not model evacuation, ramps, collisions or official scoring, and the reference controller and skid model are not validated on hardware. Generated courses are not guaranteed to be drivable by the reference controller. For example, seed 19 with `lighting-skid-gyro` and the nominal skid model can leave the route near the broken roundabout. The Windows bundle is unsigned.

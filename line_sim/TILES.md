# Flat tile course format, version 1

Use `python -m line_sim --tile-course path/to/course.json --controller-file your_controller.py` to drive a tile course. Use `python -m line_sim.course_check --seed 2 --save-course course.json` to generate and validate a standalone document without driving it.

```json
{
  "version": 1,
  "size": [1, 3],
  "tile_cm": [30, 30],
  "tape_cm": 1.8,
  "tiles": [
    {"cell": [0, 2], "tile": "start"},
    {"cell": [0, 1], "tile": "gap"},
    {"cell": [0, 0], "tile": "goal"}
  ],
  "route": [{"cell": [0, 2]}, {"cell": [0, 1]}, {"cell": [0, 0]}]
}
```

Cells are `[column, row]`, with the origin at top left. Arena dimensions count cells. Tile width and height in cm may differ. Use `turns: 0–3` for clockwise quarter turns and `mirror: true` to reflect left-to-right before rotating. Rotations transform normalized coordinates before scaling to the destination cell. Set `start_pose` to `[x_cm, y_cm, heading_deg]` to override the route-derived start. Heading is counterclockwise from north.

Custom tiles are in `custom_tiles`. Each defines `tracks`, a dictionary from a name to `{ "points": [[0.5, 1], [0.5, 0]], "gaps": [[0.33, 0.66]] }`. Gap coordinates are fractions of distance along the polyline. Gaps interrupt paint, not the path the judge expects. Edge endpoints must match across shared edges, including branches the route does not take. Endpoints inside a tile may join other segments, terminate or form a loop. `marks` is an optional list of `{ "at": [0.576, 0.576], "size_cm": [2.5, 2.5], "bgr": [32, 170, 32] }`. Mark centers transform with the tile; their dimensions stay in cm. Tile `classification` is descriptive, not a rule check.

Each route entry names a cell and optional `track` (`main` by default) and `reverse` (false by default). Route segments must connect in order and finish in a marked goal tile. The renderer draws all tracks regardless of the route. The controller receives camera frames and mount calibration; the runner alone owns the route and finish judge. The current judge measures ordered progress, a 4 cm corridor, and stationary goal hold. It does not award official points.

The library includes straights, square and rounded corners, S-curves, zigzags, gaps, junctions, green markers and three roundabout variants. `roundabout`, `broken-roundabout` and `pac-man` connect `south` and `east` via either `short` or `long`. The intended south-to-east route uses `short` on the complete roundabout and `long` on the other two. The broken variant interrupts the unused short arc; the Pac-Man replaces one quadrant with radii through the center. These are topology examples, not certified dimensions.

Legacy maps cover additional elements. Ramps, seesaws, obstacles and silver material are not currently part of the version-1 tile format.

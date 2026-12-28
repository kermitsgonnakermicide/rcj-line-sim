# Flat tile course format, version 1

Use `python -m line_sim --tile-course path/to/course.json --controller-file your_controller.py` to drive a tile course. Use `python -m line_sim.course_check --seed 2 --save-course course.json` to generate and validate a standalone document without driving it.

```json
{
  "version": 1,
  "size": [1, 3],
  "tile_cm": [30, 30],
  "tape_cm": 2,
  "tiles": [
    {"cell": [0, 2], "tile": "start"},
    {"cell": [0, 1], "tile": "print-gap"},
    {"cell": [0, 0], "tile": "goal"}
  ],
  "route": [{"cell": [0, 2]}, {"cell": [0, 1]}, {"cell": [0, 0]}]
}
```

Cells are `[column, row]`, with the origin at top left. Arena dimensions count cells. Tile width and height in cm may differ. Use `turns: 0–3` for clockwise quarter turns and `mirror: true` to reflect left-to-right before rotating. Rotations transform normalized coordinates before scaling to the destination cell. Set `start_pose` to `[x_cm, y_cm, heading_deg]` to override the route-derived start. Heading is counterclockwise from north.

Custom tiles are in `custom_tiles`. Each defines `tracks`, a dictionary from a name to `{ "points": [[0.5, 1], [0.5, 0]], "gaps": [[0.33, 0.66]] }`. Gap coordinates are fractions of distance along the polyline. Gaps interrupt paint, not the path the judge expects. Edge endpoints must match across shared edges, including branches the route does not take. Endpoints inside a tile may join other segments, terminate or form a loop. `marks` is an optional list of `{ "at": [0.576, 0.576], "size_cm": [2.5, 2.5], "bgr": [32, 170, 32] }`. Mark centers transform with the tile; their dimensions stay in cm. Tile `classification` is descriptive, not a rule check.

Each route entry names a cell and optional `track` (`main` by default) and `reverse` (false by default). Route segments must connect in order and finish in a marked goal tile. The renderer draws all tracks regardless of the route. The controller receives camera frames and mount calibration; the runner alone owns the route and finish judge. The current judge measures ordered progress, a 4 cm corridor, and stationary goal hold. It does not award official points.

## Competition courses

Fixed and generated competition courses use flat 30 cm square tiles and 2 cm tape, without evacuation. Each route visits every junction twice. The first pass uses two arms, and the return pass uses the remaining two. Follow unmarked crossings straight through. At a marked crossing, turn toward the green square on the approach side. The preset IDs `competition-ring` and `competition-broken` now load snapshots of seeds 7 and 23 respectively.

The source files below are in `Kacheln-Line-GermanOpen/` in the [German printable tile set](https://api.robocup.de/fileadmin/RoboCupGermany/Junior/Rescue/Line/KachelnLineundMaze20250120.zip). Only these lanes are used in competition.

| Tile | Source | Simulator geometry |
| --- | --- | --- |
| `start` | `2.pdf` | Straight clipped behind the spawn point, 24 cm from the top edge before rotation. |
| `straight` | `2.pdf` | Edge-to-edge straight. |
| `print-gap` | `3.pdf` | Straight with a centered 15 cm gap. |
| `corner` | `5.pdf` | Square 90° turn. |
| `tight-curve` | `9.pdf` | Quarter circle of radius 5 cm with a 10 cm tangent lead at each end. |
| `curve` | `10.pdf` | Quarter circle of radius 15 cm. |
| `print-zigzag` | `23.pdf` | West-to-east centerline with 20°, −40°, 20° segments, rounded to 0.1 mm. |
| `cross` | `25.pdf` | Four-way crossing. |
| `green-pair` | `25.pdf` | Combines two single-turn markings from the [2026 Rescue Line rules, section 3.6, pp. 15–16](https://junior.robocup.org/wp-content/uploads/2026/02/RCJRescueLine2026-final.pdf#page=15). Each 25 mm square touches both tape edges. Opposite quadrants give one near-side marker per visit. |
| `goal` | `GoalTile.pdf` | Straight ending at the red finish strip. |

Run these commands from the repository root to validate both presets and a generated course and save top-down PNG previews without driving:

```sh
python -m line_sim.course_check --fixed competition-ring --preview competition-ring.png
python -m line_sim.course_check --fixed competition-broken --preview competition-broken.png
python -m line_sim.course_check --competition --seed 7 --preview competition-7.png
```

## Other lanes

All other legacy lanes are excluded from competition. Custom courses can still use `gap`, `double-gap`, `zigzag`, `s-curve`, `green-left`, `green-right`, `t-junction` and `cap`.

Legacy maps cover additional elements. Ramps, seesaws, obstacles and silver material are not currently part of the version-1 tile format.

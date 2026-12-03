"""Compare open-loop turn primitives on the uncalibrated planar plant."""
import argparse
from dataclasses import asdict
import json
import math
from pathlib import Path

from .skid import SkidParams, SkidPlant


def probe(params, command, angle):
    # Equal wheel-command differential keeps the ideal yaw rates comparable.
    drives = {'pivot': (-command/2, command/2), 'arc': (0, command),
              'reverse-assisted': (-.75*command, .25*command)}
    ticks = round(angle * math.pi/180 * .15 / (.40 * command/255) * 30)
    results = []
    for name, wheels in drives.items():
        plant = SkidPlant(params=params)
        for _ in range(ticks):
            plant.step(*wheels)
        turned = -math.degrees(plant.pose()[2])
        for _ in range(30):
            plant.step(0, 0)
        x, y, heading = plant.pose()
        results.append({'primitive': name, 'target_deg': angle, 'pulse_s': ticks/30,
                        'yaw_at_release_deg': round(turned, 2), 'settled_yaw_deg': round(-math.degrees(heading), 2),
                        'displacement_cm': round(math.hypot(x, y), 2)})
    return results


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--config', type=Path, help='SI parameter overrides from a JSON object')
    parser.add_argument('--command', type=int, default=255, choices=range(1, 256), metavar='[1–255]')
    args = parser.parse_args()
    try:
        params = SkidParams(**json.loads(args.config.read_text(encoding='utf-8'))) if args.config else SkidParams()
    except (TypeError, ValueError, OSError) as exc:
        parser.error(str(exc))
    print(json.dumps({'estimated_parameters': asdict(params), 'command_delta': args.command,
                      'turns': [r for angle in (90, 120, 150, 180) for r in probe(params, args.command, angle)]}, indent=2))


if __name__ == '__main__':
    main()

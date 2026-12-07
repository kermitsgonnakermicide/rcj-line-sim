"""Standalone Python controllers for the line simulator.

Export ``create_controller(camera, speed)`` from a trusted local .py file.
The factory receives the simulator's Camera and base speed (0 to 1). Its
return value must implement ``update(frame, tick, yaw_rate=None)``: a uint8
BGR image, a zero-based tick at 30 Hz, and the previous tick's clockwise yaw
rate in degrees/s (or None). Return two finite real motor commands in
``(right, left)`` order, on the simulator's nominal -255 to 255 scale.
"""

import math
import sys
from importlib.util import module_from_spec, spec_from_file_location
from numbers import Real
from pathlib import Path
from uuid import uuid4


class PluginError(ValueError):
    """A plugin could not be loaded or did not follow the contract."""


class PluginController:
    """Expose the runner's fields without requiring them from plugins.

    Set gyro=True before the first tick to request yaw samples. A truthy hold
    requests a red stop; pivot_fault is an optional terminal status string.
    A truthy maneuver allows (0, 0) without reporting line loss. Dark, green and
    red_mask are optional image masks; target and junction are optional (x, y) pixels.
    Set junction_turn to left, right or u_turn to draw a chosen junction exit.
    Decisions, folds and pivots are optional lists of JSON-serializable events.
    """

    def __init__(self, controller, path):
        self._controller = controller
        self._path = path
        if not callable(getattr(controller, 'update', None)):
            raise PluginError(f'{path}: factory must return a controller with update(frame, tick, yaw_rate)')
        self._defaults = dict(gyro=False, hold=0, pivot_fault=None, maneuver=(),
                              dark=None, green=None, red_mask=None, target=None, junction=None, junction_turn=None,
                              decisions=[], folds=[], pivots=[])

    def __getattr__(self, name):
        if name not in self._defaults:
            raise AttributeError(name)
        return getattr(self._controller, name, self._defaults[name])

    def update(self, frame, tick, yaw_rate=None):
        commands = self._controller.update(frame, tick, yaw_rate)
        try:
            right, left = commands
            if all(isinstance(command, Real) and not isinstance(command, bool) for command in (right, left)):
                right, left = float(right), float(left)
                if math.isfinite(right) and math.isfinite(left):
                    return right, left
        except (TypeError, ValueError, OverflowError):
            pass
        raise PluginError(f'{self._path}: update at tick {tick} must return two finite real commands (right, left)')


def load_controller(path, camera, speed):
    """Load an explicitly selected .py file and construct a fresh controller.

    Plugins execute with the simulator's privileges. Only load trusted code.
    The loader does not add the plugin directory to Python's import path.
    """
    path = Path(path)
    if path.suffix != '.py' or not path.is_file():
        raise PluginError(f'{path}: select an existing local .py file')
    path = path.absolute()
    name = f'_line_sim_plugin_{uuid4().hex}'
    spec = spec_from_file_location(name, path)
    module = module_from_spec(spec)
    sys.modules[name] = module
    loaded = False
    try:
        # Read source directly so rapid edits do not pick up stale bytecode.
        exec(compile(path.read_bytes(), str(path), 'exec'), module.__dict__)
        factory = getattr(module, 'create_controller', None)
        if not callable(factory):
            raise PluginError(f'{path}: expected a callable create_controller(camera, speed)')
        controller = PluginController(factory(camera, speed), path)
        loaded = True
        return controller
    except PluginError:
        raise
    except Exception as exc:
        raise PluginError(f'{path}: could not load controller: {exc}') from exc
    finally:
        if not loaded:
            sys.modules.pop(name, None)

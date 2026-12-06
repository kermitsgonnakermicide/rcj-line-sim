"""Standalone flat-floor skid-steer plant. Dynamics use SI; camera poses use cm."""

import math
from dataclasses import dataclass, fields


@dataclass(frozen=True)
class SkidParams:
    """Uncalibrated SI defaults; slip speeds and inertias control numerical stiffness."""

    track_m: float = .15
    wheelbase_m: float = .10
    wheel_radius_m: float = .0304
    mass_kg: float = 1.
    yaw_inertia_kg_m2: float = .00375
    wheel_inertia_kg_m2: float = .00005
    stall_torque_nm: float = .045  # At each wheel, after gearing.
    no_load_speed_m_s: float = .40  # Rim speed at full command.
    longitudinal_mu: float = .70
    lateral_mu: float = .55
    longitudinal_slip_m_s: float = .12
    lateral_slip_m_s: float = .09

    def __post_init__(self):
        for field in fields(self):
            value = getattr(self, field.name)
            friction = field.name.endswith('_mu')
            if not math.isfinite(value) or value < 0 or (value == 0 and not friction):
                raise ValueError(f'{field.name} must be finite and {"nonnegative" if friction else "positive"}')


def _clamp_unit(value):
    return max(-1., min(1., value))


class SkidPlant:
    """Four fixed wheels on a rigid chassis, with equal normal loads."""

    def __init__(self, start=(0., 0., 0.), params=SkidParams()):
        x_cm, y_cm, self._heading = map(float, start)
        self._params = params
        self._x, self._y = x_cm / 100, y_cm / 100
        self._vx = self._vy = self._yaw_rate = 0.
        # (forward, left, command index) in body axes. Right wheels take command index 0.
        self._contacts = tuple((x, y, side)
                               for x in (params.wheelbase_m / 2, -params.wheelbase_m / 2)
                               for side, y in enumerate((-params.track_m / 2, params.track_m / 2)))
        self._wheel_spin = [0.] * len(self._contacts)

    def pose(self):
        """Return (x_cm right, y_cm down, heading radians CCW from north)."""
        return self._x * 100, self._y * 100, self._heading

    def step(self, right, left, dt=1/30):
        """Advance dt seconds with held commands in (right, left) order, clipped to ±255."""
        right, left = float(right), float(left)
        if not (math.isfinite(right) and math.isfinite(left)):
            raise ValueError('commands must be finite')
        if not math.isfinite(dt) or dt < 0:
            raise ValueError('dt must be finite and nonnegative')
        if dt == 0:
            return
        commands = _clamp_unit(right / 255), _clamp_unit(left / 255)
        substeps = math.ceil(dt / .001)
        substep_dt = dt / substeps
        for _ in range(substeps):
            self._substep(commands, substep_dt)

    def _substep(self, commands, dt):
        p = self._params
        s, c = math.sin(self._heading), math.cos(self._heading)
        forward = -s * self._vx - c * self._vy
        leftward = -c * self._vx + s * self._vy
        normal_load = p.mass_kg * 9.81 / len(self._contacts)
        force_forward = force_left = moment = 0.

        for i, (x, y, side) in enumerate(self._contacts):
            rim_speed = self._wheel_spin[i] * p.wheel_radius_m
            hub_forward = forward - self._yaw_rate * y
            hub_left = leftward + self._yaw_rate * x
            longitudinal = (rim_speed - hub_forward) / p.longitudinal_slip_m_s
            lateral = -hub_left / p.lateral_slip_m_s
            # Both components draw on the same per-wheel friction budget.
            scale = normal_load / max(1., math.hypot(longitudinal, lateral))
            fx = p.longitudinal_mu * longitudinal * scale
            fy = p.lateral_mu * lateral * scale
            torque = p.stall_torque_nm * _clamp_unit(commands[side] - rim_speed / p.no_load_speed_m_s)
            self._wheel_spin[i] += dt * (torque - fx * p.wheel_radius_m) / p.wheel_inertia_kg_m2
            force_forward += fx
            force_left += fy
            moment += x * fy - y * fx

        self._vx += dt * (-s * force_forward - c * force_left) / p.mass_kg
        self._vy += dt * (-c * force_forward + s * force_left) / p.mass_kg
        self._yaw_rate += dt * moment / p.yaw_inertia_kg_m2
        self._x += dt * self._vx
        self._y += dt * self._vy
        self._heading += dt * self._yaw_rate

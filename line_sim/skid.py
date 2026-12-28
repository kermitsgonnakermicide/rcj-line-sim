"""SI parameters for the Rust four-contact drive."""

import math
from dataclasses import astuple, dataclass, fields

from _rcj_core import Drive


@dataclass(frozen=True)
class SkidParams:
    track_m: float = .15
    wheelbase_m: float = .10
    wheel_radius_m: float = .0304
    mass_kg: float = 1.
    yaw_inertia_kg_m2: float = .00375
    wheel_inertia_kg_m2: float = .00005
    stall_torque_nm: float = .045
    no_load_speed_m_s: float = .40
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


class SkidPlant:
    def __init__(self, start=(0., 0., 0.), params=SkidParams(), yaw_gain=1., allow_reverse=True):
        plant = Drive(tuple(start), yaw_gain, allow_reverse, astuple(params))
        self.pose = plant.pose
        self.step = plant.step

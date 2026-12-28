use numpy::{PyReadonlyArray2, PyReadwriteArray2, PyUntypedArrayMethods};
use pyo3::{exceptions::PyValueError, prelude::*};

const HZ: usize = 30;
type Pose = (f64, f64, f64);

#[pyclass]
struct Drive {
    pose: Pose,
    gain: f64,
    reverse: bool,
    skid: Option<Skid>,
}

struct Skid {
    params: [f64; 12],
    vx: f64,
    vy: f64,
    yaw: f64,
    spin: [f64; 4],
}

impl Skid {
    fn advance(&mut self, pose: &mut Pose, commands: [f64; 2], dt: f64) {
        let [
            track,
            base,
            radius,
            mass,
            inertia,
            wheel_inertia,
            stall,
            speed,
            mu_x,
            mu_y,
            slip_x,
            slip_y,
        ] = self.params;
        let (mut x, mut y, mut heading) = (pose.0 / 100., pose.1 / 100., pose.2);
        let n = (dt * 1000.).ceil() as usize;
        let h = dt / n as f64;
        let normal = mass * 9.81 / 4.;
        for _ in 0..n {
            let (s, c) = heading.sin_cos();
            let forward = -s * self.vx - c * self.vy;
            let left = -c * self.vx + s * self.vy;
            let (mut fx, mut fy, mut moment) = (0., 0., 0.);
            for (i, spin) in self.spin.iter_mut().enumerate() {
                let u = if i < 2 { base } else { -base } * 0.5;
                let v = if i % 2 == 0 { -track } else { track } * 0.5;
                let rim = *spin * radius;
                let long = (rim - (forward - self.yaw * v)) / slip_x;
                let lat = -(left + self.yaw * u) / slip_y;
                let scale = normal / (long * long + lat * lat).max(1.).sqrt();
                let a = mu_x * long * scale;
                let b = mu_y * lat * scale;
                let torque = stall * (commands[i % 2] - rim / speed).clamp(-1., 1.);
                *spin += h * (torque - a * radius) / wheel_inertia;
                fx += a;
                fy += b;
                moment += u * b - v * a;
            }
            self.vx += h * (-s * fx - c * fy) / mass;
            self.vy += h * (-c * fx + s * fy) / mass;
            self.yaw += h * moment / inertia;
            x += h * self.vx;
            y += h * self.vy;
            heading += h * self.yaw;
        }
        *pose = (100. * x, 100. * y, heading);
    }
}

#[pymethods]
impl Drive {
    #[new]
    #[pyo3(signature=(pose, gain, reverse, params=None))]
    fn new(pose: Pose, gain: f64, reverse: bool, params: Option<[f64; 12]>) -> Self {
        Self {
            pose,
            gain,
            reverse,
            skid: params.map(|params| Skid {
                params,
                vx: 0.,
                vy: 0.,
                yaw: 0.,
                spin: [0.; 4],
            }),
        }
    }
    fn pose(&self) -> Pose {
        self.pose
    }

    #[pyo3(signature=(right,left,dt=1. / HZ as f64))]
    fn step(&mut self, mut right: f64, mut left: f64, dt: f64) -> PyResult<()> {
        if !right.is_finite()
            || !left.is_finite()
            || !dt.is_finite()
            || !(0.0..=3600.).contains(&dt)
        {
            return Err(PyValueError::new_err(
                "commands must be finite and dt must be in [0, 3600] seconds",
            ));
        }
        if dt == 0. {
            return Ok(());
        }
        if !self.reverse {
            right = right.max(0.);
            left = left.max(0.);
        }
        if self.gain != 1. {
            let avg = (right + left) / 2.;
            let diff = (right - left) / 2. * self.gain;
            (right, left) = (avg + diff, avg - diff);
        }
        if let Some(skid) = &mut self.skid {
            skid.advance(
                &mut self.pose,
                [right, left].map(|v| (v / 255.).clamp(-1., 1.)),
                dt,
            );
        } else {
            let distance = (right + left) * (40. * dt / (2. * 255.));
            let half = (right - left) * (40. * dt / (2. * 255. * 15.));
            let chord = if half == 0. {
                distance
            } else {
                distance * half.sin() / half
            };
            let (s, c) = (self.pose.2 + half).sin_cos();
            self.pose.0 -= chord * s;
            self.pose.1 -= chord * c;
            self.pose.2 += 2. * half;
        }
        Ok(())
    }
}

#[pyclass]
struct Route {
    points: Vec<(f64, f64)>,
    index: usize,
}

#[pymethods]
impl Route {
    #[new]
    fn new(points: PyReadonlyArray2<'_, f64>) -> PyResult<Self> {
        if points.shape()[1] != 2 || points.shape()[0] == 0 {
            return Err(PyValueError::new_err("expected a nonempty N x 2 route"));
        }
        Ok(Self {
            points: points
                .as_array()
                .rows()
                .into_iter()
                .map(|p| (p[0], p[1]))
                .collect(),
            index: 0,
        })
    }

    fn locate(&mut self, x: f64, y: f64) -> (usize, f64) {
        // Do not jump onto a later traversal of the same intersection.
        let mut best = f64::INFINITY;
        for i in self.index..(self.index + 12).min(self.points.len()) {
            let (u, v) = self.points[i];
            let d = (u - x).powi(2) + (v - y).powi(2);
            if d < best {
                best = d;
                self.index = i;
            }
        }
        (self.index, best.sqrt())
    }
}

// Fuse the camera transform and scale into one pass over reusable OpenCV maps.
#[pyfunction]
fn project(
    ahead: PyReadonlyArray2<'_, f32>,
    side: PyReadonlyArray2<'_, f32>,
    pose: Pose,
    mut map_x: PyReadwriteArray2<'_, f32>,
    mut map_y: PyReadwriteArray2<'_, f32>,
) -> PyResult<()> {
    if [side.shape(), map_x.shape(), map_y.shape()]
        .iter()
        .any(|&shape| shape != ahead.shape())
    {
        return Err(PyValueError::new_err(
            "camera maps must have matching dimensions",
        ));
    }
    let (x, y, angle) = pose;
    let (s, c) = angle.sin_cos();
    let (x, y, s, c) = (x as f32, y as f32, s as f32, c as f32);
    let rays = ahead.as_slice()?.iter().zip(side.as_slice()?);
    let maps = map_x.as_slice_mut()?.iter_mut().zip(map_y.as_slice_mut()?);
    for ((u, v), (&a, &b)) in maps.zip(rays) {
        *u = (x - s * a + c * b) * 10.;
        *v = (y - c * a - s * b) * 10.;
    }
    Ok(())
}

#[pymodule]
fn _rcj_core(m: &Bound<'_, PyModule>) -> PyResult<()> {
    m.add_class::<Drive>()?;
    m.add_class::<Route>()?;
    m.add_function(wrap_pyfunction!(project, m)?)?;
    m.add("CONTROL_HZ", HZ)
}

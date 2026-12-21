//! Orientation-only complementary filter. Quaternion order is [w, x, y, z].
use crate::input::Sample;
pub type Quaternion = [f64; 4];
const IDENTITY: Quaternion = [1., 0., 0., 0.];
const SCALE: f64 = 0.00122179161;
fn multiply(a: Quaternion, b: Quaternion) -> Quaternion {
    [
        a[0] * b[0] - a[1] * b[1] - a[2] * b[2] - a[3] * b[3],
        a[0] * b[1] + a[1] * b[0] + a[2] * b[3] - a[3] * b[2],
        a[0] * b[2] - a[1] * b[3] + a[2] * b[0] + a[3] * b[1],
        a[0] * b[3] + a[1] * b[2] - a[2] * b[1] + a[3] * b[0],
    ]
}
fn conjugate(q: Quaternion) -> Quaternion {
    [q[0], -q[1], -q[2], -q[3]]
}
fn normalize(q: Quaternion) -> Quaternion {
    let n = q.iter().map(|v| v * v).sum::<f64>().sqrt();
    if n > 1e-12 && n.is_finite() {
        q.map(|v| v / n)
    } else {
        IDENTITY
    }
}
pub struct Orientation {
    q: Quaternion,
    reference: Quaternion,
    tick: Option<u32>,
}
impl Default for Orientation {
    fn default() -> Self {
        Self {
            q: IDENTITY,
            reference: IDENTITY,
            tick: None,
        }
    }
}
impl Orientation {
    pub fn reset(&mut self) {
        *self = Self::default();
    }
    pub fn recenter(&mut self) {
        self.reference = conjugate(self.q);
    }
    pub fn quaternion(&self) -> Quaternion {
        normalize(multiply(self.reference, self.q))
    }
    pub fn feed(&mut self, samples: &[Sample], bias: [f64; 3]) {
        for sample in samples {
            let previous = self.tick.replace(sample.t);
            let Some(previous) = previous else { continue };
            let dt = sample.t.wrapping_sub(previous) as f64 / 1_000_000.;
            if dt <= 0. || dt > 0.012 {
                continue;
            }
            let mut rate: [f64; 3] =
                std::array::from_fn(|i| (sample.gyro[i] as f64 - bias[i]) * SCALE);
            if rate.iter().any(|v| !v.is_finite() || v.abs() > 3.1) {
                continue;
            }
            let a = sample.accel.map(f64::from);
            let norm = a.iter().map(|v| v * v).sum::<f64>().sqrt();
            // Only use acceleration near 1 g to correct pitch and roll.
            if (1600. ..=2500.).contains(&norm) {
                let measured = a.map(|v| v / norm);
                let gravity = multiply(multiply(conjugate(self.q), [0., 0., 0., 1.]), self.q);
                let g = [gravity[1], gravity[2], gravity[3]];
                let error = [
                    measured[1] * g[2] - measured[2] * g[1],
                    measured[2] * g[0] - measured[0] * g[2],
                    measured[0] * g[1] - measured[1] * g[0],
                ];
                for i in 0..3 {
                    rate[i] += 1.5 * error[i];
                }
            }
            let derivative = multiply(self.q, [0., rate[0], rate[1], rate[2]]);
            self.q = normalize(std::array::from_fn(|i| {
                self.q[i] + derivative[i] * dt * 0.5
            }));
        }
    }
}
#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn integrates_and_recenters() {
        let mut o = Orientation::default();
        let samples: Vec<_> = (0..100)
            .map(|i| Sample {
                t: i * 4800,
                accel: [0; 3],
                gyro: [0, 0, 500],
            })
            .collect();
        o.feed(&samples, [0.; 3]);
        assert!(o.quaternion()[3].abs() > 0.1);
        o.recenter();
        assert!((o.quaternion()[0] - 1.).abs() < 1e-9);
        assert!(o.quaternion()[3].abs() < 1e-9);
    }
    #[test]
    fn skips_gaps_and_spikes_and_handles_wrap() {
        let mut o = Orientation::default();
        let samples = [
            Sample {
                t: u32::MAX - 2400,
                accel: [0; 3],
                gyro: [0, 0, 1000],
            },
            Sample {
                t: 2400,
                accel: [0; 3],
                gyro: [0, 0, 1000],
            },
            Sample {
                t: 100000,
                accel: [0; 3],
                gyro: [0, 0, 1000],
            },
            Sample {
                t: 104800,
                accel: [0; 3],
                gyro: [0, 0, 30000],
            },
        ];
        o.feed(&samples, [0.; 3]);
        assert!(o.quaternion()[3] > 0.);
        assert!(o.quaternion()[3] < 0.01);
        o.reset();
        assert_eq!(o.quaternion(), IDENTITY);
    }
    #[test]
    fn stationary_bias_does_not_rotate() {
        let mut o = Orientation::default();
        let samples: Vec<_> = (0..100)
            .map(|i| Sample {
                t: i * 4800,
                accel: [0; 3],
                gyro: [5, -4, 3],
            })
            .collect();
        o.feed(&samples, [5., -4., 3.]);
        assert_eq!(o.quaternion(), IDENTITY);
    }
}

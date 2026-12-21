//! Shared controller processing, configuration and diagnostics.
pub mod diagnostics;
pub mod game_profiles;
pub mod gestures;
pub mod input;
pub mod keyboard;
#[cfg(feature = "openvr-driver")]
pub mod openvr;
pub mod orientation;
pub mod presets;
pub mod radial;
pub mod runtime;
pub mod timing;
pub mod vr;
const MAX_DT: f64 = 0.012;
const MAX_RATE: f64 = 2500.0;
const SCALE: f64 = 0.00122179161;
const PIXELS_PER_RADIAN: f64 = 1.5 / SCALE;

#[derive(Clone, Copy, PartialEq)]
pub struct Settings {
    pub axes: [usize; 2],
    pub invert: [bool; 2],
    pub sensitivity: f64,
    pub axis_gain: [f64; 2],
    pub smoothing: f64,
    pub deadzone: f64,
    pub curve: f64,
    pub max_speed: f64,
    pub bias: [f64; 3],
}

impl Default for Settings {
    fn default() -> Self {
        Self {
            axes: [2, 0],
            invert: [false; 2],
            sensitivity: 1.0,
            axis_gain: [1.0; 2],
            smoothing: 0.15,
            deadzone: 12.0,
            curve: 1.0,
            max_speed: 1800.0,
            bias: [0.0; 3],
        }
    }
}

#[derive(Default)]
pub struct Motion {
    profile: Option<Settings>,
    timestamp: Option<u32>,
    backward: Option<u32>,
    filtered: [f64; 2],
    remainder: [f64; 2],
}

impl Motion {
    pub fn reset(&mut self) {
        *self = Self::default();
    }

    pub fn update(&mut self, samples: &[(u32, [i16; 3])], s: &Settings) -> [i32; 2] {
        if s.axes.iter().any(|&a| a >= 3)
            || ![
                s.sensitivity,
                s.axis_gain[0],
                s.axis_gain[1],
                s.smoothing,
                s.deadzone,
                s.curve,
                s.max_speed,
                s.bias[0],
                s.bias[1],
                s.bias[2],
            ]
            .iter()
            .all(|v| v.is_finite())
        {
            self.reset();
            return [0; 2];
        }
        if self.profile != Some(*s) {
            self.reset();
            self.profile = Some(*s);
        }
        let smoothing = s.smoothing.clamp(0.0, 0.95);
        let deadzone = s.deadzone.clamp(0.0, 80.0);
        let gain = s.sensitivity.clamp(0.05, 10.0);
        let gains = s.axis_gain.map(|v| (gain * v.clamp(0.05, 10.0)).min(10.0));
        let curve = s.curve.clamp(0.5, 2.5);
        let speed = s.max_speed.clamp(100.0, 6000.0);
        let mut total = [0.0; 2];
        for &(tick, raw) in samples {
            let Some(previous) = self.timestamp else {
                self.timestamp = Some(tick);
                continue;
            };
            let ticks = tick.wrapping_sub(previous);
            if ticks == 0 {
                continue;
            }
            if ticks >= 0x80000000 {
                if let Some(back) = self.backward {
                    let step = tick.wrapping_sub(back);
                    if step > 0 && step <= 12000 {
                        self.timestamp = Some(tick);
                        self.backward = None;
                        self.filtered = [0.0; 2];
                        self.remainder = [0.0; 2];
                        continue;
                    }
                }
                self.backward = Some(tick);
                continue;
            }
            self.backward = None;
            self.timestamp = Some(tick);
            let dt = ticks as f64 / 1_000_000.0;
            let corrected: [f64; 3] = std::array::from_fn(|i| raw[i] as f64 - s.bias[i]);
            if dt > MAX_DT || corrected.iter().any(|v| v.abs() > MAX_RATE) {
                self.filtered = [0.0; 2];
                self.remainder = [0.0; 2];
                continue;
            }
            let alpha = if smoothing == 0.0 {
                1.0
            } else {
                1.0 - smoothing.powf(dt / 0.0048)
            };
            let mut delta = [0.0_f64; 2];
            for i in 0..2 {
                let value = corrected[s.axes[i]];
                let value = (value.abs() - deadzone).max(0.0).copysign(value);
                let value = ((value.abs() / MAX_RATE).powf(curve) * MAX_RATE).copysign(value);
                self.filtered[i] += alpha * (value - self.filtered[i]);
                let rate = self.filtered[i] * SCALE;
                delta[i] =
                    rate * dt * PIXELS_PER_RADIAN * gains[i] * if s.invert[i] { -1.0 } else { 1.0 };
            }
            let length = delta[0].hypot(delta[1]);
            if length > speed * dt {
                for v in &mut delta {
                    *v *= speed * dt / length;
                }
            }
            for i in 0..2 {
                total[i] += delta[i];
            }
        }
        let mut out = [0; 2];
        for i in 0..2 {
            let mut value = total[i] + self.remainder[i];
            if (value - value.round()).abs() < 1e-9 {
                value = value.round();
            }
            out[i] = value as i32;
            self.remainder[i] = value - out[i] as f64;
        }
        out
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn stationary_and_spikes_do_not_move() {
        let mut m = Motion::default();
        let s = Settings::default();
        assert_eq!(
            m.update(&[(0, [3; 3]), (4800, [3; 3]), (9600, [3000; 3])], &s),
            [0, 0]
        );
    }
    #[test]
    fn moves_and_resets() {
        let mut m = Motion::default();
        let s = Settings::default();
        let samples: Vec<_> = (0..20).map(|i| (i * 4800, [0, 0, 1000])).collect();
        assert!(m.update(&samples, &s)[0] > 0);
        m.reset();
        assert_eq!(m.update(&samples[..1], &s), [0, 0]);
    }
    #[test]
    fn rejects_gap_and_handles_clock_wrap() {
        let mut m = Motion::default();
        let s = Settings::default();
        assert_eq!(
            m.update(
                &[
                    (u32::MAX - 100, [0, 0, 1000]),
                    (100, [0, 0, 1000]),
                    (100000, [0, 0, 1000])
                ],
                &s
            ),
            [0, 0]
        );
    }
}

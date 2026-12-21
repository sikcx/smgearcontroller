//! Button-gated gestures. Times use the controller's wrapping microsecond clock.
use crate::input::Packet;

pub const ACTIONS: [&str; 8] = [
    "swipe_left",
    "swipe_right",
    "swipe_up",
    "swipe_down",
    "double_tap",
    "tilt_left",
    "tilt_right",
    "shake",
];

#[derive(Default)]
pub struct Gestures {
    touch: Option<([u16; 2], u32, f64)>,
    peak: Option<([u16; 2], u32, f64)>,
    last_tap: Option<u32>,
    tilt: i8,
    last_shake: Option<u32>,
}
impl Gestures {
    pub fn update(&mut self, enabled: bool, packet: &Packet) -> Vec<&'static str> {
        if !enabled {
            *self = Self::default();
            return vec![];
        }
        let Some(sample) = packet.imu.last() else {
            return vec![];
        };
        let t = sample.t;
        let mut actions = Vec::new();
        match (self.touch, packet.touch) {
            (None, Some(pos)) => self.touch = Some((pos, t, 0.)),
            (Some((start, at, max)), Some(pos)) => {
                let d = (pos[0] as f64 - start[0] as f64).hypot(pos[1] as f64 - start[1] as f64);
                self.touch = Some((start, at, max.max(d)));
            }
            (Some((start, at, max)), None) => {
                let duration = t.wrapping_sub(at);
                if duration <= 700_000 && max >= 65. {
                    // Direction is obtained from the last contact position.
                    // The position is stored separately below through the peak vector.
                    if let Some((pos, _, _)) = self.peak {
                        let dx = pos[0] as i32 - start[0] as i32;
                        let dy = pos[1] as i32 - start[1] as i32;
                        actions.push(if dx.abs() >= dy.abs() {
                            if dx > 0 {
                                "swipe_right"
                            } else {
                                "swipe_left"
                            }
                        } else if dy > 0 {
                            "swipe_down"
                        } else {
                            "swipe_up"
                        });
                    }
                    self.last_tap = None;
                } else if duration <= 250_000 && max < 25. {
                    if self
                        .last_tap
                        .is_some_and(|last| t.wrapping_sub(last) <= 350_000)
                    {
                        actions.push("double_tap");
                        self.last_tap = None;
                    } else {
                        self.last_tap = Some(t);
                    }
                } else {
                    self.last_tap = None;
                }
                self.touch = None;
                self.peak = None;
            }
            _ => {}
        }
        if let Some((start, at, max)) = self.touch {
            if let Some(pos) = packet.touch {
                let d = (pos[0] as f64 - start[0] as f64).hypot(pos[1] as f64 - start[1] as f64);
                if self.peak.is_none() || d >= self.peak.unwrap().2 {
                    self.peak = Some((pos, at, d.max(max)));
                }
            }
        }
        let ax = sample.accel[0] as f64;
        let az = sample.accel[2] as f64;
        let norm = sample
            .accel
            .iter()
            .map(|v| (*v as f64).powi(2))
            .sum::<f64>()
            .sqrt();
        if (1600.0..=2500.0).contains(&norm) && az.abs() > 600. {
            let tilt = if ax > 1100. {
                1
            } else if ax < -1100. {
                -1
            } else if ax.abs() < 700. {
                0
            } else {
                self.tilt
            };
            if tilt != self.tilt && tilt != 0 {
                actions.push(if tilt > 0 { "tilt_right" } else { "tilt_left" });
            }
            self.tilt = tilt;
        }
        if norm > 5000.
            && self
                .last_shake
                .is_none_or(|last| t.wrapping_sub(last) > 800_000)
        {
            actions.push("shake");
            self.last_shake = Some(t);
        }
        actions
    }
}
#[cfg(test)]
mod tests {
    use super::*;
    use crate::input::Sample;
    fn p(t: u32, touch: Option<[u16; 2]>, accel: [i16; 3]) -> Packet {
        Packet {
            imu: vec![Sample {
                t,
                accel,
                gyro: [0; 3],
            }],
            touch,
            mag: [0; 3],
            buttons: vec![],
        }
    }
    #[test]
    fn swipe_and_double_tap_are_gated() {
        let mut g = Gestures::default();
        g.update(true, &p(0, Some([100, 100]), [0; 3]));
        g.update(true, &p(10000, Some([200, 100]), [0; 3]));
        assert_eq!(g.update(true, &p(20000, None, [0; 3])), vec!["swipe_right"]);
        for t in [100000, 200000] {
            g.update(true, &p(t, Some([50, 50]), [0; 3]));
            let a = g.update(true, &p(t + 10000, None, [0; 3]));
            if t == 200000 {
                assert_eq!(a, vec!["double_tap"]);
            }
        }
        g.update(true, &p(300000, Some([10, 10]), [0; 3]));
        g.update(false, &p(310000, None, [0; 3]));
        assert!(g.update(true, &p(320000, None, [0; 3])).is_empty());
    }
    #[test]
    fn tilt_requires_return_to_center_and_shake_has_cooldown() {
        let mut g = Gestures::default();
        assert_eq!(
            g.update(true, &p(0, None, [1200, 0, 1600])),
            vec!["tilt_right"]
        );
        assert!(g.update(true, &p(10000, None, [1200, 0, 1600])).is_empty());
        g.update(true, &p(20000, None, [0, 0, 2000]));
        assert_eq!(
            g.update(true, &p(30000, None, [-1200, 0, 1600])),
            vec!["tilt_left"]
        );
        assert_eq!(g.update(true, &p(40000, None, [6000, 0, 0])), vec!["shake"]);
        assert!(g.update(true, &p(50000, None, [6000, 0, 0])).is_empty());
        assert_eq!(
            g.update(true, &p(900000, None, [6000, 0, 0])),
            vec!["shake"]
        );
    }
}

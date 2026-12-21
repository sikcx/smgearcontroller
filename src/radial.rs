//! Eight-way touchpad selector, centered on the first touch while the menu is held.
use crate::input::Config;

pub const DIRECTIONS: [&str; 8] = [
    "North",
    "North-east",
    "East",
    "South-east",
    "South",
    "South-west",
    "West",
    "North-west",
];

#[derive(Default)]
pub struct Radial {
    active: bool,
    origin: Option<[u16; 2]>,
    selected: Option<usize>,
}
impl Radial {
    pub fn active(&self) -> bool {
        self.active
    }
    pub fn selected(&self) -> Option<usize> {
        self.selected
    }
    pub fn update(&mut self, held: bool, touch: Option<[u16; 2]>, threshold: f64) -> Option<usize> {
        if !held {
            let action = if self.active { self.selected } else { None };
            *self = Self::default();
            return action;
        }
        if !self.active {
            self.active = true;
            self.origin = touch;
        }
        if let Some(pos) = touch {
            if let Some(origin) = self.origin {
                let dx = pos[0] as f64 - origin[0] as f64;
                let dy = pos[1] as f64 - origin[1] as f64;
                self.selected = if dx.hypot(dy) < threshold {
                    None
                } else {
                    Some(
                        ((dx.atan2(-dy) / std::f64::consts::FRAC_PI_4).round() as i32).rem_euclid(8)
                            as usize,
                    )
                };
            } else {
                self.origin = Some(pos);
            }
        }
        self.selected
    }
    // A disconnect must cancel, never execute, the pending action.
    pub fn cancel(&mut self) {
        *self = Self::default();
    }
}
impl Config {
    pub fn consumes(&self, button: &str) -> bool {
        (self.gyro_enabled && self.gyro_clutch_enabled && self.gyro_clutch_button == button)
            || (self.radial_enabled && self.radial_button == button)
            || (self.gestures_enabled && self.gesture_button == button)
    }
}
#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn selects_on_release_and_cancels() {
        let mut r = Radial::default();
        r.update(true, Some([100, 100]), 20.);
        assert_eq!(r.update(true, Some([140, 100]), 20.), Some(2));
        assert_eq!(r.update(false, None, 20.), Some(2));
        r.update(true, Some([100, 100]), 20.);
        r.update(true, Some([100, 60]), 20.);
        r.cancel();
        assert_eq!(r.update(false, None, 20.), None);
    }
    #[test]
    fn center_cancels_selection() {
        let mut r = Radial::default();
        r.update(true, Some([100, 100]), 20.);
        r.update(true, Some([130, 70]), 20.);
        r.update(true, Some([105, 100]), 20.);
        assert_eq!(r.update(false, None, 20.), None);
    }
}

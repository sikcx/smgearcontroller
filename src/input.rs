use evdev::{EventType, InputEvent, KeyCode, RelativeAxisCode};
use serde::{Deserialize, Serialize};
use std::{
    collections::{BTreeMap, BTreeSet},
    str::FromStr,
};

pub const BUTTONS: [&str; 6] = ["trigger", "home", "back", "click", "vol_up", "vol_down"];
const BITS: [u8; 6] = [1, 2, 4, 8, 16, 32];

#[derive(Clone, Debug, Serialize, Deserialize)]
pub struct Sample {
    pub t: u32,
    pub accel: [i16; 3],
    pub gyro: [i16; 3],
}
#[derive(Clone, Debug, Serialize, Deserialize)]
pub struct Packet {
    pub imu: Vec<Sample>,
    pub mag: [i16; 3],
    pub touch: Option<[u16; 2]>,
    pub buttons: Vec<String>,
}

pub fn decode(data: &[u8]) -> Result<Packet, &'static str> {
    if data.len() != 60 {
        return Err("expected 60-byte telemetry packet");
    }
    let xyz = |i: usize| -> [i16; 3] {
        std::array::from_fn(|n| i16::from_le_bytes([data[i + 2 * n], data[i + 2 * n + 1]]))
    };
    let imu = [0, 16, 32]
        .into_iter()
        .map(|i| Sample {
            t: u32::from_le_bytes(data[i..i + 4].try_into().unwrap()),
            accel: xyz(i + 4),
            gyro: xyz(i + 10),
        })
        .collect();
    let touch = if data[54] & 0xf0 == 0x10 {
        Some([
            ((data[54] as u16 & 15) << 6) | (data[55] as u16 >> 2),
            ((data[55] as u16 & 3) << 8) | data[56] as u16,
        ])
    } else {
        None
    };
    let buttons = BUTTONS
        .iter()
        .zip(BITS)
        .filter(|(_, bit)| data[58] & bit != 0)
        .map(|(name, _)| name.to_string())
        .collect();
    Ok(Packet {
        imu,
        mag: xyz(48),
        touch,
        buttons,
    })
}

#[derive(Clone, Serialize, Deserialize)]
#[serde(default)]
pub struct Config {
    pub address: String,
    pub touchpad: bool,
    pub buttons_enabled: bool,
    pub scroll: bool,
    pub touch_speed: f64,
    pub touch_acceleration: f64,
    pub touch_smoothing: f64,
    pub touch_invert_x: bool,
    pub touch_invert_y: bool,
    pub scroll_speed: f64,
    pub scroll_natural: bool,
    pub scroll_modifier: String,
    pub mappings: BTreeMap<String, String>,
    pub gyro_enabled: bool,
    pub gyro_sensitivity: f64,
    pub gyro_x_sensitivity: f64,
    pub gyro_y_sensitivity: f64,
    pub gyro_smoothing: f64,
    pub gyro_deadzone: f64,
    pub gyro_curve: f64,
    pub gyro_max_speed: f64,
    pub gyro_axes: [usize; 2],
    pub gyro_invert: [bool; 2],
    pub gyro_bias: [f64; 3],
    pub gyro_mouse_buttons: BTreeMap<String, String>,
    pub keyboard_enabled: bool,
    pub keyboard_bindings: BTreeMap<String, String>,
    pub keyboard_behavior: BTreeMap<String, String>,
}
impl Default for Config {
    fn default() -> Self {
        Self {
            address: String::new(),
            touchpad: true,
            buttons_enabled: true,
            scroll: true,
            touch_speed: 1.,
            touch_acceleration: 1.,
            touch_smoothing: 0.5,
            touch_invert_x: false,
            touch_invert_y: false,
            scroll_speed: 1.,
            scroll_natural: false,
            scroll_modifier: "back".into(),
            mappings: BUTTONS
                .into_iter()
                .zip([
                    "BTN_LEFT",
                    "KEY_LEFTMETA",
                    "KEY_BACK",
                    "BTN_RIGHT",
                    "KEY_VOLUMEUP",
                    "KEY_VOLUMEDOWN",
                ])
                .map(|(a, b)| (a.into(), b.into()))
                .collect(),
            gyro_enabled: false,
            gyro_sensitivity: 1.,
            gyro_x_sensitivity: 1.,
            gyro_y_sensitivity: 1.,
            gyro_smoothing: 0.15,
            gyro_deadzone: 12.,
            gyro_curve: 1.,
            gyro_max_speed: 1800.,
            gyro_axes: [2, 0],
            gyro_invert: [false; 2],
            gyro_bias: [0.; 3],
            gyro_mouse_buttons: [
                ("trigger".into(), "BTN_LEFT".into()),
                ("click".into(), "BTN_RIGHT".into()),
            ]
            .into(),
            keyboard_enabled: false,
            keyboard_bindings: BUTTONS
                .into_iter()
                .zip([
                    "KEY_ENTER",
                    "KEY_LEFTMETA",
                    "KEY_ESC",
                    "KEY_SPACE",
                    "KEY_VOLUMEUP",
                    "KEY_VOLUMEDOWN",
                ])
                .map(|(k, v)| (k.into(), v.into()))
                .collect(),
            keyboard_behavior: BTreeMap::new(),
        }
    }
}
impl Config {
    pub fn validate(&self) -> Result<(), String> {
        if !self.address.is_empty() && self.address.parse::<bluer::Address>().is_err() {
            return Err("Invalid Bluetooth address".into());
        }
        for (v, lo, hi) in [
            (self.touch_speed, 0.05, 10.),
            (self.touch_acceleration, 1., 3.),
            (self.touch_smoothing, 0., 0.95),
            (self.scroll_speed, 0.05, 10.),
            (self.gyro_sensitivity, 0.05, 10.),
            (self.gyro_x_sensitivity, 0.05, 10.),
            (self.gyro_y_sensitivity, 0.05, 10.),
            (self.gyro_smoothing, 0., 0.95),
            (self.gyro_deadzone, 0., 80.),
            (self.gyro_curve, 0.5, 2.5),
            (self.gyro_max_speed, 100., 6000.),
        ] {
            if !(lo..=hi).contains(&v) {
                return Err(format!("setting outside {lo}..{hi}"));
            }
        }
        if self.gyro_axes.iter().any(|&v| v > 2)
            || self
                .gyro_bias
                .iter()
                .any(|v| !v.is_finite() || v.abs() > 32768.)
            || !BUTTONS.contains(&self.scroll_modifier.as_str())
        {
            return Err("invalid axis, bias or scroll modifier".into());
        }
        for name in BUTTONS {
            parse_keys(self.mappings.get(name).ok_or("missing button mapping")?)?;
            let keys = self
                .keyboard_bindings
                .get(name)
                .ok_or("missing keyboard binding")?;
            if keys != "none" && keys.split('+').any(|k| !k.trim().starts_with("KEY_")) {
                return Err("keyboard bindings must use KEY_ codes".into());
            }
            parse_keys(keys)?;
            if let Some(mode) = self.keyboard_behavior.get(name) {
                if !["hold", "tap", "double", "long", "toggle", "repeat"].contains(&mode.as_str()) {
                    return Err("invalid keyboard behavior".into());
                }
            }
        }
        for (name, code) in &self.gyro_mouse_buttons {
            if !BUTTONS.contains(&name.as_str())
                || !["BTN_LEFT", "BTN_RIGHT", "BTN_MIDDLE", "DISABLED"].contains(&code.as_str())
            {
                return Err("invalid gyro mouse button mapping".into());
            }
        }
        Ok(())
    }
    pub fn motion_settings(&self) -> crate::Settings {
        crate::Settings {
            axes: self.gyro_axes,
            invert: self.gyro_invert,
            sensitivity: self.gyro_sensitivity,
            axis_gain: [self.gyro_x_sensitivity, self.gyro_y_sensitivity],
            smoothing: self.gyro_smoothing,
            deadzone: self.gyro_deadzone,
            curve: self.gyro_curve,
            max_speed: self.gyro_max_speed,
            bias: self.gyro_bias,
        }
    }
}
pub fn parse_keys(s: &str) -> Result<Vec<KeyCode>, String> {
    if s.eq_ignore_ascii_case("none") {
        return Ok(vec![]);
    }
    s.split('+')
        .map(|v| KeyCode::from_str(v.trim()).map_err(|_| format!("unknown key {v}")))
        .collect()
}
pub type Event = InputEvent;
pub fn relative(axis: RelativeAxisCode, value: i32) -> Event {
    InputEvent::new(EventType::RELATIVE.0, axis.0, value)
}

#[derive(Default)]
pub struct Mapper {
    held: BTreeSet<u16>,
    touch: Option<[u16; 2]>,
    smooth: Option<[f64; 2]>,
    remainder: [f64; 2],
    scroll_rem: [f64; 2],
    scroll_notches: [i32; 2],
    modifier_travel: f64,
    modifier_down: bool,
    modifier_slid: bool,
    motion: crate::Motion,
}
impl Mapper {
    pub fn release(&mut self) -> Vec<Event> {
        let events = self
            .held
            .iter()
            .map(|&k| InputEvent::new(EventType::KEY.0, k, 0))
            .collect();
        *self = Self::default();
        events
    }
    pub fn feed(&mut self, p: &Packet, c: &Config) -> Vec<Event> {
        let mut out = Vec::new();
        let modifier = c.touchpad && c.scroll && p.buttons.contains(&c.scroll_modifier);
        if modifier && !self.modifier_down {
            self.modifier_travel = 0.;
            self.modifier_slid = false;
        }
        let mut desired = BTreeSet::new();
        if c.buttons_enabled {
            for b in &p.buttons {
                if modifier && b == &c.scroll_modifier {
                    continue;
                }
                if let Some(keys) = c.mappings.get(b).and_then(|s| parse_keys(s).ok()) {
                    desired.extend(keys.into_iter().map(|k| k.0));
                }
            }
        }
        if c.gyro_enabled {
            for button in &p.buttons {
                if let Some(code) = c
                    .gyro_mouse_buttons
                    .get(button)
                    .and_then(|s| KeyCode::from_str(s).ok())
                {
                    desired.insert(code.0);
                }
            }
        }
        if self.modifier_down && !modifier && !self.modifier_slid && c.buttons_enabled {
            if let Some(keys) = c
                .mappings
                .get(&c.scroll_modifier)
                .and_then(|s| parse_keys(s).ok())
            {
                for k in keys.iter().filter(|k| !self.held.contains(&k.0)) {
                    out.push(InputEvent::new(EventType::KEY.0, k.0, 1));
                }
                out.push(InputEvent::new(0, 0, 0));
                for k in keys.iter().rev().filter(|k| !self.held.contains(&k.0)) {
                    out.push(InputEvent::new(EventType::KEY.0, k.0, 0));
                }
            }
        }
        self.modifier_down = modifier;
        for &k in desired.difference(&self.held) {
            out.push(InputEvent::new(EventType::KEY.0, k, 1));
        }
        for &k in self.held.difference(&desired) {
            out.push(InputEvent::new(EventType::KEY.0, k, 0));
        }
        self.held = desired;
        let touch = if c.touchpad { p.touch } else { None };
        match (self.touch, touch, self.smooth) {
            (Some(prev), Some(pos), Some(old)) => {
                let distance =
                    (pos[0] as f64 - prev[0] as f64).hypot(pos[1] as f64 - prev[1] as f64);
                if distance > 80. {
                    self.smooth = Some(pos.map(f64::from));
                } else {
                    let new = std::array::from_fn(|i| {
                        old[i] + (1. - c.touch_smoothing) * (pos[i] as f64 - old[i])
                    });
                    let d = [new[0] - old[0], new[1] - old[1]];
                    self.smooth = Some(new);
                    if modifier {
                        self.modifier_travel += d[0].hypot(d[1]);
                        if self.modifier_travel >= 10. {
                            self.modifier_slid = true;
                        }
                        if self.modifier_slid {
                            let sign = if c.scroll_natural { 1. } else { -1. };
                            for (i, axis, value) in [
                                (0, RelativeAxisCode::REL_WHEEL_HI_RES, sign * d[1]),
                                (1, RelativeAxisCode::REL_HWHEEL_HI_RES, -sign * d[0]),
                            ] {
                                let v = value * 6. * c.scroll_speed + self.scroll_rem[i];
                                let n = v as i32;
                                self.scroll_rem[i] = v - n as f64;
                                if n != 0 {
                                    out.push(relative(axis, n));
                                    self.scroll_notches[i] += n;
                                    let notches = self.scroll_notches[i] / 120;
                                    self.scroll_notches[i] -= notches * 120;
                                    if notches != 0 {
                                        let legacy = if i == 0 {
                                            RelativeAxisCode::REL_WHEEL
                                        } else {
                                            RelativeAxisCode::REL_HWHEEL
                                        };
                                        out.push(relative(legacy, notches));
                                    }
                                }
                            }
                        }
                    } else {
                        let dist = d[0].hypot(d[1]);
                        let gain = 2.5
                            * c.touch_speed
                            * if dist > 3. {
                                (dist / 3.).powf(c.touch_acceleration - 1.)
                            } else {
                                1.
                            };
                        for (i, axis) in [RelativeAxisCode::REL_X, RelativeAxisCode::REL_Y]
                            .into_iter()
                            .enumerate()
                        {
                            let invert = [c.touch_invert_x, c.touch_invert_y][i];
                            let v = d[i] * gain * if invert { -1. } else { 1. } + self.remainder[i];
                            let n = v as i32;
                            self.remainder[i] = v - n as f64;
                            if n != 0 {
                                out.push(relative(axis, n));
                            }
                        }
                    }
                }
            }
            _ => {
                self.smooth = touch.map(|p| p.map(f64::from));
                self.remainder = [0.; 2];
                self.scroll_rem = [0.; 2];
            }
        }
        self.touch = touch;
        if c.gyro_enabled {
            let samples: Vec<_> = p.imu.iter().map(|s| (s.t, s.gyro)).collect();
            let [x, y] = self.motion.update(&samples, &c.motion_settings());
            if x != 0 {
                out.push(relative(RelativeAxisCode::REL_X, x));
            }
            if y != 0 {
                out.push(relative(RelativeAxisCode::REL_Y, y));
            }
        } else {
            self.motion.reset();
        }
        out
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    fn packet(buttons: &[&str], touch: Option<[u16; 2]>) -> Packet {
        Packet {
            imu: vec![],
            mag: [0; 3],
            touch,
            buttons: buttons.iter().map(|s| s.to_string()).collect(),
        }
    }
    #[test]
    fn decode_buttons_touch_and_samples() {
        let mut bytes = [0u8; 60];
        bytes[0..4].copy_from_slice(&123u32.to_le_bytes());
        bytes[10..12].copy_from_slice(&(-123i16).to_le_bytes());
        bytes[54] = 0x11;
        bytes[55] = 0x07;
        bytes[56] = 42;
        bytes[58] = 0x09;
        let p = decode(&bytes).unwrap();
        assert_eq!(p.imu.len(), 3);
        assert_eq!(p.imu[0].t, 123);
        assert_eq!(p.imu[0].gyro[0], -123);
        assert_eq!(p.touch, Some([65, 810]));
        assert!(p.buttons.contains(&"trigger".into()) && p.buttons.contains(&"click".into()));
        assert!(decode(&bytes[..59]).is_err());
    }
    #[test]
    fn shared_key_stays_held_until_last_release() {
        let mut c = Config {
            scroll: false,
            ..Config::default()
        };
        c.mappings.insert("trigger".into(), "BTN_LEFT".into());
        c.mappings.insert("click".into(), "BTN_LEFT".into());
        let mut m = Mapper::default();
        assert_eq!(m.feed(&packet(&["trigger"], None), &c).len(), 1);
        assert!(m.feed(&packet(&["trigger", "click"], None), &c).is_empty());
        assert!(m.feed(&packet(&["click"], None), &c).is_empty());
        let released = m.release();
        assert_eq!(released.len(), 1);
        assert_eq!(released[0].value(), 0);
    }
    #[test]
    fn touch_lift_and_jump_do_not_move_pointer() {
        let mut m = Mapper::default();
        let c = Config::default();
        assert!(m.feed(&packet(&[], Some([0, 0])), &c).is_empty());
        assert!(!m.feed(&packet(&[], Some([10, 0])), &c).is_empty());
        assert!(m.feed(&packet(&[], Some([500, 0])), &c).is_empty());
        assert!(m.feed(&packet(&[], None), &c).is_empty());
        assert!(m.feed(&packet(&[], Some([1, 1])), &c).is_empty());
    }
    #[test]
    fn invalid_settings_rejected() {
        let mut c = Config {
            gyro_smoothing: f64::NAN,
            ..Config::default()
        };
        assert!(c.validate().is_err());
        c = Config::default();
        c.mappings
            .insert("trigger".into(), "KEY_DOES_NOT_EXIST".into());
        assert!(c.validate().is_err());
    }
}

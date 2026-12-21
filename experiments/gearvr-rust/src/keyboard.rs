use crate::input::{parse_keys, Config, Packet, BUTTONS};
use evdev::{EventType, InputEvent};
use std::collections::{BTreeMap, BTreeSet};

#[derive(Default)]
pub struct Keyboard {
    previous: BTreeSet<String>,
    held: BTreeSet<u16>,
    toggled: BTreeSet<u16>,
    down: BTreeMap<String, u64>,
    last_tap: BTreeMap<String, u64>,
    last_repeat: BTreeMap<String, u64>,
    long_fired: BTreeSet<String>,
}
fn key(code: u16, value: i32) -> InputEvent {
    InputEvent::new(EventType::KEY.0, code, value)
}
impl Keyboard {
    pub fn release(&mut self) -> Vec<InputEvent> {
        let out = self.held.iter().map(|&k| key(k, 0)).collect();
        *self = Self::default();
        out
    }
    pub fn feed(&mut self, p: &Packet, c: &Config, now_ms: u64) -> Vec<InputEvent> {
        if !c.keyboard_enabled {
            return self.release();
        }
        let pressed: BTreeSet<_> = p.buttons.iter().cloned().collect();
        let mut wanted = BTreeSet::new();
        let mut taps = Vec::new();
        let mut out = Vec::new();
        for name in BUTTONS {
            let down = pressed.contains(name);
            let was = self.previous.contains(name);
            let mode = c
                .keyboard_behavior
                .get(name)
                .map(String::as_str)
                .unwrap_or("hold");
            let keys: Vec<u16> = c
                .keyboard_bindings
                .get(name)
                .and_then(|s| parse_keys(s).ok())
                .unwrap_or_default()
                .into_iter()
                .map(|k| k.0)
                .collect();
            if down && !was {
                self.down.insert(name.into(), now_ms);
                self.long_fired.remove(name);
                match mode {
                    "tap" => taps.push(keys.clone()),
                    "double" => {
                        if self
                            .last_tap
                            .get(name)
                            .is_some_and(|t| now_ms.saturating_sub(*t) <= 450)
                        {
                            taps.push(keys.clone());
                            self.last_tap.remove(name);
                        } else {
                            self.last_tap.insert(name.into(), now_ms);
                        }
                    }
                    "toggle" => {
                        for &k in &keys {
                            if !self.toggled.remove(&k) {
                                self.toggled.insert(k);
                            }
                        }
                    }
                    _ => (),
                }
            }
            let age = now_ms.saturating_sub(*self.down.get(name).unwrap_or(&now_ms));
            if down && mode == "long" && age >= 700 && self.long_fired.insert(name.into()) {
                taps.push(keys.clone());
            }
            if down && matches!(mode, "hold" | "repeat") {
                wanted.extend(keys.iter().copied());
                if mode == "repeat"
                    && age >= 450
                    && now_ms.saturating_sub(*self.last_repeat.get(name).unwrap_or(&0)) >= 450
                {
                    for &k in &keys {
                        if self.held.contains(&k) {
                            out.push(key(k, 2));
                        }
                    }
                    self.last_repeat.insert(name.into(), now_ms);
                }
            }
            if was && !down {
                self.down.remove(name);
                self.long_fired.remove(name);
                self.last_repeat.remove(name);
            }
        }
        wanted.extend(self.toggled.iter().copied());
        for &k in self.held.difference(&wanted) {
            out.push(key(k, 0));
        }
        for &k in wanted.difference(&self.held) {
            out.push(key(k, 1));
        }
        for keys in taps {
            let keys: Vec<_> = keys.into_iter().filter(|k| !wanted.contains(k)).collect();
            for &k in &keys {
                out.push(key(k, 1));
            }
            if !keys.is_empty() {
                out.push(InputEvent::new(0, 0, 0));
            }
            for &k in &keys {
                out.push(key(k, 0));
            }
        }
        self.held = wanted;
        self.previous = pressed;
        out
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    fn packet(down: bool) -> Packet {
        Packet {
            imu: vec![],
            mag: [0; 3],
            touch: None,
            buttons: if down { vec!["trigger".into()] } else { vec![] },
        }
    }
    #[test]
    fn held_keys_release_on_disconnect() {
        let c = Config {
            keyboard_enabled: true,
            ..Config::default()
        };
        let mut k = Keyboard::default();
        assert_eq!(k.feed(&packet(true), &c, 0)[0].value(), 1);
        assert_eq!(k.release()[0].value(), 0);
        assert!(k.release().is_empty());
    }
    #[test]
    fn long_press_fires_once() {
        let mut c = Config {
            keyboard_enabled: true,
            ..Config::default()
        };
        c.keyboard_behavior.insert("trigger".into(), "long".into());
        let mut k = Keyboard::default();
        assert!(k.feed(&packet(true), &c, 0).is_empty());
        assert!(!k.feed(&packet(true), &c, 700).is_empty());
        assert!(k.feed(&packet(true), &c, 900).is_empty());
    }
}

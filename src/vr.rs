//! Local orientation-only bridge to the optional OpenVR server driver.
use crate::input::{Config, Packet, BUTTONS};
use crate::orientation::Quaternion;
use std::net::UdpSocket;

pub const ADDRESS: &str = "127.0.0.1:29764";
pub const ACTIONS: [&str; 7] = [
    "trigger",
    "grip",
    "menu",
    "trackpad_click",
    "primary",
    "secondary",
    "none",
];
pub const DEFAULT_ACTIONS: [(&str, &str); 6] = [
    ("trigger", "trigger"),
    ("home", "menu"),
    ("back", "grip"),
    ("click", "trackpad_click"),
    ("vol_up", "primary"),
    ("vol_down", "secondary"),
];
pub const DEFAULT_LAYER_ACTIONS: [(&str, &str); 6] = [
    ("trigger", "primary"),
    ("home", "none"),
    ("back", "menu"),
    ("click", "trackpad_click"),
    ("vol_up", "grip"),
    ("vol_down", "none"),
];

#[derive(Clone, Copy, Debug, PartialEq)]
#[repr(C)]
pub struct Frame {
    pub orientation: Quaternion,
    pub touch: [f32; 2],
    pub buttons: u32,
}
pub fn frame(q: Quaternion, packet: &Packet, cfg: &Config) -> Frame {
    let layer = cfg.vr_layer_enabled && packet.buttons.contains(&cfg.vr_layer_button);
    let mut buttons = 0;
    for name in BUTTONS {
        if name == cfg.vr_recenter_button
            || (layer && name == cfg.vr_layer_button)
            || !packet.buttons.iter().any(|b| b == name)
        {
            continue;
        }
        let action = if layer {
            cfg.vr_layer_actions
                .get(name)
                .map(String::as_str)
                .unwrap_or("none")
        } else {
            DEFAULT_ACTIONS
                .iter()
                .find(|(b, _)| *b == name)
                .map_or("none", |(_, a)| *a)
        };
        if let Some(i) = ACTIONS[..6].iter().position(|a| *a == action) {
            buttons |= 1 << i;
        }
    }
    let touch = if let Some([x, y]) = packet.touch {
        buttons |= 1 << 6;
        [
            ((x as f32 / 1023.) * 2. - 1.).clamp(-1., 1.),
            (1. - (y as f32 / 1023.) * 2.).clamp(-1., 1.),
        ]
    } else {
        [0.; 2]
    };
    Frame {
        // Convert the filter's Z-up basis to OpenVR's Y-up basis.
        orientation: [q[0], q[1], q[3], -q[2]],
        touch,
        buttons,
    }
}
pub fn encode(frame: Frame) -> [u8; 48] {
    let mut bytes = [0; 48];
    bytes[..4].copy_from_slice(b"GVR1");
    bytes[4..8].copy_from_slice(&frame.buttons.to_le_bytes());
    for (i, v) in frame.orientation.into_iter().enumerate() {
        bytes[8 + i * 8..16 + i * 8].copy_from_slice(&v.to_le_bytes());
    }
    for (i, v) in frame.touch.into_iter().enumerate() {
        bytes[40 + i * 4..44 + i * 4].copy_from_slice(&v.to_le_bytes());
    }
    bytes
}
pub fn decode(bytes: &[u8]) -> Option<Frame> {
    if bytes.len() != 48 || &bytes[..4] != b"GVR1" {
        return None;
    }
    let orientation = std::array::from_fn(|i| {
        f64::from_le_bytes(bytes[8 + i * 8..16 + i * 8].try_into().unwrap())
    });
    let touch = std::array::from_fn(|i| {
        f32::from_le_bytes(bytes[40 + i * 4..44 + i * 4].try_into().unwrap())
    });
    let buttons = u32::from_le_bytes(bytes[4..8].try_into().unwrap());
    let norm: f64 = orientation.iter().map(|v| v * v).sum();
    if !(0.9..=1.1).contains(&norm)
        || touch.iter().any(|v| !v.is_finite() || v.abs() > 1.)
        || buttons & !127 != 0
    {
        return None;
    }
    Some(Frame {
        orientation,
        touch,
        buttons,
    })
}
pub struct Sender(Option<UdpSocket>);
impl Default for Sender {
    fn default() -> Self {
        let socket = UdpSocket::bind("127.0.0.1:0").ok().and_then(|s| {
            s.set_nonblocking(true).ok()?;
            s.connect(ADDRESS).ok()?;
            Some(s)
        });
        Self(socket)
    }
}
impl Sender {
    pub fn send(&self, frame: Frame) {
        if let Some(s) = &self.0 {
            let _ = s.send(&encode(frame));
        }
    }
}
#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn layer_and_wire_roundtrip() {
        let cfg = Config {
            vr_layer_enabled: true,
            ..Config::default()
        };
        let p = Packet {
            imu: vec![],
            mag: [0; 3],
            touch: Some([0, 1023]),
            buttons: vec!["home".into(), "trigger".into(), "vol_down".into()],
        };
        let f = frame([1., 0., 0., 0.], &p, &cfg);
        assert_eq!(f.buttons, (1 << 4) | 64);
        assert_eq!(f.touch, [-1., -1.]);
        assert_eq!(decode(&encode(f)), Some(f));
        let mut bad = encode(f);
        bad[8..16].copy_from_slice(&f64::NAN.to_le_bytes());
        assert!(decode(&bad).is_none());
    }
}

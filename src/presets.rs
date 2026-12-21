//! Optional one-controller layouts. Creating a preset never changes the active configuration.
use crate::input::Config;

pub const PRESETS: [&str; 3] = [
    "One hand · Mouse",
    "One hand · Presentation",
    "One hand · Media",
];

pub fn make(name: &str, mut config: Config) -> Result<Config, String> {
    let (mapping, gyro) = match name {
        "One hand · Mouse" => (
            [
                "BTN_LEFT",
                "KEY_LEFTMETA",
                "KEY_ESC",
                "BTN_RIGHT",
                "KEY_VOLUMEUP",
                "KEY_VOLUMEDOWN",
            ],
            true,
        ),
        "One hand · Presentation" => (
            [
                "KEY_RIGHT",
                "KEY_F5",
                "KEY_ESC",
                "KEY_LEFT",
                "KEY_VOLUMEUP",
                "KEY_VOLUMEDOWN",
            ],
            false,
        ),
        "One hand · Media" => (
            [
                "KEY_SPACE",
                "KEY_MUTE",
                "KEY_PREVIOUSSONG",
                "KEY_PLAYPAUSE",
                "KEY_VOLUMEUP",
                "KEY_VOLUMEDOWN",
            ],
            false,
        ),
        _ => return Err("Unknown preset".into()),
    };
    config.buttons_enabled = true;
    config.keyboard_enabled = false;
    config.gyro_clutch_enabled = false;
    config.radial_enabled = false;
    config.gestures_enabled = false;
    config.steamvr_enabled = false;
    config.gyro_enabled = gyro;
    config.touchpad = true;
    config.scroll = true;
    config.scroll_modifier = "back".into();
    // Back remains available as a normal button when not used for a touchpad slide.
    for (key, value) in crate::input::BUTTONS.into_iter().zip(mapping) {
        config.mappings.insert(key.into(), value.into());
    }
    config.gyro_mouse_buttons = if gyro {
        [
            ("trigger".into(), "BTN_LEFT".into()),
            ("click".into(), "BTN_RIGHT".into()),
        ]
        .into()
    } else {
        Default::default()
    };
    config.validate()?;
    Ok(config)
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn presets_validate_and_preserve_connection() {
        let c = Config {
            address: "2C:BA:BA:66:4B:F5".into(),
            ..Config::default()
        };
        for name in PRESETS {
            let preset = make(name, c.clone()).unwrap();
            assert_eq!(preset.address, c.address);
            assert!(preset.validate().is_ok());
        }
        assert!(make("unknown", c).is_err());
    }
}

use crate::input::Config;
use fs2::FileExt;
use std::{
    fs::{self, File, OpenOptions},
    io::{Read, Write},
    net::TcpStream,
    path::PathBuf,
    process::{Command, Stdio},
    time::Duration,
};

pub fn home() -> PathBuf {
    PathBuf::from(std::env::var_os("HOME").unwrap_or_else(|| ".".into()))
}
pub fn config_path() -> PathBuf {
    std::env::var_os("XDG_CONFIG_HOME")
        .map(PathBuf::from)
        .unwrap_or_else(|| home().join(".config"))
        .join("gearvr-rust/config.json")
}
pub fn cache_dir() -> PathBuf {
    home().join(".cache/vrcontroller")
}
pub fn recent_log() -> Result<String, String> {
    use std::io::{Seek, SeekFrom};
    let mut file = File::open(cache_dir().join("rust-daemon.log")).map_err(|e| e.to_string())?;
    let len = file.metadata().map_err(|e| e.to_string())?.len();
    file.seek(SeekFrom::Start(len.saturating_sub(64 * 1024)))
        .map_err(|e| e.to_string())?;
    let mut bytes = Vec::new();
    file.read_to_end(&mut bytes).map_err(|e| e.to_string())?;
    Ok(String::from_utf8_lossy(&bytes).into_owned())
}
pub fn load() -> Result<Config, String> {
    let path = config_path();
    let cfg = match fs::read(&path) {
        Ok(bytes) => serde_json::from_slice(&bytes).map_err(|e| e.to_string())?,
        Err(e) if e.kind() == std::io::ErrorKind::NotFound => Config::default(),
        Err(e) => return Err(e.to_string()),
    };
    cfg.validate()?;
    Ok(cfg)
}
pub fn save(cfg: &Config) -> Result<(), String> {
    cfg.validate()?;
    let path = config_path();
    fs::create_dir_all(path.parent().unwrap()).map_err(|e| e.to_string())?;
    let temp = path.with_extension(format!("{}.tmp", std::process::id()));
    let mut file = OpenOptions::new()
        .write(true)
        .create_new(true)
        .open(&temp)
        .map_err(|e| e.to_string())?;
    let result = (|| {
        serde_json::to_writer_pretty(&mut file, cfg).map_err(|e| e.to_string())?;
        file.write_all(b"\n").map_err(|e| e.to_string())?;
        fs::rename(&temp, path).map_err(|e| e.to_string())
    })();
    if result.is_err() {
        let _ = fs::remove_file(temp);
    }
    result
}
pub fn profiles() -> Result<std::collections::BTreeMap<String, Config>, String> {
    let path = config_path().with_file_name("profiles.json");
    match fs::read(path) {
        Ok(bytes) => serde_json::from_slice(&bytes).map_err(|e| e.to_string()),
        Err(e) if e.kind() == std::io::ErrorKind::NotFound => Ok(Default::default()),
        Err(e) => Err(e.to_string()),
    }
}
pub fn save_profile(name: &str, cfg: &Config) -> Result<(), String> {
    let name = name.trim();
    if name.is_empty() || name.len() > 48 {
        return Err("Profile name must be 1–48 characters".into());
    }
    cfg.validate()?;
    fs::create_dir_all(cache_dir()).map_err(|e| e.to_string())?;
    let _guard = lock("rust-profiles.lock")?;
    let mut all = profiles()?;
    all.insert(name.to_string(), cfg.clone());
    let path = config_path().with_file_name("profiles.json");
    fs::create_dir_all(path.parent().unwrap()).map_err(|e| e.to_string())?;
    let temp = path.with_extension(format!("{}.tmp", std::process::id()));
    let file = OpenOptions::new()
        .write(true)
        .create_new(true)
        .open(&temp)
        .map_err(|e| e.to_string())?;
    let result = serde_json::to_writer_pretty(file, &all)
        .map_err(|e| e.to_string())
        .and_then(|_| fs::rename(&temp, path).map_err(|e| e.to_string()));
    if result.is_err() {
        let _ = fs::remove_file(temp);
    }
    result
}
pub fn load_profile(name: &str) -> Result<Config, String> {
    let cfg = profiles()?.remove(name).ok_or("Profile not found")?;
    cfg.validate()?;
    Ok(cfg)
}
/// Save settings and ask the running Rust daemon to apply them at a packet boundary.
pub fn activate(cfg: &Config) -> Result<String, String> {
    save(cfg)?;
    match status() {
        Some(s) if s["implementation"] == "gearvr-rust" => {
            request("POST", "/reload", None)?;
            Ok("Saved. Live settings are queued for the running daemon.".into())
        }
        Some(_) => Ok("Saved. Restart the external daemon to apply.".into()),
        None => Ok("Saved. Settings will apply when the daemon starts.".into()),
    }
}
/// Read the Python application's settings without changing them.
pub fn import_legacy() -> Result<Config, String> {
    if config_path().exists() {
        return Err("Rust config already exists; import refused".into());
    }
    let mut cfg = Config::default();
    let base = std::env::var_os("XDG_CONFIG_HOME")
        .map(PathBuf::from)
        .unwrap_or_else(|| home().join(".config"));
    let pointer_path = base.join("vrcontroller/config.toml");
    if pointer_path.exists() {
        let text = fs::read_to_string(pointer_path).map_err(|e| e.to_string())?;
        let v: toml::Value = toml::from_str(&text).map_err(|e| e.to_string())?;
        let number = |section: &str, key: &str| {
            v.get(section)?
                .get(key)?
                .as_float()
                .or_else(|| v.get(section)?.get(key)?.as_integer().map(|n| n as f64))
        };
        let boolean = |section: &str, key: &str| v.get(section)?.get(key)?.as_bool();
        let string =
            |section: &str, key: &str| v.get(section)?.get(key)?.as_str().map(str::to_owned);
        for (key, dest) in [
            ("speed", &mut cfg.touch_speed),
            ("acceleration", &mut cfg.touch_acceleration),
            ("smoothing", &mut cfg.touch_smoothing),
        ] {
            if let Some(n) = number("pointer", key) {
                *dest = n;
            }
        }
        if let Some(n) = number("scroll", "speed") {
            cfg.scroll_speed = n;
        }
        for (section, key, dest) in [
            ("pointer", "invert_x", &mut cfg.touch_invert_x),
            ("pointer", "invert_y", &mut cfg.touch_invert_y),
            ("features", "touchpad", &mut cfg.touchpad),
            ("features", "buttons", &mut cfg.buttons_enabled),
            ("features", "scroll", &mut cfg.scroll),
            ("scroll", "natural", &mut cfg.scroll_natural),
        ] {
            if let Some(b) = boolean(section, key) {
                *dest = b;
            }
        }
        if let Some(s) = string("scroll", "modifier") {
            cfg.scroll_modifier = s;
        }
        for name in crate::input::BUTTONS {
            if let Some(s) = string("buttons", name) {
                cfg.mappings.insert(name.into(), s);
            }
        }
    }
    let legacy = home().join(".config/gearvr-control-center");
    let settings = legacy.join("settings.json");
    if settings.exists() {
        let v: serde_json::Value =
            serde_json::from_slice(&fs::read(settings).map_err(|e| e.to_string())?)
                .map_err(|e| e.to_string())?;
        let air = &v["air_mouse"];
        if let Some(buttons) = air["mouse_buttons"].as_object() {
            cfg.gyro_mouse_buttons = buttons
                .iter()
                .filter_map(|(name, code)| {
                    code.as_str().map(|code| (name.clone(), code.to_string()))
                })
                .collect();
        }
        let keyboard = &v["keyboard"];
        if let Some(b) = keyboard["enabled"].as_bool() {
            cfg.keyboard_enabled = b;
        }
        for name in crate::input::BUTTONS {
            let binding = &keyboard["bindings"][name];
            let keys = binding.as_str().map(str::to_owned).or_else(|| {
                binding.as_array().map(|a| {
                    a.iter()
                        .filter_map(|k| k.as_str())
                        .collect::<Vec<_>>()
                        .join("+")
                })
            });
            if let Some(keys) = keys {
                cfg.keyboard_bindings.insert(
                    name.into(),
                    if keys.is_empty() { "none".into() } else { keys },
                );
            }
            if let Some(mode) = keyboard["behavior"][name].as_str() {
                cfg.keyboard_behavior.insert(name.into(), mode.into());
            }
        }
        if let Some(b) = air["enabled"].as_bool() {
            cfg.gyro_enabled = b;
        }
        for (key, dest) in [
            ("sensitivity", &mut cfg.gyro_sensitivity),
            ("x_sensitivity", &mut cfg.gyro_x_sensitivity),
            ("y_sensitivity", &mut cfg.gyro_y_sensitivity),
            ("smoothing", &mut cfg.gyro_smoothing),
            ("deadzone", &mut cfg.gyro_deadzone),
            ("response_curve", &mut cfg.gyro_curve),
            ("max_speed", &mut cfg.gyro_max_speed),
        ] {
            if let Some(n) = air[key].as_f64() {
                *dest = n;
            }
        }
        for (i, key) in ["horizontal_axis", "vertical_axis"].into_iter().enumerate() {
            if let Some(n) = air[key]
                .as_str()
                .and_then(|s| ["x", "y", "z"].iter().position(|a| *a == s))
            {
                cfg.gyro_axes[i] = n;
            }
        }
        for (i, key) in ["invert_x", "invert_y"].into_iter().enumerate() {
            if let Some(b) = air[key].as_bool() {
                cfg.gyro_invert[i] = b;
            }
        }
    }
    let calibration = legacy.join("calibration.json");
    if calibration.exists() {
        let v: serde_json::Value =
            serde_json::from_slice(&fs::read(calibration).map_err(|e| e.to_string())?)
                .map_err(|e| e.to_string())?;
        for (i, axis) in ["x", "y", "z"].into_iter().enumerate() {
            if let Some(n) = v["gyroscope_offset"][axis].as_f64() {
                cfg.gyro_bias[i] = n;
            }
        }
    }
    cfg.validate()?;
    Ok(cfg)
}
pub fn lock(name: &str) -> Result<File, String> {
    fs::create_dir_all(cache_dir()).map_err(|e| e.to_string())?;
    let file = OpenOptions::new()
        .read(true)
        .write(true)
        .create(true)
        .truncate(false)
        .open(cache_dir().join(name))
        .map_err(|e| e.to_string())?;
    file.try_lock_exclusive()
        .map_err(|e| format!("cannot lock {name}: {e}"))?;
    Ok(file)
}
pub fn status() -> Option<serde_json::Value> {
    request("GET", "/status", None)
        .ok()
        .and_then(|s| serde_json::from_str(&s).ok())
}
pub fn request(method: &str, path: &str, body: Option<&str>) -> Result<String, String> {
    let mut stream = TcpStream::connect_timeout(
        &"127.0.0.1:8765".parse().unwrap(),
        Duration::from_millis(400),
    )
    .map_err(|e| e.to_string())?;
    stream
        .set_read_timeout(Some(Duration::from_secs(2)))
        .map_err(|e| e.to_string())?;
    stream
        .set_write_timeout(Some(Duration::from_secs(2)))
        .map_err(|e| e.to_string())?;
    let body = body.unwrap_or("");
    write!(stream, "{method} {path} HTTP/1.1\r\nHost: 127.0.0.1:8765\r\nContent-Type: application/json\r\nContent-Length: {}\r\nConnection: close\r\n\r\n{body}", body.len()).map_err(|e| e.to_string())?;
    let mut response = String::new();
    stream
        .read_to_string(&mut response)
        .map_err(|e| e.to_string())?;
    let (header, body) = response
        .split_once("\r\n\r\n")
        .ok_or("invalid HTTP response")?;
    if !header.starts_with("HTTP/1.1 200") {
        return Err(body.to_string());
    }
    Ok(body.to_string())
}
fn start_time(pid: u32) -> Option<String> {
    let stat = fs::read_to_string(format!("/proc/{pid}/stat")).ok()?;
    let fields: Vec<_> = stat.rsplit_once(") ")?.1.split_whitespace().collect();
    if fields.first() == Some(&"Z") {
        return None;
    }
    fields.get(19).map(|s| (*s).to_owned())
}
pub fn owned_pid() -> Option<u32> {
    let record = fs::read_to_string(cache_dir().join("rust-owner")).ok()?;
    let (pid, start) = record.trim().split_once(' ')?;
    let pid: u32 = pid.parse().ok()?;
    (start_time(pid).as_deref() == Some(start)).then_some(pid)
}
pub fn control(action: &str) -> Result<String, String> {
    let _guard = lock("rust-control.lock")?;
    let stop = || -> Result<(), String> {
        let pid = owned_pid().ok_or("Daemon is external or stopped; refusing to stop it")?;
        if unsafe { libc::kill(pid as i32, libc::SIGTERM) } != 0 {
            return Err(std::io::Error::last_os_error().to_string());
        }
        for _ in 0..100 {
            if owned_pid().is_none() {
                return Ok(());
            }
            std::thread::sleep(Duration::from_millis(100));
        }
        Err("Daemon did not stop within 10 seconds".into())
    };
    if action == "stop" {
        stop()?;
        return Ok("Daemon stopped".into());
    }
    if action == "restart" {
        stop()?;
    }
    if action != "start" && action != "restart" {
        return Err("Unknown action".into());
    }
    if owned_pid().is_some() || status().is_some() {
        return Err("A daemon is already running".into());
    }
    let instance = lock("daemon.lock").map_err(|_| "An external daemon holds the instance lock")?;
    drop(instance);
    fs::create_dir_all(cache_dir()).map_err(|e| e.to_string())?;
    let exe = std::env::current_exe().map_err(|e| e.to_string())?;
    let daemon = exe.with_file_name("gearvr-daemon");
    let log = OpenOptions::new()
        .create(true)
        .append(true)
        .open(cache_dir().join("rust-daemon.log"))
        .map_err(|e| e.to_string())?;
    let mut cmd = Command::new(daemon);
    cmd.stdin(Stdio::null())
        .stdout(log.try_clone().map_err(|e| e.to_string())?)
        .stderr(log);
    use std::os::unix::process::CommandExt;
    unsafe {
        cmd.pre_exec(|| {
            if libc::setsid() < 0 {
                return Err(std::io::Error::last_os_error());
            }
            Ok(())
        });
    }
    let mut child = cmd.spawn().map_err(|e| e.to_string())?;
    let pid = child.id();
    let start = start_time(pid).ok_or("Daemon exited before ownership could be recorded")?;
    fs::write(cache_dir().join("rust-owner"), format!("{pid} {start}\n"))
        .map_err(|e| e.to_string())?;
    for _ in 0..50 {
        if let Some(exit) = child.try_wait().map_err(|e| e.to_string())? {
            return Err(format!("Daemon exited with {exit}; see rust-daemon.log"));
        }
        if status().is_some() {
            std::thread::spawn(move || {
                let _ = child.wait();
            });
            return Ok("Daemon started".into());
        }
        std::thread::sleep(Duration::from_millis(100));
    }
    std::thread::spawn(move || {
        let _ = child.wait();
    });
    Err("Daemon startup timed out; inspect rust-daemon.log".into())
}

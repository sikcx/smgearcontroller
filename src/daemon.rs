use axum::{
    extract::State,
    http::StatusCode,
    routing::{get, post},
    Json, Router,
};
use bluer::{gatt::remote::Characteristic, AdapterEvent};
use evdev::{uinput::VirtualDevice, AttributeSet, KeyCode, RelativeAxisCode};
use futures_util::{pin_mut, StreamExt};
use gearvr_motion::{
    diagnostics, game_profiles,
    input::{decode, Config, Mapper, Packet, BUTTONS},
    keyboard::Keyboard,
    orientation::Orientation,
    runtime,
    timing::Timing,
    vr,
};
use serde_json::{json, Value};
use std::{
    collections::{HashSet, VecDeque},
    error::Error,
    sync::{
        atomic::{AtomicBool, Ordering},
        Arc, Mutex, OnceLock,
    },
    time::Duration,
};
use tokio::{
    sync::watch,
    time::{timeout, Instant},
};

type Shared = Arc<Mutex<Value>>;
type AnyError = Box<dyn Error + Send + Sync>;
const DATA: &str = "c8c51726-81bc-483b-a052-f7a14ea3d281";
const COMMAND: &str = "c8c51726-81bc-483b-a052-f7a14ea3d282";

#[derive(Default)]
struct Recorder {
    active: bool,
    packets: VecDeque<Packet>,
}
fn recorder() -> &'static Mutex<Recorder> {
    static RECORDER: OnceLock<Mutex<Recorder>> = OnceLock::new();
    RECORDER.get_or_init(Default::default)
}
fn timing() -> &'static Mutex<Timing> {
    static TIMING: OnceLock<Mutex<Timing>> = OnceLock::new();
    TIMING.get_or_init(Default::default)
}
fn orientation() -> &'static Mutex<Orientation> {
    static ORIENTATION: OnceLock<Mutex<Orientation>> = OnceLock::new();
    ORIENTATION.get_or_init(Default::default)
}
fn reload_flag() -> &'static AtomicBool {
    static RELOAD: AtomicBool = AtomicBool::new(false);
    &RELOAD
}
async fn reload(State(state): State<Shared>) -> Result<Json<Value>, (StatusCode, String)> {
    let cfg = runtime::load().map_err(|e| (StatusCode::BAD_REQUEST, e))?;
    if state.lock().unwrap()["configured_address"].as_str() != Some(cfg.address.as_str()) {
        return Err((
            StatusCode::CONFLICT,
            "Controller address changed. Restart the daemon to reconnect.".into(),
        ));
    }
    reload_flag().store(true, Ordering::Release);
    Ok(Json(
        json!({"ok":true,"message":"Settings queued for live application"}),
    ))
}
async fn recenter() -> Json<Value> {
    orientation().lock().unwrap().recenter();
    Json(json!({"ok":true}))
}
async fn recording() -> Json<Value> {
    let r = recorder().lock().unwrap();
    Json(json!({"active":r.active,"limit":600,"packets":r.packets}))
}
async fn record_start() -> Json<Value> {
    let mut r = recorder().lock().unwrap();
    r.packets.clear();
    r.active = true;
    Json(json!({"active":true}))
}
async fn record_stop() -> Json<Value> {
    recorder().lock().unwrap().active = false;
    Json(json!({"active":false}))
}
async fn replay() -> Result<Json<Value>, (StatusCode, String)> {
    let cfg = runtime::load().map_err(|e| (StatusCode::BAD_REQUEST, e))?;
    let packets = {
        let r = recorder().lock().unwrap();
        if r.active {
            return Err((StatusCode::CONFLICT, "Stop recording before replay".into()));
        }
        r.packets.clone()
    };
    let result = replay_packets(&packets, &cfg);
    Ok(Json(result))
}
fn replay_packets(packets: &VecDeque<Packet>, cfg: &Config) -> Value {
    let mut mapper = Mapper::default();
    let mut keyboard = Keyboard::default();
    let mut events = 0;
    let mut movement = [0i64; 2];
    let mut last = None;
    let mut elapsed = 0u64;
    for packet in packets {
        let tick = packet.imu.last().map(|s| s.t).unwrap_or(0);
        if let Some(previous) = last {
            let dt = tick.wrapping_sub(previous);
            if dt < 1_000_000 {
                elapsed += dt as u64;
            }
        }
        last = Some(tick);
        let output = mapper.feed(packet, cfg);
        events += output.len();
        for event in output {
            if event.event_type() == evdev::EventType::RELATIVE {
                if event.code() == RelativeAxisCode::REL_X.0 {
                    movement[0] += event.value() as i64;
                }
                if event.code() == RelativeAxisCode::REL_Y.0 {
                    movement[1] += event.value() as i64;
                }
            }
        }
        if cfg.keyboard_enabled {
            events += keyboard.feed(packet, cfg, elapsed / 1000).len();
        }
    }
    events += mapper.release().len() + keyboard.release().len();
    json!({"packets":packets.len(),"events":events,"pointer_delta":movement,"duration_ms":elapsed/1000,
        "mode":"simulation only"})
}

async fn status(State(state): State<Shared>) -> Json<Value> {
    let mut snapshot = state.lock().unwrap().clone();
    snapshot["timing"] = json!(timing().lock().unwrap().summary());
    Json(snapshot)
}
async fn settings() -> Result<Json<gearvr_motion::input::Config>, (StatusCode, String)> {
    runtime::load()
        .map(Json)
        .map_err(|e| (StatusCode::INTERNAL_SERVER_ERROR, e))
}
async fn save(
    Json(cfg): Json<gearvr_motion::input::Config>,
) -> Result<Json<Value>, (StatusCode, String)> {
    runtime::save(&cfg)
        .map(|_| {
            Json(json!({"ok":true,"message":"Saved. Restart the daemon to apply input settings."}))
        })
        .map_err(|e| (StatusCode::BAD_REQUEST, e))
}
fn state(shared: &Shared, name: &str, error: Option<String>) {
    let mut s = shared.lock().unwrap();
    if s["state"] != name || s["error"].as_str() != error.as_deref() {
        eprintln!(
            "[{}] {name}{}",
            std::time::SystemTime::now()
                .duration_since(std::time::UNIX_EPOCH)
                .unwrap_or_default()
                .as_secs(),
            error.as_ref().map(|e| format!(": {e}")).unwrap_or_default()
        );
    }
    s["state"] = json!(name);
    s["error"] = json!(error);
}
fn virtual_device(cfg: &gearvr_motion::input::Config) -> Result<VirtualDevice, AnyError> {
    let mut keys = AttributeSet::<KeyCode>::new();
    for code in [KeyCode::BTN_LEFT, KeyCode::BTN_RIGHT, KeyCode::BTN_MIDDLE] {
        keys.insert(code);
    }
    for name in BUTTONS {
        if let Some(mapping) = cfg.mappings.get(name) {
            for key in mapping
                .split('+')
                .filter_map(|s| s.trim().parse::<KeyCode>().ok())
            {
                keys.insert(key);
            }
        }
    }
    for action in cfg
        .radial_actions
        .iter()
        .chain(cfg.gesture_actions.values())
    {
        for key in gearvr_motion::input::parse_keys(action)? {
            keys.insert(key);
        }
    }
    let axes = AttributeSet::from_iter([
        RelativeAxisCode::REL_X,
        RelativeAxisCode::REL_Y,
        RelativeAxisCode::REL_WHEEL,
        RelativeAxisCode::REL_HWHEEL,
        RelativeAxisCode::REL_WHEEL_HI_RES,
        RelativeAxisCode::REL_HWHEEL_HI_RES,
    ]);
    Ok(VirtualDevice::builder()?
        .name("Gear VR Controller (Rust)")
        .with_keys(&keys)?
        .with_relative_axes(&axes)?
        .build()?)
}
fn keyboard_device(cfg: &gearvr_motion::input::Config) -> Result<VirtualDevice, AnyError> {
    let mut keys = AttributeSet::<KeyCode>::new();
    for binding in cfg.keyboard_bindings.values() {
        for key in gearvr_motion::input::parse_keys(binding)? {
            keys.insert(key);
        }
    }
    Ok(VirtualDevice::builder()?
        .name("Gear VR Keyboard (Rust)")
        .with_keys(&keys)?
        .build()?)
}
fn apply_config(
    next: Config,
    cfg: &mut Config,
    mapper: &mut Mapper,
    output: &mut VirtualDevice,
    keyboard: &mut Option<(Keyboard, VirtualDevice)>,
) -> Result<(), AnyError> {
    // Create replacements first, so a failed uinput setup leaves the current layout intact.
    let next_output = virtual_device(&next)?;
    let next_keyboard = if next.keyboard_enabled {
        Some((Keyboard::default(), keyboard_device(&next)?))
    } else {
        None
    };
    let releases = mapper.release();
    if !releases.is_empty() {
        output.emit(&releases)?;
    }
    if let Some((keys, device)) = keyboard {
        let releases = keys.release();
        if !releases.is_empty() {
            device.emit(&releases)?;
        }
    }
    *output = next_output;
    *keyboard = next_keyboard;
    *cfg = next;
    Ok(())
}
async fn find_device(adapter: &bluer::Adapter, address: &str) -> Result<bluer::Device, AnyError> {
    let target = if address.is_empty() {
        None
    } else {
        Some(address.parse::<bluer::Address>()?)
    };

    // Reuse an already-connected controller, but do not treat a cached BlueZ
    // device object as proof that an asleep controller is currently advertising.
    let known = adapter.device_addresses().await?;
    if let Some(target) = target {
        let device = adapter.device(target)?;
        if device.is_connected().await? {
            return Ok(device);
        }
    } else {
        for address in &known {
            let device = adapter.device(*address)?;
            if device.is_connected().await?
                && device.name().await?.unwrap_or_default().to_lowercase().contains("gear vr")
            {
                return Ok(device);
            }
        }
    }

    // BlueR includes cached devices in the initial event batch, even when they
    // are out of range. Ignore that batch for known devices and wait for a new
    // advertisement/property update before attempting a connection.
    let mut initial_devices: HashSet<_> = known.into_iter().collect();
    let events = adapter.discover_devices_with_changes().await?;
    pin_mut!(events);
    while let Some(event) = events.next().await {
        if let AdapterEvent::DeviceAdded(found) = event {
            if target.is_some_and(|target| target != found) {
                continue;
            }
            if initial_devices.remove(&found) {
                continue;
            }
            let device = adapter.device(found)?;
            if device.is_connected().await? {
                return Ok(device);
            }
            if device.rssi().await?.is_none() {
                continue;
            }
            if target.is_some()
                || device.name().await?.unwrap_or_default().to_lowercase().contains("gear vr")
            {
                return Ok(device);
            }
        }
    }
    Err("controller was not seen advertising during discovery".into())
}
async fn characteristic(device: &bluer::Device, uuid: &str) -> Result<Characteristic, AnyError> {
    for service in device.services().await? {
        for characteristic in service.characteristics().await? {
            if characteristic.uuid().await?.to_string() == uuid {
                return Ok(characteristic);
            }
        }
    }
    Err(format!("characteristic {uuid} not found").into())
}
struct Processing<'a> {
    started: Instant,
    shared: &'a Shared,
    sender: vr::Sender,
    recenter_down: bool,
}
fn process(
    packet: Packet,
    cfg: &gearvr_motion::input::Config,
    mapper: &mut Mapper,
    output: &mut VirtualDevice,
    keyboard: &mut Option<(Keyboard, VirtualDevice)>,
    context: &mut Processing<'_>,
) -> Result<(), AnyError> {
    timing()
        .lock()
        .unwrap()
        .record(context.started.elapsed().as_micros() as u64);
    let q = {
        let mut o = orientation().lock().unwrap();
        let down = cfg.steamvr_enabled && packet.buttons.contains(&cfg.vr_recenter_button);
        if down && !context.recenter_down {
            o.recenter();
        }
        context.recenter_down = down;
        o.feed(&packet.imu, cfg.gyro_bias);
        o.quaternion()
    };
    if cfg.steamvr_enabled {
        context.sender.send(vr::frame(q, &packet, cfg));
    }
    let events = if cfg.steamvr_enabled {
        Vec::new()
    } else {
        mapper.feed(&packet, cfg)
    };
    if !events.is_empty() {
        output.emit(&events)?;
    }
    if let Some((keys, device)) = keyboard.as_mut().filter(|_| !cfg.steamvr_enabled) {
        let mut keyboard_packet = packet.clone();
        keyboard_packet.buttons.retain(|name| !cfg.consumes(name));
        let events = keys.feed(
            &keyboard_packet,
            cfg,
            context.started.elapsed().as_millis() as u64,
        );
        if !events.is_empty() {
            device.emit(&events)?;
        }
    }
    let mut s = context.shared.lock().unwrap();
    s["orientation"] = json!(q);
    s["steamvr_enabled"] = json!(cfg.steamvr_enabled);
    let (active, selected) = mapper.radial_status();
    s["radial"] = json!({"active":active,"selected":selected});
    s["clutch_active"] = json!(mapper.clutch_active());
    {
        let mut r = recorder().lock().unwrap();
        if r.active {
            if r.packets.len() == 600 {
                r.packets.pop_front();
            }
            r.packets.push_back(packet.clone());
        }
    }
    diagnostics::record(&mut s["diagnostics"], &packet);
    s["packet"] = json!(packet);
    s["packets"] = json!(s["packets"].as_u64().unwrap_or(0) + 1);
    Ok(())
}
async fn stream(
    device: &bluer::Device,
    cfg: &mut Config,
    mapper: &mut Mapper,
    output: &mut VirtualDevice,
    keyboard: &mut Option<(Keyboard, VirtualDevice)>,
    shared: &Shared,
) -> Result<(), AnyError> {
    let mut base = cfg.clone();
    let mut active_game: Option<(String, String)> = None;
    let mut game_check = Instant::now();
    let data = characteristic(device, DATA).await?;
    let command = characteristic(device, COMMAND).await?;
    let battery = timeout(Duration::from_secs(3), async {
        characteristic(device, "00002a19-0000-1000-8000-00805f9b34fb")
            .await?
            .read()
            .await
            .map_err(Into::<AnyError>::into)
    })
    .await;
    if let Ok(Ok(value)) = battery {
        if let Some(percent) = value.first() {
            shared.lock().unwrap()["battery"] = json!(percent);
        }
    }
    let notifications = data.notify().await?;
    pin_mut!(notifications);
    command.write(&[0x08, 0x00]).await?;
    timeout(Duration::from_secs(3), async {
        while let Some(bytes) = notifications.next().await {
            if bytes == [0x08, 0x00] {
                return Ok(());
            }
        }
        Err("notification stream ended before VR acknowledgement")
    })
    .await??;
    command.write(&[0x01, 0x00]).await?;
    state(shared, "connected", None);
    let mut keepalive = tokio::time::interval_at(
        Instant::now() + Duration::from_secs(1),
        Duration::from_secs(1),
    );
    let mut last = Instant::now();
    let mut context = Processing {
        started: Instant::now(),
        shared,
        sender: vr::Sender::default(),
        recenter_down: false,
    };
    loop {
        tokio::select! {
            value = notifications.next() => match value {
                Some(bytes) => if let Ok(packet) = decode(&bytes) {
                    last = Instant::now();
                    if reload_flag().swap(false, Ordering::AcqRel) {
                        match runtime::load().map_err(Into::<AnyError>::into).and_then(|next| {
                            if next.address != base.address { return Err("address change requires restart".into()); }
                            let new_base = next.clone();
                            apply_config(next, cfg, mapper, output, keyboard)?;
                            Ok(new_base)
                        }) {
                            Ok(next) => {
                                base = next;
                                active_game = None;
                                shared.lock().unwrap()["config_error"] = Value::Null;
                                shared.lock().unwrap()["active_game"] = Value::Null;
                            }
                            Err(e) => {
                                eprintln!("Live settings failed: {e}");
                                shared.lock().unwrap()["config_error"] = json!(e.to_string());
                            }
                        }
                    }
                    process(packet, cfg, mapper, output, keyboard, &mut context)?;
                },
                None => return Err("notification stream ended".into()),
            },
            _ = keepalive.tick() => {
                if last.elapsed() > Duration::from_secs(8) { return Err("telemetry stalled".into()); }
                command.write(&[0x04, 0x00]).await?;
                if !base.game_profiles.is_empty() && game_check.elapsed() >= Duration::from_secs(2) {
                    game_check = Instant::now();
                    let names = game_profiles::processes();
                    let selected = game_profiles::select(&base.game_profiles, &names)
                        .map(|(game, profile)| (game.to_owned(), profile.to_owned()));
                    if selected != active_game {
                        let next = if let Some((_, profile)) = &selected {
                            runtime::load_profile(profile).map(|mut c| {
                                c.address = base.address.clone();
                                c.game_profiles = base.game_profiles.clone();
                                c
                            })
                        } else { Ok(base.clone()) };
                        match next.map_err(Into::<AnyError>::into).and_then(|c| apply_config(c, cfg, mapper, output, keyboard)) {
                            Ok(()) => {
                                active_game = selected;
                                shared.lock().unwrap()["active_game"] = json!(active_game);
                                shared.lock().unwrap()["config_error"] = Value::Null;
                            }
                            Err(e) => {
                                eprintln!("Game profile failed: {e}");
                                shared.lock().unwrap()["config_error"] = json!(e.to_string());
                            }
                        }
                    }
                }
            }
        }
    }
}
async fn run(shared: Shared, mut shutdown: watch::Receiver<bool>) -> Result<(), AnyError> {
    let mut cfg = runtime::load()?;
    shared.lock().unwrap()["configured_address"] = json!(cfg.address);
    let mut output = virtual_device(&cfg)?;
    let mut keyboard = if cfg.keyboard_enabled {
        Some((Keyboard::default(), keyboard_device(&cfg)?))
    } else {
        None
    };
    let mut mapper = Mapper::default();
    loop {
        if *shutdown.borrow() {
            break;
        }
        if reload_flag().swap(false, Ordering::AcqRel) {
            if let Ok(next) = runtime::load() {
                if next.address == cfg.address {
                    if let Err(e) =
                        apply_config(next, &mut cfg, &mut mapper, &mut output, &mut keyboard)
                    {
                        shared.lock().unwrap()["config_error"] = json!(e.to_string());
                    }
                }
            }
        }
        state(&shared, "scanning", None);
        let found = tokio::select! {
            _ = shutdown.changed() => break,
            result = timeout(Duration::from_secs(30), async {
                let session = bluer::Session::new().await?;
                let adapter = session.default_adapter().await?;
                find_device(&adapter, &cfg.address).await
            }) => result,
        };
        let device = match found {
            Ok(Ok(d)) => d,
            other => {
                state(
                    &shared,
                    "disconnected",
                    Some(format!(
                        "Device discovery failed: {}",
                        match other {
                            Ok(Err(e)) => e.to_string(),
                            _ => "timeout".into(),
                        }
                    )),
                );
                tokio::select! { _ = shutdown.changed() => break, _ = tokio::time::sleep(Duration::from_secs(2)) => () }
                continue;
            }
        };
        state(&shared, "connecting", None);
        let was_connected = device.is_connected().await.unwrap_or(false);
        if was_connected {
            eprintln!("[BLE] Reusing existing BlueZ connection to {}", device.address());
        } else {
            eprintln!("[BLE] Connecting to advertised controller {}", device.address());
        }
        let connected = if was_connected {
            Ok(())
        } else {
            match timeout(Duration::from_secs(20), device.connect()).await {
                Ok(r) => r.map_err(|e| e.to_string()),
                Err(_) => Err("connection timed out".into()),
            }
        };
        if let Err(error) = connected {
            state(&shared, "disconnected", Some(error));
        } else {
            shared.lock().unwrap()["address"] = json!(device.address().to_string());
            let result = tokio::select! {
                _ = shutdown.changed() => Ok(()),
                r = stream(&device, &mut cfg, &mut mapper, &mut output, &mut keyboard, &shared) => r,
            };
            let releases = mapper.release();
            if !releases.is_empty() {
                let _ = output.emit(&releases);
            }
            if let Some((keys, device)) = &mut keyboard {
                let releases = keys.release();
                if !releases.is_empty() {
                    let _ = device.emit(&releases);
                }
            }
            // The daemon owns the controller session after adopting it, including
            // links that were already connected through BlueZ. Always close a
            // failed/finished GATT session so the next retry starts cleanly.
            if let Err(error) = device.disconnect().await {
                eprintln!("[BLE] Disconnect cleanup for {}: {error}", device.address());
            }
            if !shared.lock().unwrap()["active_game"].is_null() {
                match runtime::load()
                    .map_err(Into::<AnyError>::into)
                    .and_then(|base| {
                        if base.address != cfg.address {
                            return Err("address change requires restart".into());
                        }
                        apply_config(base, &mut cfg, &mut mapper, &mut output, &mut keyboard)
                    }) {
                    Ok(()) => (),
                    Err(e) => eprintln!("Could not restore base profile: {e}"),
                }
            }
            state(&shared, "disconnected", result.err().map(|e| e.to_string()));
            timing().lock().unwrap().reset();
            orientation().lock().unwrap().reset();
            let mut s = shared.lock().unwrap();
            diagnostics::disconnect(&mut s["diagnostics"]);
            s["packet"] = Value::Null;
            s["radial"] = json!({"active":false,"selected":null});
            s["clutch_active"] = json!(false);
            s["orientation"] = json!([1., 0., 0., 0.]);
            s["active_game"] = Value::Null;
        }
        tokio::select! { _ = shutdown.changed() => break, _ = tokio::time::sleep(Duration::from_secs(2)) => () }
    }
    Ok(())
}
#[tokio::main]
async fn main() -> Result<(), AnyError> {
    let _lock = runtime::lock("daemon.lock")?;
    let shared = Arc::new(Mutex::new(
        json!({"state":"starting","packets":0,"packet":null,
        "error":null,"address":null,"implementation":"gearvr-rust","pid":std::process::id(),
        "service":std::env::var_os("INVOCATION_ID").is_some(),"diagnostics":diagnostics::initial()}),
    ));
    let app = Router::new()
        .route("/status", get(status))
        .route("/desktop-status", get(status))
        .route("/recorder", get(recording))
        .route("/recorder/start", post(record_start))
        .route("/recorder/stop", post(record_stop))
        .route("/recorder/replay", post(replay))
        .route("/settings", get(settings).post(save))
        .route("/reload", post(reload))
        .route("/orientation/recenter", post(recenter))
        .with_state(shared.clone());
    let listener = tokio::net::TcpListener::bind("127.0.0.1:8765").await?;
    let (stop, rx) = watch::channel(false);
    let mut server_stop = rx.clone();
    let server = tokio::spawn(async move {
        axum::serve(listener, app)
            .with_graceful_shutdown(async move {
                let _ = server_stop.changed().await;
            })
            .await
    });
    tokio::spawn(async move {
        let mut term =
            tokio::signal::unix::signal(tokio::signal::unix::SignalKind::terminate()).unwrap();
        tokio::select! { _ = tokio::signal::ctrl_c() => (), _ = term.recv() => () }
        let _ = stop.send(true);
    });
    let result = run(shared, rx).await;
    server.abort();
    result
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn replay_is_simulated_and_releases_held_buttons() {
        let packets = VecDeque::from([Packet {
            imu: vec![],
            mag: [0; 3],
            touch: None,
            buttons: vec!["trigger".into()],
        }]);
        let result = replay_packets(&packets, &Config::default());
        assert_eq!(result["mode"], "simulation only");
        assert_eq!(result["events"], 2);
        assert_eq!(result["pointer_delta"], json!([0, 0]));
    }
}

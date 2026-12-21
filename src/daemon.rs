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
    diagnostics,
    input::{decode, Mapper, Packet, BUTTONS},
    keyboard::Keyboard,
    runtime,
    timing::Timing,
};
use serde_json::{json, Value};
use std::{
    collections::VecDeque,
    error::Error,
    sync::{Arc, Mutex, OnceLock},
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
async fn find_device(adapter: &bluer::Adapter, address: &str) -> Result<bluer::Device, AnyError> {
    if !address.is_empty() {
        let addr: bluer::Address = address.parse()?;
        return Ok(adapter.device(addr)?);
    }
    let events = adapter.discover_devices().await?;
    pin_mut!(events);
    while let Some(event) = events.next().await {
        if let AdapterEvent::DeviceAdded(address) = event {
            let device = adapter.device(address)?;
            if device
                .name()
                .await?
                .unwrap_or_default()
                .to_lowercase()
                .contains("gear vr")
            {
                return Ok(device);
            }
        }
    }
    Err("discovery ended".into())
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
fn process(
    packet: Packet,
    cfg: &gearvr_motion::input::Config,
    mapper: &mut Mapper,
    output: &mut VirtualDevice,
    keyboard: &mut Option<(Keyboard, VirtualDevice)>,
    started: Instant,
    shared: &Shared,
) -> Result<(), AnyError> {
    timing()
        .lock()
        .unwrap()
        .record(started.elapsed().as_micros() as u64);
    let events = mapper.feed(&packet, cfg);
    if !events.is_empty() {
        output.emit(&events)?;
    }
    if let Some((keys, device)) = keyboard {
        let events = keys.feed(&packet, cfg, started.elapsed().as_millis() as u64);
        if !events.is_empty() {
            device.emit(&events)?;
        }
    }
    let mut s = shared.lock().unwrap();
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
    cfg: &gearvr_motion::input::Config,
    mapper: &mut Mapper,
    output: &mut VirtualDevice,
    keyboard: &mut Option<(Keyboard, VirtualDevice)>,
    shared: &Shared,
) -> Result<(), AnyError> {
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
    let started = Instant::now();
    loop {
        tokio::select! {
            value = notifications.next() => match value {
                Some(bytes) => if let Ok(packet) = decode(&bytes) {
                    last = Instant::now();
                    process(packet, cfg, mapper, output, keyboard, started, shared)?;
                },
                None => return Err("notification stream ended".into()),
            },
            _ = keepalive.tick() => {
                if last.elapsed() > Duration::from_secs(8) { return Err("telemetry stalled".into()); }
                command.write(&[0x04, 0x00]).await?;
            }
        }
    }
}
async fn run(shared: Shared, mut shutdown: watch::Receiver<bool>) -> Result<(), AnyError> {
    let cfg = runtime::load()?;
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
        let was_connected = device.is_connected().await.unwrap_or(false);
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
                r = stream(&device, &cfg, &mut mapper, &mut output, &mut keyboard, &shared) => r,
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
            if !was_connected {
                let _ = device.disconnect().await;
            }
            state(&shared, "disconnected", result.err().map(|e| e.to_string()));
            timing().lock().unwrap().reset();
            let mut s = shared.lock().unwrap();
            diagnostics::disconnect(&mut s["diagnostics"]);
            s["packet"] = Value::Null;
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
        .route("/settings", get(settings).post(save))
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

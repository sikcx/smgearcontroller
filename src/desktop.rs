use gearvr_motion::{
    diagnostics,
    input::{Config, BUTTONS},
    presets, runtime, Motion, Settings,
};
use gtk::prelude::*;
use gtk4 as gtk;
use serde_json::Value;
use std::{
    cell::RefCell,
    rc::Rc,
    sync::{
        atomic::{AtomicBool, Ordering},
        mpsc, Arc,
    },
    time::Duration,
};

type Draft = Rc<RefCell<Value>>;
fn column() -> gtk::Box {
    gtk::Box::new(gtk::Orientation::Vertical, 10)
}
fn label(text: &str) -> gtk::Label {
    let l = gtk::Label::new(Some(text));
    l.set_xalign(0.);
    l.set_wrap(true);
    l
}
fn row(page: &gtk::Box, title: &str, widget: &impl IsA<gtk::Widget>) {
    let line = gtk::Box::new(gtk::Orientation::Horizontal, 12);
    line.add_css_class("card");
    let name = label(title);
    name.set_hexpand(true);
    line.append(&name);
    line.append(widget);
    page.append(&line);
}
fn number(
    page: &gtk::Box,
    draft: &Draft,
    key: &'static str,
    title: &str,
    min: f64,
    max: f64,
    step: f64,
) {
    let w = gtk::SpinButton::with_range(min, max, step);
    w.set_digits(if step < 1. { 2 } else { 0 });
    w.set_value(draft.borrow()[key].as_f64().unwrap_or(min));
    let d = draft.clone();
    w.connect_value_changed(move |w| {
        d.borrow_mut()[key] = serde_json::json!(w.value());
    });
    row(page, title, &w);
}
fn toggle(page: &gtk::Box, draft: &Draft, key: &'static str, title: &str) {
    let w = gtk::CheckButton::new();
    w.set_active(draft.borrow()[key].as_bool().unwrap_or(false));
    let d = draft.clone();
    w.connect_toggled(move |w| {
        d.borrow_mut()[key] = serde_json::json!(w.is_active());
    });
    row(page, title, &w);
}
fn entry(page: &gtk::Box, draft: &Draft, key: &'static str, title: &str) {
    let w = gtk::Entry::new();
    w.set_text(draft.borrow()[key].as_str().unwrap_or(""));
    let d = draft.clone();
    w.connect_changed(move |w| {
        d.borrow_mut()[key] = serde_json::json!(w.text().as_str());
    });
    row(page, title, &w);
}
fn save_button(page: &gtk::Box, draft: &Draft, message: &gtk::Label) {
    let b = gtk::Button::with_label("Save settings");
    b.add_css_class("suggested-action");
    let d = draft.clone();
    let m = message.clone();
    b.connect_clicked(move |_| {
        let result = serde_json::from_value::<Config>(d.borrow().clone())
            .map_err(|e| e.to_string())
            .and_then(|c| runtime::save(&c));
        m.set_text(
            &result
                .map(|_| "Saved. Restart the daemon to apply.".to_string())
                .unwrap_or_else(|e| e),
        );
    });
    page.append(&b);
}
fn add_page(stack: &gtk::Stack, name: &str) -> gtk::Box {
    let page = column();
    page.set_margin_top(16);
    page.set_margin_bottom(16);
    page.set_margin_start(16);
    page.set_margin_end(16);
    let title = label(name);
    title.add_css_class("title-2");
    page.append(&title);
    let scroll = gtk::ScrolledWindow::new();
    scroll.set_child(Some(&page));
    stack.add_named(&scroll, Some(name));
    page
}
fn build(app: &gtk::Application) {
    let window = gtk::ApplicationWindow::builder()
        .application(app)
        .title("Gear VR Control Center")
        .default_width(980)
        .default_height(720)
        .build();
    let root = column();
    root.set_margin_top(16);
    root.set_margin_bottom(16);
    root.set_margin_start(16);
    root.set_margin_end(16);
    window.set_child(Some(&root));
    let title = label("Gear VR Control Center");
    title.add_css_class("title-1");
    root.append(&title);
    let status = label("Checking daemon…");
    status.add_css_class("dim-label");
    root.append(&status);
    let controls = gtk::Box::new(gtk::Orientation::Horizontal, 8);
    root.append(&controls);
    let message = label("");
    root.append(&message);
    let (tx, rx) = mpsc::channel::<String>();
    for action in ["start", "stop", "restart"] {
        let b = gtk::Button::with_label(&format!("{}{}", action[..1].to_uppercase(), &action[1..]));
        let tx = tx.clone();
        b.connect_clicked(move |_| {
            let tx = tx.clone();
            std::thread::spawn(move || {
                let _ = tx.send(runtime::control(action).unwrap_or_else(|e| e));
            });
        });
        controls.append(&b);
    }
    let body = gtk::Box::new(gtk::Orientation::Horizontal, 16);
    body.set_vexpand(true);
    root.append(&body);
    let sidebar = column();
    sidebar.set_size_request(210, -1);
    body.append(&sidebar);
    let search = gtk::SearchEntry::new();
    search.set_placeholder_text(Some("Search settings…"));
    sidebar.append(&search);
    let nav = column();
    let scroll = gtk::ScrolledWindow::new();
    scroll.set_child(Some(&nav));
    scroll.set_vexpand(true);
    sidebar.append(&scroll);
    let stack = gtk::Stack::new();
    stack.set_hexpand(true);
    stack.set_vexpand(true);
    body.append(&stack);
    let cfg = runtime::load().unwrap_or_else(|e| {
        message.set_text(&e);
        Config::default()
    });
    let draft = Rc::new(RefCell::new(serde_json::to_value(cfg).unwrap()));
    let telemetry = add_page(&stack, "Live telemetry");
    let live = label("Waiting for controller.");
    live.set_selectable(true);
    telemetry.append(&live);
    let monitor = add_page(&stack, "Session monitor");
    monitor.append(&label(
        "Live packet timing and input activity. Timing uses the last 128 notification intervals.",
    ));
    let timing_readout = label("Waiting for telemetry.");
    monitor.append(&timing_readout);
    let button_indicators = label("Buttons: —");
    monitor.append(&button_indicators);
    let mut bars = Vec::new();
    for name in ["Touch X", "Touch Y", "Gyro X", "Gyro Y", "Gyro Z"] {
        let bar = gtk::ProgressBar::new();
        bar.set_show_text(true);
        row(&monitor, name, &bar);
        bars.push(bar);
    }
    let copy_session = gtk::Button::with_label("Copy session summary");
    let session_summary = Rc::new(RefCell::new(Value::Null));
    let summary = session_summary.clone();
    copy_session.connect_clicked(move |button| {
        if !summary.borrow().is_null() {
            button
                .clipboard()
                .set_text(&serde_json::to_string_pretty(&*summary.borrow()).unwrap_or_default());
        }
    });
    monitor.append(&copy_session);
    let air = add_page(&stack, "Air mouse");
    toggle(&air, &draft, "gyro_enabled", "Enable gyro mouse");
    for (key, title, lo, hi, step) in [
        ("gyro_sensitivity", "Master sensitivity", 0.05, 10., 0.05),
        (
            "gyro_x_sensitivity",
            "Horizontal sensitivity",
            0.05,
            10.,
            0.05,
        ),
        (
            "gyro_y_sensitivity",
            "Vertical sensitivity",
            0.05,
            10.,
            0.05,
        ),
        ("gyro_smoothing", "Smoothing", 0., 0.95, 0.05),
        ("gyro_deadzone", "Deadzone", 0., 80., 1.),
        ("gyro_curve", "Response curve", 0.5, 2.5, 0.05),
        ("gyro_max_speed", "Maximum speed", 100., 6000., 50.),
    ] {
        number(&air, &draft, key, title, lo, hi, step);
    }
    save_button(&air, &draft, &message);
    let touch = add_page(&stack, "Touchpad");
    toggle(&touch, &draft, "touchpad", "Enable touchpad");
    toggle(&touch, &draft, "touch_invert_x", "Invert X");
    toggle(&touch, &draft, "touch_invert_y", "Invert Y");
    for (key, title, lo, hi, step) in [
        ("touch_speed", "Speed", 0.05, 10., 0.05),
        ("touch_acceleration", "Acceleration", 1., 3., 0.05),
        ("touch_smoothing", "Smoothing", 0., 0.95, 0.05),
    ] {
        number(&touch, &draft, key, title, lo, hi, step);
    }
    save_button(&touch, &draft, &message);
    let scrolling = add_page(&stack, "Scrolling");
    toggle(&scrolling, &draft, "scroll", "Enable scrolling");
    toggle(&scrolling, &draft, "scroll_natural", "Natural scrolling");
    number(
        &scrolling,
        &draft,
        "scroll_speed",
        "Scroll speed",
        0.05,
        10.,
        0.05,
    );
    entry(&scrolling, &draft, "scroll_modifier", "Modifier button");
    save_button(&scrolling, &draft, &message);
    let buttons = add_page(&stack, "Button mappings");
    toggle(&buttons, &draft, "buttons_enabled", "Enable buttons");
    for name in gearvr_motion::input::BUTTONS {
        let w = gtk::Entry::new();
        w.set_text(draft.borrow()["mappings"][name].as_str().unwrap_or("none"));
        let d = draft.clone();
        w.connect_changed(move |w| {
            d.borrow_mut()["mappings"][name] = serde_json::json!(w.text().as_str());
        });
        row(&buttons, name, &w);
    }
    save_button(&buttons, &draft, &message);
    let keyboard = add_page(&stack, "Keyboard actions");
    toggle(
        &keyboard,
        &draft,
        "keyboard_enabled",
        "Enable keyboard output",
    );
    keyboard.append(&label(
        "Enter KEY_ names joined by +. Behaviors are hold, tap, double, long, toggle or repeat.",
    ));
    for name in gearvr_motion::input::BUTTONS {
        let binding = gtk::Entry::new();
        binding.set_text(
            draft.borrow()["keyboard_bindings"][name]
                .as_str()
                .unwrap_or("none"),
        );
        let d = draft.clone();
        binding.connect_changed(move |w| {
            d.borrow_mut()["keyboard_bindings"][name] = serde_json::json!(w.text().as_str());
        });
        row(&keyboard, name, &binding);
        let mode = gtk::Entry::new();
        mode.set_text(
            draft.borrow()["keyboard_behavior"][name]
                .as_str()
                .unwrap_or("hold"),
        );
        let d = draft.clone();
        mode.connect_changed(move |w| {
            d.borrow_mut()["keyboard_behavior"][name] = serde_json::json!(w.text().as_str());
        });
        row(&keyboard, &format!("{name} behavior"), &mode);
    }
    save_button(&keyboard, &draft, &message);
    let axes = add_page(&stack, "Axes and calibration");
    axes.append(&label(
        "Axis indices: 0 = X, 1 = Y, 2 = Z. Hold the controller still during calibration.",
    ));
    for i in 0..2 {
        let w = gtk::SpinButton::with_range(0., 2., 1.);
        w.set_value(draft.borrow()["gyro_axes"][i].as_f64().unwrap_or(0.));
        let d = draft.clone();
        w.connect_value_changed(move |w| {
            d.borrow_mut()["gyro_axes"][i] = serde_json::json!(w.value_as_int());
        });
        row(&axes, ["Horizontal axis", "Vertical axis"][i], &w);
        let w = gtk::CheckButton::new();
        w.set_active(draft.borrow()["gyro_invert"][i].as_bool().unwrap_or(false));
        let d = draft.clone();
        w.connect_toggled(move |w| {
            d.borrow_mut()["gyro_invert"][i] = serde_json::json!(w.is_active());
        });
        row(&axes, ["Invert horizontal", "Invert vertical"][i], &w);
    }
    axes.append(&label(
        "Air-mouse buttons: BTN_LEFT, BTN_RIGHT, BTN_MIDDLE or DISABLED.",
    ));
    for name in BUTTONS {
        let w = gtk::Entry::new();
        w.set_text(
            draft.borrow()["gyro_mouse_buttons"][name]
                .as_str()
                .unwrap_or("DISABLED"),
        );
        let d = draft.clone();
        w.connect_changed(move |w| {
            d.borrow_mut()["gyro_mouse_buttons"][name] = serde_json::json!(w.text().as_str());
        });
        row(&axes, name, &w);
    }
    let calibrate = gtk::Button::with_label("Calibrate stationary gyro");
    axes.append(&calibrate);
    let capture = Rc::new(RefCell::new(Vec::<(u32, [i16; 3])>::new()));
    let remaining = Rc::new(RefCell::new(0u32));
    let rem = remaining.clone();
    let m = message.clone();
    calibrate.connect_clicked(move |_| {
        *rem.borrow_mut() = 20;
        m.set_text("Hold controller still for 5 seconds…");
    });
    save_button(&axes, &draft, &message);
    let connection = add_page(&stack, "Connection");
    entry(
        &connection,
        &draft,
        "address",
        "Controller address (blank discovers)",
    );
    save_button(&connection, &draft, &message);
    let one_hand = add_page(&stack, "One-controller layouts");
    one_hand.append(&label("Create a saved profile from your current settings. Load it under Profiles, reopen the UI and restart the daemon to apply."));
    for (name, description) in [
        (
            presets::PRESETS[0],
            "Gyro pointer, click, right click, back and volume.",
        ),
        (
            presets::PRESETS[1],
            "Next, previous, escape, presentation start and volume.",
        ),
        (
            presets::PRESETS[2],
            "Play/pause, track navigation, mute and volume.",
        ),
    ] {
        one_hand.append(&label(description));
        let button = gtk::Button::with_label(&format!("Create {name} profile"));
        let d = draft.clone();
        let m = message.clone();
        button.connect_clicked(move |_| {
            let result = (|| {
                if runtime::profiles()?.contains_key(name) {
                    return Err("Profile already exists. Use a different saved profile or edit it under Profiles.".into());
                }
                let cfg = serde_json::from_value::<Config>(d.borrow().clone()).map_err(|e| e.to_string())?;
                runtime::save_profile(name, &presets::make(name, cfg)?)
            })();
            m.set_text(&result.map(|_| format!("Created {name}. Load it under Profiles.")).unwrap_or_else(|e| e));
        });
        one_hand.append(&button);
    }
    let steamvr = add_page(&stack, "SteamVR");
    steamvr.append(&label("Launch SteamVR through Steam. Native tracked-controller support is planned and requires an OpenVR driver."));
    let launch_vr = gtk::Button::with_label("Open SteamVR");
    let m = message.clone();
    launch_vr.connect_clicked(move |_| {
        let result = gtk::gio::AppInfo::launch_default_for_uri(
            "steam://rungameid/250820",
            None::<&gtk::gio::AppLaunchContext>,
        );
        m.set_text(
            &result
                .map(|_| "SteamVR launch requested.".into())
                .unwrap_or_else(|e| e.to_string()),
        );
    });
    steamvr.append(&launch_vr);
    let profiles = add_page(&stack, "Profiles");
    let profile_list = label("");
    let refresh_profiles = gtk::Button::with_label("Refresh saved profiles");
    let names = profile_list.clone();
    refresh_profiles.connect_clicked(move |_| {
        names.set_text(&match runtime::profiles() {
            Ok(p) if p.is_empty() => "No saved profiles.".into(),
            Ok(p) => format!(
                "Saved profiles: {}",
                p.keys().cloned().collect::<Vec<_>>().join(", ")
            ),
            Err(e) => e,
        });
    });
    profile_list.set_text(
        &runtime::profiles()
            .map(|p| {
                if p.is_empty() {
                    "No saved profiles.".into()
                } else {
                    format!(
                        "Saved profiles: {}",
                        p.keys().cloned().collect::<Vec<_>>().join(", ")
                    )
                }
            })
            .unwrap_or_else(|e| e),
    );
    profiles.append(&profile_list);
    profiles.append(&refresh_profiles);
    let profile_name = gtk::Entry::new();
    profile_name.set_placeholder_text(Some("Profile name"));
    profiles.append(&profile_name);
    let save_profile = gtk::Button::with_label("Save current settings as profile");
    let name = profile_name.clone();
    let d = draft.clone();
    let m = message.clone();
    save_profile.connect_clicked(move |_| {
        let result = serde_json::from_value::<Config>(d.borrow().clone())
            .map_err(|e| e.to_string())
            .and_then(|cfg| runtime::save_profile(&name.text(), &cfg));
        m.set_text(
            &result
                .map(|_| "Profile saved.".to_string())
                .unwrap_or_else(|e| e),
        );
    });
    profiles.append(&save_profile);
    let load_profile = gtk::Button::with_label("Load profile");
    let name = profile_name.clone();
    let m = message.clone();
    load_profile.connect_clicked(move |_| {
        let result = runtime::load_profile(&name.text()).and_then(|cfg| runtime::save(&cfg));
        m.set_text(
            &result
                .map(|_| {
                    "Profile loaded. Reopen the UI and restart the daemon to apply.".to_string()
                })
                .unwrap_or_else(|e| e),
        );
    });
    profiles.append(&load_profile);
    let backup = add_page(&stack, "Settings backup");
    backup.append(&label(
        "Copy your current settings as JSON, or paste a backup and validate it before saving.",
    ));
    let editor = gtk::TextView::new();
    editor.set_monospace(true);
    editor.set_wrap_mode(gtk::WrapMode::WordChar);
    let buffer = editor.buffer();
    let editor_scroll = gtk::ScrolledWindow::new();
    editor_scroll.set_min_content_height(300);
    editor_scroll.set_child(Some(&editor));
    backup.append(&editor_scroll);
    let export_settings = gtk::Button::with_label("Export current settings");
    let b = buffer.clone();
    let d = draft.clone();
    export_settings.connect_clicked(move |_| {
        b.set_text(&serde_json::to_string_pretty(&*d.borrow()).unwrap_or_default());
    });
    backup.append(&export_settings);
    let import_settings = gtk::Button::with_label("Validate and save pasted settings");
    let b = buffer.clone();
    let m = message.clone();
    import_settings.connect_clicked(move |_| {
        let text = b.text(&b.start_iter(), &b.end_iter(), false);
        let result = serde_json::from_str::<Config>(&text)
            .map_err(|e| e.to_string())
            .and_then(|c| runtime::save(&c));
        m.set_text(
            &result
                .map(|_| "Backup saved. Reopen the UI and restart the daemon.".into())
                .unwrap_or_else(|e| e),
        );
    });
    backup.append(&import_settings);
    let testing = add_page(&stack, "Testing");
    let latest = Rc::new(RefCell::new(Value::Null));
    let baseline = Rc::new(RefCell::new(Value::Null));
    let report = Rc::new(RefCell::new(Value::Null));
    testing.append(&label(
        "Start a live test, press every button, swipe the touchpad and rotate the controller.",
    ));
    let live_start = gtk::Button::with_label("Start live test");
    let b = baseline.clone();
    let l = latest.clone();
    let r = report.clone();
    live_start.connect_clicked(move |_| {
        let frame = l.borrow();
        if frame["state"].as_str() == Some("connected") {
            *b.borrow_mut() = frame["diagnostics"].clone();
            *r.borrow_mut() = Value::Null;
        }
    });
    testing.append(&live_start);
    let test_result = label("Connect a controller to start a live test.");
    test_result.set_selectable(true);
    testing.append(&test_result);
    let stop_test = gtk::Button::with_label("Stop live test");
    let b = baseline.clone();
    stop_test.connect_clicked(move |_| {
        *b.borrow_mut() = Value::Null;
    });
    testing.append(&stop_test);
    let copy = gtk::Button::with_label("Copy test report");
    let r = report.clone();
    copy.connect_clicked(move |button| {
        if !r.borrow().is_null() {
            button.clipboard().set_text(&r.borrow().to_string());
        }
    });
    testing.append(&copy);
    testing.append(&label(
        "Live telemetry is shown under Live telemetry. Run a local motion check below.",
    ));
    let test = gtk::Button::with_label("Run offline motion test");
    let m = message.clone();
    test.connect_clicked(move |_| {
        let moved = Motion::default().update(
            &[(0, [0, 0, 1000]), (4800, [0, 0, 1000])],
            &Settings::default(),
        );
        m.set_text(if moved[0] > 0 {
            "PASS · motion integration"
        } else {
            "FAIL · motion integration"
        });
    });
    testing.append(&test);
    let recorder = add_page(&stack, "Telemetry recorder");
    recorder.append(&label(
        "Record up to the latest 600 decoded packets. Copy the JSON to export.",
    ));
    for (title, path) in [
        ("Start recording", "/recorder/start"),
        ("Stop recording", "/recorder/stop"),
    ] {
        let button = gtk::Button::with_label(title);
        let m = message.clone();
        button.connect_clicked(move |_| {
            let result = runtime::request("POST", path, None);
            m.set_text(&result.map(|_| title.to_string()).unwrap_or_else(|e| e));
        });
        recorder.append(&button);
    }
    let export = gtk::Button::with_label("Copy recording JSON");
    let m = message.clone();
    export.connect_clicked(
        move |button| match runtime::request("GET", "/recorder", None) {
            Ok(text) => {
                button.clipboard().set_text(&text);
                m.set_text("Recording copied.");
            }
            Err(e) => m.set_text(&e),
        },
    );
    recorder.append(&export);
    let logs = add_page(&stack, "Daemon logs");
    let log_text = label("Refresh to read the managed daemon log.");
    log_text.set_selectable(true);
    let refresh = gtk::Button::with_label("Refresh logs");
    let l = log_text.clone();
    refresh.connect_clicked(move |_| l.set_text(&runtime::recent_log().unwrap_or_else(|e| e)));
    logs.append(&refresh);
    logs.append(&log_text);
    let pages = [
        ("Controller", "Live telemetry", "status sensor gyro"),
        (
            "Controller",
            "Session monitor",
            "latency rate jitter timing packet gaps buttons touchpad graph",
        ),
        (
            "Air mouse",
            "Air mouse",
            "sensitivity smoothing deadzone speed",
        ),
        ("Air mouse", "Axes and calibration", "invert gyro bias"),
        ("Input controls", "Touchpad", "pointer speed acceleration"),
        ("Input controls", "Scrolling", "wheel modifier"),
        ("Input controls", "Button mappings", "keyboard trigger home"),
        (
            "Input controls",
            "Keyboard actions",
            "keys hold tap repeat toggle double long",
        ),
        ("Controller", "Connection", "bluetooth address"),
        ("Settings", "Profiles", "save load presets"),
        (
            "Input controls",
            "One-controller layouts",
            "single one hand preset mouse presentation media",
        ),
        ("Controller", "SteamVR", "steam vr openvr launch headset"),
        (
            "Settings",
            "Settings backup",
            "export import json restore configuration",
        ),
        ("Diagnostics", "Testing", "test self-test"),
        (
            "Diagnostics",
            "Telemetry recorder",
            "capture export packets history",
        ),
        ("Diagnostics", "Daemon logs", "service errors output"),
    ];
    let mut items = Vec::new();
    let mut headings = Vec::new();
    let mut groups = std::collections::BTreeMap::new();
    for (category, name, keywords) in pages {
        if !groups.contains_key(category) {
            let h = label(category);
            h.add_css_class("heading");
            nav.append(&h);
            groups.insert(category, h.clone());
            headings.push((category, h));
        }
        let b = gtk::Button::with_label(name);
        b.set_halign(gtk::Align::Fill);
        let st = stack.clone();
        b.connect_clicked(move |_| st.set_visible_child_name(name));
        nav.append(&b);
        items.push((category, name, keywords, b));
    }
    let items = Rc::new(items);
    let headings = Rc::new(headings);
    search.connect_search_changed(move |s| {
        let query = s.text().to_lowercase();
        let mut first = None;
        let mut visible = std::collections::BTreeSet::new();
        for (cat, name, keywords, b) in items.iter() {
            let text = format!("{cat} {name} {keywords}").to_lowercase();
            let show = query.split_whitespace().all(|word| text.contains(word));
            b.set_visible(show);
            if show {
                visible.insert(*cat);
                if first.is_none() {
                    first = Some(*name);
                }
            }
        }
        for (cat, h) in headings.iter() {
            h.set_visible(visible.contains(cat));
        }
        if !query.is_empty() {
            if let Some(name) = first {
                stack.set_visible_child_name(name);
            }
        }
    });
    let keys = gtk::EventControllerKey::new();
    let s = search.clone();
    keys.connect_key_pressed(move |_, key, _, mods| {
        if mods.contains(gtk::gdk::ModifierType::CONTROL_MASK) && key == gtk::gdk::Key::k {
            s.grab_focus();
            gtk::glib::Propagation::Stop
        } else {
            gtk::glib::Propagation::Proceed
        }
    });
    window.add_controller(keys);
    let stop = Arc::new(AtomicBool::new(false));
    let worker_stop = stop.clone();
    let (frames_tx, frames_rx) = mpsc::channel();
    std::thread::spawn(move || {
        while !worker_stop.load(Ordering::Relaxed) {
            let _ = frames_tx.send(runtime::status());
            std::thread::sleep(Duration::from_millis(250));
        }
    });
    window.connect_close_request(move |_| {
        stop.store(true, Ordering::Relaxed);
        gtk::glib::Propagation::Proceed
    });
    let d = draft.clone();
    let m = message.clone();
    gtk::glib::timeout_add_local(Duration::from_millis(250), move || {
        while let Ok(msg) = rx.try_recv() {
            m.set_text(&msg);
        }
        while let Ok(frame) = frames_rx.try_recv() {
            if let Some(frame) = frame {
                *latest.borrow_mut() = frame.clone();
                let timing = &frame["timing"];
                timing_readout.set_text(&format!(
                    "{:.1} packets/s · {:.2} ms jitter · {:.2} ms max gap · {} long gaps",
                    timing["packets_per_second"].as_f64().unwrap_or(0.),
                    timing["jitter_ms"].as_f64().unwrap_or(0.),
                    timing["max_interval_ms"].as_f64().unwrap_or(0.),
                    timing["long_gaps"].as_u64().unwrap_or(0)
                ));
                let packet = &frame["packet"];
                let pressed = packet["buttons"].as_array();
                button_indicators.set_text(
                    &BUTTONS
                        .iter()
                        .map(|name| {
                            let down =
                                pressed.is_some_and(|a| a.iter().any(|v| v.as_str() == Some(name)));
                            format!("{} {name}", if down { "●" } else { "○" })
                        })
                        .collect::<Vec<_>>()
                        .join("   "),
                );
                let touch = packet["touch"].as_array();
                let imu = packet["imu"].as_array().and_then(|a| a.last());
                let values = [
                    touch.and_then(|a| a.first()).and_then(Value::as_f64),
                    touch.and_then(|a| a.get(1)).and_then(Value::as_f64),
                    imu.and_then(|s| s["gyro"][0].as_f64()),
                    imu.and_then(|s| s["gyro"][1].as_f64()),
                    imu.and_then(|s| s["gyro"][2].as_f64()),
                ];
                for (i, bar) in bars.iter().enumerate() {
                    let (lo, hi) = if i < 2 { (0., 1023.) } else { (-2500., 2500.) };
                    bar.set_fraction(
                        values[i].map_or(0., |v| ((v - lo) / (hi - lo)).clamp(0., 1.)),
                    );
                    bar.set_text(Some(
                        &values[i]
                            .map(|v| format!("{v:.0}"))
                            .unwrap_or_else(|| "—".into()),
                    ));
                }
                *session_summary.borrow_mut() = serde_json::json!({
                    "state":frame["state"], "timing":timing, "diagnostics":frame["diagnostics"]
                });
                live_start.set_sensitive(frame["state"].as_str() == Some("connected"));
                if !baseline.borrow().is_null() {
                    let checks = diagnostics::checks(&baseline.borrow(), &frame["diagnostics"]);
                    match checks {
                        Some(checks) if frame["state"].as_str() == Some("connected") => {
                            let buttons = checks["buttons"].as_array().map_or(0, Vec::len);
                            test_result.set_text(&format!(
                                "Stream: {} · Buttons: {buttons}/{} · Touchpad: {} · Gyro: {}",
                                checks["stream"],
                                BUTTONS.len(),
                                checks["touchpad"],
                                checks["gyro"]
                            ));
                            *report.borrow_mut() = checks.clone();
                            if checks["stream"] == true
                                && buttons == BUTTONS.len()
                                && checks["touchpad"] == true
                                && checks["gyro"] == true
                            {
                                *baseline.borrow_mut() = Value::Null;
                            }
                        }
                        _ => {
                            *baseline.borrow_mut() = Value::Null;
                            test_result.set_text("Test interrupted by disconnect.");
                        }
                    }
                }
                let owner = if frame["service"].as_bool() == Some(true) {
                    "systemd"
                } else if frame["pid"].as_u64() == runtime::owned_pid().map(u64::from) {
                    "managed"
                } else {
                    "external"
                };
                status.set_text(&format!(
                    "Daemon {owner} · Controller {}",
                    frame["state"].as_str().unwrap_or("unknown")
                ));
                live.set_text(&serde_json::to_string_pretty(&frame).unwrap_or_default());
                if *remaining.borrow() > 0 {
                    let mut samples = capture.borrow_mut();
                    if let Some(imu) = frame["packet"]["imu"].as_array() {
                        for sample in imu {
                            if let (Some(t), Ok(g)) = (
                                sample["t"].as_u64(),
                                serde_json::from_value::<[i16; 3]>(sample["gyro"].clone()),
                            ) {
                                if !samples.iter().any(|(old, _)| *old == t as u32) {
                                    samples.push((t as u32, g));
                                }
                            }
                        }
                    }
                }
            } else {
                *latest.borrow_mut() = Value::Null;
                *session_summary.borrow_mut() = Value::Null;
                timing_readout.set_text("Daemon unavailable.");
                button_indicators.set_text("Buttons: —");
                for bar in &bars {
                    bar.set_fraction(0.);
                    bar.set_text(Some("—"));
                }
                live_start.set_sensitive(false);
                if !baseline.borrow().is_null() {
                    *baseline.borrow_mut() = Value::Null;
                    test_result.set_text("Test interrupted by daemon loss.");
                }
                status.set_text("Daemon unavailable");
            }
            if *remaining.borrow() > 0 {
                *remaining.borrow_mut() -= 1;
                if *remaining.borrow() == 0 {
                    let samples = capture.borrow_mut();
                    if samples.len() >= 12 {
                        let mut bias = [0.; 3];
                        let mut stable = true;
                        for i in 0..3 {
                            let mut v: Vec<_> = samples.iter().map(|(_, g)| g[i]).collect();
                            v.sort_unstable();
                            bias[i] = v[v.len() / 2] as f64;
                            stable &= bias[i].abs() <= 80.
                                && (v[v.len() * 9 / 10] as f64 - bias[i]).abs() <= 30.
                                && (v[v.len() / 10] as f64 - bias[i]).abs() <= 30.;
                        }
                        if stable {
                            d.borrow_mut()["gyro_bias"] = serde_json::json!(bias);
                            m.set_text("Calibration ready. Save settings to apply.");
                        } else {
                            m.set_text("Controller moved. Retry calibration.");
                        }
                    } else {
                        m.set_text("Not enough telemetry for calibration.");
                    }
                    drop(samples);
                    capture.borrow_mut().clear();
                }
            }
        }
        gtk::glib::ControlFlow::Continue
    });
    window.present();
}
fn main() {
    let app = gtk::Application::builder()
        .application_id("org.gearvr.RustControlCenter")
        .build();
    app.connect_activate(build);
    app.run();
}

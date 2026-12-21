//! Optional StatusNotifier tray process. Its lifetime is independent of the UI and daemon.
use dbus::{
    arg::{PropMap, RefArg, Variant},
    blocking::Connection,
    Path,
};
use dbus_crossroads::Crossroads;
use gearvr_motion::runtime;
use std::{
    error::Error,
    process::{Command, Stdio},
    sync::atomic::{AtomicBool, Ordering},
    time::Duration,
};

type Boxed = Box<dyn RefArg>;
type Child = (i32, PropMap, Vec<Variant<Boxed>>);
type MenuEvent = (i32, String, Variant<Boxed>, u32);
static QUIT: AtomicBool = AtomicBool::new(false);
fn props(label: &str, enabled: bool) -> PropMap {
    let mut p = PropMap::new();
    p.insert("label".into(), Variant(Box::new(label.to_owned())));
    p.insert("enabled".into(), Variant(Box::new(enabled)));
    p
}
fn labels() -> Vec<String> {
    let state = runtime::status()
        .and_then(|s| s["state"].as_str().map(str::to_owned))
        .unwrap_or_else(|| "stopped".into());
    vec![
        format!("Controller: {state}"),
        "Open control center".into(),
        "Start daemon".into(),
        "Stop daemon".into(),
        "Restart daemon".into(),
        "Quit tray".into(),
    ]
}
fn layout() -> Child {
    let labels = labels();
    let children = labels
        .iter()
        .enumerate()
        .map(|(i, label)| {
            Variant(Box::new((
                (i + 1) as i32,
                props(label, i != 0),
                Vec::<Variant<Boxed>>::new(),
            )) as Boxed)
        })
        .collect();
    (0, PropMap::new(), children)
}
fn action(id: i32) {
    match id {
        2 => open_ui(),
        3..=5 => {
            let action = ["start", "stop", "restart"][(id - 3) as usize];
            std::thread::spawn(move || {
                if let Err(e) = runtime::control(action) {
                    eprintln!("Tray action: {e}");
                }
            });
        }
        6 => QUIT.store(true, Ordering::Release),
        _ => {}
    }
}
fn open_ui() {
    let path = std::env::current_exe()
        .ok()
        .and_then(|p| p.parent().map(|d| d.join("gearvr-desktop")))
        .unwrap_or_else(|| "gearvr-desktop".into());
    if let Ok(mut child) = Command::new(path)
        .stdin(Stdio::null())
        .stdout(Stdio::null())
        .stderr(Stdio::null())
        .spawn()
    {
        std::thread::spawn(move || {
            let _ = child.wait();
        });
    }
}
fn main() -> Result<(), Box<dyn Error>> {
    let _lock = runtime::lock("rust-tray.lock")?;
    let conn = Connection::new_session()?;
    let name = format!("org.kde.StatusNotifierItem-{}-1", std::process::id());
    conn.request_name(&name, false, true, false)?;
    let mut cr = Crossroads::new();
    let item = cr.register("org.kde.StatusNotifierItem", |b| {
        b.property::<String, _>("Category")
            .get(|_, _: &mut ()| Ok("Hardware".into()));
        b.property::<String, _>("Id")
            .get(|_, _: &mut ()| Ok("gearvr".into()));
        b.property::<String, _>("Title")
            .get(|_, _: &mut ()| Ok("Gear VR Controller".into()));
        b.property::<String, _>("Status")
            .get(|_, _: &mut ()| Ok("Active".into()));
        b.property::<String, _>("IconName")
            .get(|_, _: &mut ()| Ok("input-gaming".into()));
        b.property::<bool, _>("ItemIsMenu")
            .get(|_, _: &mut ()| Ok(false));
        b.property::<Path<'static>, _>("Menu")
            .get(|_, _: &mut ()| Ok(Path::new("/Menu").unwrap()));
        b.method(
            "Activate",
            ("x", "y"),
            (),
            |_, _: &mut (), (_x, _y): (i32, i32)| {
                open_ui();
                Ok(())
            },
        );
        b.method(
            "SecondaryActivate",
            ("x", "y"),
            (),
            |_, _: &mut (), (_x, _y): (i32, i32)| {
                open_ui();
                Ok(())
            },
        );
        b.method(
            "ContextMenu",
            ("x", "y"),
            (),
            |_, _: &mut (), (_x, _y): (i32, i32)| Ok(()),
        );
        b.method(
            "Scroll",
            ("delta", "orientation"),
            (),
            |_, _: &mut (), (_d, _o): (i32, String)| Ok(()),
        );
    });
    cr.insert("/StatusNotifierItem", &[item], ());
    let menu = cr.register("com.canonical.dbusmenu", |b| {
        b.property::<u32, _>("Version").get(|_, _: &mut ()| Ok(3));
        b.property::<String, _>("TextDirection")
            .get(|_, _: &mut ()| Ok("ltr".into()));
        b.property::<String, _>("Status")
            .get(|_, _: &mut ()| Ok("normal".into()));
        b.method(
            "GetLayout",
            ("parentId", "recursionDepth", "propertyNames"),
            ("revision", "layout"),
            |_, _: &mut (), (id, depth, _): (i32, i32, Vec<String>)| {
                let l = if id == 0 {
                    let mut l = layout();
                    if depth == 0 {
                        l.2.clear();
                    }
                    l
                } else {
                    let labels = labels();
                    let p = labels
                        .get((id - 1).max(0) as usize)
                        .map(|label| props(label, id != 1))
                        .unwrap_or_default();
                    (id, p, vec![])
                };
                Ok((1u32, l))
            },
        );
        b.method(
            "AboutToShow",
            ("id",),
            ("needUpdate",),
            |_, _: &mut (), (id,): (i32,)| Ok((id == 0,)),
        );
        b.method(
            "GetGroupProperties",
            ("ids", "propertyNames"),
            ("properties",),
            |_, _: &mut (), (ids, _): (Vec<i32>, Vec<String>)| {
                let names = labels();
                let items: Vec<_> = ids
                    .into_iter()
                    .filter_map(|id| {
                        names
                            .get((id - 1).max(0) as usize)
                            .map(|name| (id, props(name, id != 1)))
                    })
                    .collect();
                Ok((items,))
            },
        );
        b.method(
            "AboutToShowGroup",
            ("ids",),
            ("updates", "errors"),
            |_, _: &mut (), (_ids,): (Vec<i32>,)| Ok((Vec::<i32>::new(), Vec::<i32>::new())),
        );
        b.method(
            "EventGroup",
            ("events",),
            ("errors",),
            |_, _: &mut (), (events,): (Vec<MenuEvent>,)| {
                for (id, event, _, _) in events {
                    if event == "clicked" {
                        action(id);
                    }
                }
                Ok((Vec::<i32>::new(),))
            },
        );
        b.method(
            "Event",
            ("id", "eventId", "data", "timestamp"),
            (),
            |_, _: &mut (), (id, event, _, _): (i32, String, Variant<Boxed>, u32)| {
                if event == "clicked" {
                    action(id);
                }
                Ok(())
            },
        );
    });
    cr.insert("/Menu", &[menu], ());
    let proxy = conn.with_proxy(
        "org.kde.StatusNotifierWatcher",
        "/StatusNotifierWatcher",
        Duration::from_secs(2),
    );
    proxy.method_call::<(), _, _, _>(
        "org.kde.StatusNotifierWatcher",
        "RegisterStatusNotifierItem",
        (name,),
    )?;
    use dbus::channel::MatchingReceiver;
    conn.start_receive(
        dbus::message::MatchRule::new_method_call(),
        Box::new(move |msg, conn| {
            let _ = cr.handle_message(msg, conn);
            true
        }),
    );
    while !QUIT.load(Ordering::Acquire) {
        conn.process(Duration::from_millis(250))?;
    }
    conn.channel().flush();
    Ok(())
}

//! C ABI between SteamVR's C++ driver interface and the Rust bridge.
use crate::vr::{self, Frame};
use std::{
    ffi::{c_char, c_int, c_void},
    net::UdpSocket,
    sync::{Mutex, OnceLock},
    time::{Duration, Instant},
};

#[derive(Default)]
struct Receiver {
    socket: Option<UdpSocket>,
    last: Option<(Frame, Instant)>,
}
fn receiver() -> &'static Mutex<Receiver> {
    static RECEIVER: OnceLock<Mutex<Receiver>> = OnceLock::new();
    RECEIVER.get_or_init(Default::default)
}
extern "C" {
    fn gearvr_factory(name: *const c_char, code: *mut c_int) -> *mut c_void;
}
#[no_mangle]
/// # Safety
/// The caller must supply a valid C string and, if non-null, a writable error pointer.
pub unsafe extern "C" fn HmdDriverFactory(name: *const c_char, code: *mut c_int) -> *mut c_void {
    unsafe { gearvr_factory(name, code) }
}
#[no_mangle]
pub extern "C" fn gearvr_open_bridge() -> bool {
    let mut r = receiver().lock().unwrap();
    if r.socket.is_some() {
        return true;
    }
    let Ok(s) = UdpSocket::bind(vr::ADDRESS) else {
        return false;
    };
    if s.set_nonblocking(true).is_err() {
        return false;
    }
    r.socket = Some(s);
    true
}
#[no_mangle]
pub extern "C" fn gearvr_close_bridge() {
    *receiver().lock().unwrap() = Receiver::default();
}
#[no_mangle]
/// # Safety
/// A non-null output pointer must point to writable storage for one Frame.
pub unsafe extern "C" fn gearvr_read_pose(out: *mut Frame) -> bool {
    if out.is_null() {
        return false;
    }
    let mut r = receiver().lock().unwrap();
    let Some(socket) = r.socket.as_ref() else {
        return false;
    };
    let mut latest = None;
    let mut bytes = [0; 128];
    for _ in 0..64 {
        match socket.recv(&mut bytes) {
            Ok(n) => {
                if let Some(frame) = vr::decode(&bytes[..n]) {
                    latest = Some(frame);
                }
            }
            Err(_) => break,
        }
    }
    if let Some(f) = latest {
        r.last = Some((f, Instant::now()));
    }
    if let Some((f, at)) = r.last {
        if at.elapsed() < Duration::from_millis(500) {
            unsafe {
                out.write(f);
            }
            return true;
        }
    }
    false
}

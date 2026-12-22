"""GTK4 control center. The window never owns the controller daemon."""
import json
import math
import os
import signal
import subprocess
import sys
import threading
import time
import urllib.request
import urllib.error
from pathlib import Path
from collections import deque

try:
    import gi
    gi.require_version("Gtk", "4.0")
    gi.require_version("Gdk", "4.0")
    from gi.repository import Gdk, Gio, GLib, GObject, Gtk
except (ImportError, ValueError) as exc:
    print(f"GTK4/PyGObject is required: {exc}", file=sys.stderr)
    sys.exit(1)

from .daemon_control import DaemonControl, process_identity
from .connection_history import ConnectionHistory
from .battery_monitor import BatteryHistory
from .desktop_client import (AIR_DEFAULTS, CALIBRATION, DAEMON_CONFIG, DesktopClient, input_config,
                             load_air, read_json, save_air, load_calibration_history,
                             restore_calibration_snapshot)
from .controller_insights import build_controller_report, assess_controller_health
from .tray import TrayItem
from .feature_tests import BUTTONS, LiveTest, live_available, run_self_tests
from .desktop_navigation import Navigation
from .profile_store import load_profiles, save_profile, delete_profile
from .version import APP_NAME, VERSION, read_build_info
from .gyro_drift import GyroDriftMonitor
from .setup_checks import collect_setup_checks
from .touchpad_diagnostics import TouchpadRangeTracker
from .feature_suite import (VirtualGamepad, active_application_id, integration_report,
                             load_feature_state, make_backup, read_backup, save_feature_state,
                             validate_backup, write_backup, GESTURES, GESTURE_ACTIONS, touchpad_to_stick)


class ControlWindow(Gtk.ApplicationWindow):
    def __init__(self, app):
        super().__init__(application=app, title="GVR Control Deck")
        self.set_default_size(1040, 720)
        self.set_size_request(820, 560)
        if app.style_provider is None:
            app.style_provider = Gtk.CssProvider()
            app.style_css = """
                .settings-row { padding: 10px 12px; background-color: rgba(128,128,128,0.09);
                                border-radius: 8px; }
                .settings-row entry { min-width: 150px; }
                .settings-row spinbutton { min-width: 110px; }
                .control-root { background-color: alpha(currentColor, 0.025); }
                .app-header { padding: 10px 8px 16px 8px; }
                .brand-mark { padding: 10px; border-radius: 13px;
                              background-color: alpha(@accent_color, 0.16); }
                .app-title { font-size: 23px; font-weight: 850; letter-spacing: -0.4px; }
                .app-subtitle { font-size: 11px; letter-spacing: 0.5px; }
                .status-panel { padding: 10px 14px; border-radius: 10px;
                                background-color: alpha(currentColor, 0.07); }
                .status-panel.connected { background-color: alpha(@success_color, 0.12); }
                .status-panel.disconnected { background-color: alpha(@warning_color, 0.10); }
                .section-eyebrow { font-size: 10px; font-weight: 800;
                                   letter-spacing: 1.2px; color: alpha(currentColor, 0.58); }
                .dashboard-hero { padding: 22px 24px; border-radius: 16px;
                                  border: 1px solid alpha(@accent_color, 0.20);
                                  background-image: linear-gradient(115deg,
                                    alpha(@accent_color, 0.17), alpha(@accent_color, 0.035)); }
                .dashboard-hero-title { font-size: 27px; font-weight: 850;
                                        letter-spacing: -0.6px; }
                .dashboard-hero-copy { color: alpha(currentColor, 0.72); }
                .dashboard-hero-icon { color: @accent_color; }
                .dashboard-card { transition: background-color 150ms ease; }
                .dashboard-card:hover { background-color: alpha(@accent_color, 0.09); }
                .dashboard-card-icon { color: @accent_color; }
                .page-shell { background-color: alpha(currentColor, 0.025);
                              border: 1px solid alpha(currentColor, 0.08);
                              border-radius: 14px; }
                button { min-height: 40px; padding: 7px 14px; border-radius: 9px; }
                button.suggested-action { font-weight: 700; }
                .dashboard-card { padding: 20px 20px 26px 20px; min-height: 150px;
                                  border: 1px solid alpha(currentColor, 0.09);
                                  border-top: 3px solid alpha(@accent_color, 0.48);
                                  border-radius: 12px;
                                  background-color: alpha(currentColor, 0.065); }
                .dashboard-label { font-size: 12px; font-weight: 700;
                                   letter-spacing: 0.6px;
                                   color: alpha(currentColor, 0.68); }
                .dashboard-value { font-size: 23px; font-weight: 750;
                                   padding-bottom: 8px; }
                .dashboard-actions button { min-width: 132px; }
                .navigation-sidebar { padding: 8px 4px; }
                .navigation-sidebar row { border-radius: 9px; margin: 2px 4px;
                                          padding: 3px 5px; }
                .navigation-sidebar row:selected { background-color: alpha(@accent_color, 0.15);
                                                    color: @accent_color;
                                                    border-left: 3px solid @accent_color; }
                .navigation-sidebar row:hover:not(:selected) {
                    background-color: alpha(currentColor, 0.06);
                }
                .navigation-sidebar row label { font-weight: 550; }
                .settings-row { border: 1px solid alpha(currentColor, 0.06); }
            """
            app.style_provider.load_from_data((self.theme_css("Purple") + app.style_css).encode())
            Gtk.StyleContext.add_provider_for_display(self.get_display(), app.style_provider,
                                                      Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
        self.app = app
        self.pending_lock = threading.Lock()
        self.pending_frame = None
        self.frame_scheduled = False
        self.closing = False
        self.last_frame = None
        self.connection_history = ConnectionHistory()
        self.battery_history = BatteryHistory()
        self.live_test = None
        self.session_history = deque(maxlen=128)
        self.session_samples = deque(maxlen=600)
        self.session_started_at = time.time()
        self.session_packets = 0
        self.session_button_counts = {}
        self.session_previous_buttons = set()
        self.touchpad_trail = deque(maxlen=24)
        self.touchpad_range_tracker = TouchpadRangeTracker()
        self.touchpad_active = False
        self.last_output_event_count = 0
        self.output_event_lines = deque(maxlen=40)
        self._seen_output_events = set()
        self.feature_state_path = Path.home() / ".config" / "gearvr-control-center" / "feature-state.json"
        try:
            self.feature_state = load_feature_state(self.feature_state_path)
        except (OSError, ValueError, TypeError) as exc:
            self.feature_state = {"gesture_actions": {}, "app_profiles": {},
                                  "gamepad": {"enabled": False, "mode": "disabled",
                                              "sensitivity": 1.0, "deadzone": 0.12,
                                              "button_map": {"trigger": "south", "click": "east",
                                                             "home": "start", "back": "select",
                                                             "vol_up": "right_shoulder",
                                                             "vol_down": "left_shoulder"}}}
            print(f"Feature profile file ignored: {exc}", file=sys.stderr)
        self.virtual_gamepad = VirtualGamepad()
        self.gamepad_pressed = set()
        self.pre_app_profile_air = None
        self.pre_app_profile_gamepad = None
        self.last_profile_app = None
        self.last_profile_check = 0.0
        self.client = DesktopClient(self.queue_frame, self.queue_error)

        outer = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        outer.add_css_class("control-root")
        outer.set_margin_top(16)
        outer.set_margin_bottom(16)
        outer.set_margin_start(18)
        outer.set_margin_end(18)
        self.set_child(outer)

        header = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=16)
        header.add_css_class("app-header")
        header.set_valign(Gtk.Align.CENTER)
        outer.append(header)

        brand_icon = Gtk.Image.new_from_icon_name("video-display-symbolic")
        brand_icon.set_pixel_size(26)
        brand_icon.add_css_class("brand-mark")
        header.append(brand_icon)
        brand = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=3)
        brand.set_hexpand(True)
        header.append(brand)
        title = Gtk.Label(label="GVR Control Deck", xalign=0)
        title.add_css_class("app-title")
        brand.append(title)
        subtitle = Gtk.Label(label="CONTROLLER CONTROL  ·  CONFIGURATION", xalign=0)
        subtitle.add_css_class("dim-label")
        subtitle.add_css_class("app-subtitle")
        brand.append(subtitle)

        status_panel = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        status_panel.add_css_class("status-panel")
        status_panel.set_valign(Gtk.Align.CENTER)
        outer.append(status_panel)
        self.status_panel = status_panel
        self.status_icon = Gtk.Image.new_from_icon_name("network-offline-symbolic")
        self.status_icon.add_css_class("dashboard-card-icon")
        status_panel.append(self.status_icon)
        self.notice = Gtk.Label(label="Checking daemon…", xalign=0, wrap=True)
        self.notice.set_hexpand(True)
        self.notice.set_max_width_chars(0)
        status_panel.append(self.notice)

        controls = Gtk.Box(spacing=6)
        controls.set_valign(Gtk.Align.CENTER)
        header.append(controls)
        for action in ("start", "stop", "restart"):
            button = Gtk.Button(label=action.title())
            if action == "start":
                button.add_css_class("suggested-action")
            button.connect("clicked", lambda _b, a=action: self.control(a))
            controls.append(button)

        self.action_label = Gtk.Label(xalign=0, wrap=True)
        self.action_label.add_css_class("dim-label")
        outer.append(self.action_label)

        self.tabs = Navigation()
        self.tabs.set_vexpand(True)
        self.tabs.add_css_class("page-shell")
        outer.append(self.tabs)
        keys = Gtk.EventControllerKey()
        keys.connect("key-pressed", self.tabs.key_pressed)
        self.add_controller(keys)
        self.make_appearance_page()
        self.make_about_page()
        self.make_dashboard_page()
        self.telemetry = Gtk.Label(label="Waiting for controller telemetry.", xalign=0,
                                   yalign=0, wrap=True, selectable=True)
        self.telemetry.set_margin_top(12)
        self.telemetry.set_margin_start(12)
        page, box = self.page()
        box.append(self.telemetry)
        self.tabs.add_page(page, "Controller", "Live telemetry", "status sensors accelerometer gyro battery")
        self.make_session_page()
        self.make_event_log_page()
        self.make_air_page()
        self.make_calibration_guide_page()
        self.make_input_page()
        self.make_controller_illustration_page()
        self.make_feature_suite_pages()
        self.make_testing_page()
        self.connect("close-request", self.close_requested)
        self.client.start()


    @staticmethod
    def theme_css(theme):
        palettes = {
            "Purple": ("#a855f7", "#22c55e"),
            "Red": ("#ff334f", "#ff5268"),
            "Matrix AMOLED": ("#00ff66", "#00cc55"),
            "The Classic": ("#8b7bd8", "#62d8cf"),
        }
        if theme == "The Classic":
            return ""
        accent, success = palettes.get(theme, palettes["Purple"])
        css = f"@define-color accent_color {accent};\n@define-color success_color {success};\n"
        if theme == "Matrix AMOLED":
            css += """
                .control-root, .page-shell { background-color: #000000; }
                .dashboard-card, .status-panel, .settings-row {
                    background-color: #050b07; border-color: #123d22;
                }
                .dashboard-hero {
                    background-image: repeating-linear-gradient(90deg,
                        rgba(0,255,90,0.035) 0px, rgba(0,255,90,0.035) 1px,
                        transparent 1px, transparent 24px);
                    background-color: #010402;
                    border-color: #075b2a;
                }
                .app-title, .dashboard-value { color: #b5ffd0; }
            """
        elif theme == "The Classic":
            css += """
                .control-root { background-color: alpha(currentColor, 0.025); }
                .dashboard-hero { background-image: none; }
            """
        return css

    def apply_theme(self, theme):
        self.current_theme = theme
        self.app.style_provider.load_from_data(
            (self.theme_css(theme) + self.app.style_css).encode())
        path = os.path.expanduser("~/.config/gearvr-control-center/theme.json")
        try:
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(path, "w", encoding="utf-8") as stream:
                json.dump({"theme": theme}, stream)
        except OSError as exc:
            self.action_label.set_text(f"Theme changed, but preference could not be saved: {exc}")

    def make_appearance_page(self):
        page, box = self.page()
        self.tabs.add_page(page, "Settings", "Appearance", "theme colour purple red green matrix classic")
        box.append(Gtk.Label(label="Choose the dashboard colour scheme.", xalign=0, wrap=True))
        choices = ("Purple", "Red", "Matrix AMOLED", "The Classic")
        self.theme_picker = Gtk.DropDown.new_from_strings(choices)
        current = "Purple"
        path = os.path.expanduser("~/.config/gearvr-control-center/theme.json")
        try:
            with open(path, "r", encoding="utf-8") as stream:
                current = json.load(stream).get("theme", current)
        except (OSError, ValueError, TypeError):
            pass
        self.theme_picker.set_selected(choices.index(current) if current in choices else 0)
        self.theme_picker.connect("notify::selected",
                                  lambda picker, _param: self.apply_theme(choices[picker.get_selected()]))
        self.row(box, "Dashboard theme", self.theme_picker)
        box.append(Gtk.Label(
            label="Matrix AMOLED uses a true-black background with restrained green code styling. "
                  "The Classic keeps the original Gear VR Control Center appearance.",
            xalign=0, wrap=True))
        self.apply_theme(current)


    def make_about_page(self):
        page, box = self.page()
        self.tabs.add_page(page, "Settings", "About", "about version build commit update installed release")
        box.append(Gtk.Label(label=APP_NAME, xalign=0, css_classes=["title-1"]))
        box.append(Gtk.Label(
            label="Native desktop control center for the Samsung Gear VR Controller.",
            xalign=0, wrap=True))
        info = read_build_info()
        rows = (
            ("Application version", VERSION),
            ("Build", info.get("commit", "Development build")),
            ("Branch", info.get("branch", "Unknown")),
            ("Installed", info.get("installed", "Unknown")),
        )
        for label, value in rows:
            value_label = Gtk.Label(label=value, xalign=1, selectable=True)
            self.row(box, label, value_label)
        box.append(Gtk.Label(
            label="To update: pull the latest gui-redesign branch and run install-cachyos.sh again. "
                  "The build identifier above changes when a newer commit is installed.",
            xalign=0, wrap=True))
        links = Gtk.Button(label="Open GitHub repository")
        links.connect("clicked", lambda _button: Gio.AppInfo.launch_default_for_uri(
            "https://github.com/sikcx/smgearcontroller", None))
        box.append(links)

    def make_session_page(self):
        page, box = self.page()
        self.tabs.add_page(page, "Controller", "Session monitor",
                           "status update timing jitter button activity sensor history live rate export csv json")
        box.append(Gtk.Label(
            label="Live read-only statistics from the desktop status stream. Updates may be coalesced.",
            xalign=0, wrap=True))
        self.session_summary = {}
        for key, label in (
                ("packets", "Status updates observed"),
                ("retained", "Samples retained"),
                ("interval", "Average update interval"),
                ("jitter", "Update timing variation"),
                ("buttons", "Button presses this session"),
                ("battery", "Battery")):
            value = Gtk.Label(label="Waiting for telemetry", xalign=1)
            self.session_summary[key] = self.row(box, label, value)
        self.battery_trend_label = Gtk.Label(
            label="Battery trend · waiting for reported level changes", xalign=0, wrap=True)
        self.battery_trend_label.add_css_class("dim-label")
        box.append(self.battery_trend_label)
        self.connection_event_label = Gtk.Label(label="Waiting for connection event", xalign=1, wrap=True)
        self.row(box, "Last connection event", self.connection_event_label)
        reset_connection = Gtk.Button(label="Reset connection statistics")
        reset_connection.connect("clicked", self.reset_connection_history)
        box.append(reset_connection)
        self.session_button_readout = Gtk.Label(label="Button activity: —", xalign=0, wrap=True)
        box.append(self.session_button_readout)
        self.session_sensor_bars = {}
        for key, label in (("gyro_x", "Gyroscope X"), ("gyro_y", "Gyroscope Y"),
                           ("gyro_z", "Gyroscope Z"), ("accel_x", "Accelerometer X"),
                           ("accel_y", "Accelerometer Y"), ("accel_z", "Accelerometer Z")):
            bar = Gtk.ProgressBar(show_text=True)
            self.session_sensor_bars[key] = self.row(box, label, bar)
        self.session_note = Gtk.Label(
            label="Sensor values are raw controller counts, not calibrated physical units.",
            xalign=0, wrap=True)
        self.session_note.add_css_class("dim-label")
        box.append(self.session_note)
        export_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        self.session_copy_json = Gtk.Button(label="Copy session JSON")
        self.session_copy_json.connect("clicked", lambda _button: self.copy_session_report("json"))
        export_row.append(self.session_copy_json)
        self.session_copy_csv = Gtk.Button(label="Copy session CSV")
        self.session_copy_csv.connect("clicked", lambda _button: self.copy_session_report("csv"))
        export_row.append(self.session_copy_csv)
        clear_button = Gtk.Button(label="Reset capture")
        clear_button.connect("clicked", self.reset_session_capture)
        export_row.append(clear_button)
        box.append(export_row)
        self.session_export_note = Gtk.Label(
            label="Keeps the latest 600 status samples in memory. Copy a report before closing the app.",
            xalign=0, wrap=True)
        self.session_export_note.add_css_class("dim-label")
        box.append(self.session_export_note)

    def reset_connection_history(self, _button):
        history = self.connection_history.reset()
        self.dashboard_values["disconnects"].set_text("0")
        self.connection_event_label.set_text(history["last_reason"])
        self.action_label.set_text("Connection statistics reset.")

    def update_session_monitor(self, frame):
        now = time.monotonic()
        self.connection_event_label.set_text(self.connection_history.snapshot(now)["last_reason"])
        self.session_history.append(now)
        self.session_packets += 1
        imu = (frame.get("imu") or [{}])[-1]
        self.session_samples.append({
            "timestamp": time.time(),
            "state": str(frame.get("state", "unknown")),
            "rate": frame.get("rate"),
            "buttons": sorted(str(value) for value in (frame.get("buttons") or [])),
            "touch": frame.get("touch"),
            "gyro": imu.get("gyro"),
            "accel": imu.get("accel"),
        })
        buttons = set(frame.get("buttons") or [])
        for name in buttons - self.session_previous_buttons:
            self.session_button_counts[name] = self.session_button_counts.get(name, 0) + 1
        self.session_previous_buttons = buttons
        intervals = [(b - a) * 1000 for a, b in
                     zip(self.session_history, list(self.session_history)[1:]) if b > a]
        self.session_summary["packets"].set_text(str(self.session_packets))
        self.session_summary["retained"].set_text(str(len(self.session_samples)))
        if intervals:
            average = sum(intervals) / len(intervals)
            variance = sum((value - average) ** 2 for value in intervals) / len(intervals)
            self.session_summary["interval"].set_text(f"{average:.1f} ms")
            self.session_summary["jitter"].set_text(f"{variance ** 0.5:.1f} ms")
        self.session_summary["buttons"].set_text(str(sum(self.session_button_counts.values())))
        battery = frame.get("battery")
        if self.battery_history.add(battery, now=now):
            battery_report = self.battery_history.report()
            if battery_report["current"] is not None:
                trend = (f" · {battery_report['rate_percent_per_hour']:+.1f}%/h"
                         if battery_report["rate_percent_per_hour"] is not None
                         else " · collecting 5-minute trend")
                self.battery_trend_label.set_text(
                    f"Battery history · {battery_report['minimum']}–{battery_report['maximum']}%"
                    f" · change {battery_report['change_percent']:+d}%{trend}")
        self.session_summary["battery"].set_text(
            f"{battery}%" if isinstance(battery, (int, float)) and 0 <= battery <= 100
            else "Not reported by daemon")
        self.session_button_readout.set_text(
            "Button activity: " + (" · ".join(
                f"{name} {count}" for name, count in sorted(self.session_button_counts.items()))
                or "No presses observed"))
        sample = (frame.get("imu") or [{}])[-1]
        for axis, index in zip("xyz", range(3)):
            for prefix, field in (("gyro", "gyro"), ("accel", "accel")):
                values = sample.get(field)
                bar = self.session_sensor_bars[f"{prefix}_{axis}"]
                value = None
                if isinstance(values, (list, tuple)) and len(values) >= 3:
                    try:
                        candidate = float(values[index])
                        if math.isfinite(candidate):
                            value = candidate
                    except (TypeError, ValueError, OverflowError):
                        pass
                if value is not None:
                    fraction = max(0.0, min(1.0, (value + 32768.0) / 65535.0))
                    bar.set_fraction(fraction)
                    bar.set_text(f"{value:.0f}")
                else:
                    bar.set_fraction(0.0)
                    bar.set_text("—")

    def make_event_log_page(self):
        page, box = self.page()
        self.tabs.add_page(page, "Controller", "Output event log",
                           "button press release timestamp key events uinput history")
        box.append(Gtk.Label(
            label="Recent virtual input events emitted by the daemon. These are output events, "
                  "not a lossless record of every physical button packet.",
            xalign=0, wrap=True))
        actions = Gtk.Box(spacing=8)
        clear = Gtk.Button(label="Clear event history")
        clear.connect("clicked", self.clear_output_event_history)
        actions.append(clear)
        box.append(actions)
        self.output_event_view = Gtk.Label(
            label="Waiting for controller input events…", xalign=0, yalign=0,
            wrap=True, selectable=True)
        self.output_event_view.set_selectable(True)
        box.append(self.output_event_view)

    def update_output_event_log(self, frame):
        events = frame.get("events") or []
        if not isinstance(events, (list, tuple)):
            return
        for event in events:
            if not isinstance(event, (list, tuple)) or len(event) != 3:
                continue
            try:
                stamp, name, value = float(event[0]), str(event[1]), int(event[2])
                if not math.isfinite(stamp) or value not in (0, 1, 2):
                    continue
            except (TypeError, ValueError, OverflowError):
                continue
            # Keep only newly observed tail entries; the source history is bounded to 40.
            key = (stamp, name, value)
            if key in self._seen_output_events:
                continue
            self._seen_output_events.add(key)
            self.output_event_lines.append(
                f"{time.strftime('%H:%M:%S', time.localtime(stamp))}.{int((stamp % 1) * 1000):03d}  "
                f"{name:<22}  { {0: 'RELEASE', 1: 'PRESS', 2: 'REPEAT'}[value] }")
        if len(self._seen_output_events) > 160:
            self._seen_output_events = set(
                (float(item[0]), str(item[1]), int(item[2]))
                for item in events if isinstance(item, (list, tuple)) and len(item) == 3)
        self.output_event_view.set_text("\\n".join(self.output_event_lines) or
                                        "No virtual input events observed yet.")

    def clear_output_event_history(self, _button):
        self.output_event_lines.clear()
        self._seen_output_events.clear()
        self.output_event_view.set_text("Event history cleared. New events will appear here.")

    def reset_session_capture(self, _button):
        self.session_history.clear()
        self.session_samples.clear()
        self.battery_history.reset()
        self.battery_trend_label.set_text("Battery trend · waiting for reported level changes")
        self.session_started_at = time.time()
        self.session_packets = 0
        self.session_button_counts.clear()
        self.session_previous_buttons.clear()
        for key, label in (("packets", "0"), ("retained", "0"), ("interval", "—"), ("jitter", "—"),
                           ("buttons", "0"), ("battery", "Not reported by daemon")):
            self.session_summary[key].set_text(label)
        self.session_button_readout.set_text("Button activity: No presses observed")
        for bar in self.session_sensor_bars.values():
            bar.set_fraction(0.0)
            bar.set_text("—")
        self.action_label.set_text("Session capture reset.")

    def copy_session_report(self, output_format):
        if not self.session_samples:
            self.action_label.set_text("No session samples have been captured yet.")
            return
        from .session_report import render_session_csv, render_session_json
        samples = list(self.session_samples)
        if output_format == "csv":
            report = render_session_csv(samples)
        else:
            report = render_session_json(
                samples, started_at=self.session_started_at,
                observed_updates=self.session_packets,
                button_counts=self.session_button_counts)
        value = GObject.Value(str, report)
        provider = Gdk.ContentProvider.new_for_value(value)
        clipboard = self.get_display().get_clipboard()
        copied = clipboard.set_content(provider)
        self.action_label.set_text(
            f"Copied {len(samples)} session samples as {output_format.upper()}."
            if copied else "Could not copy the session report.")

    def make_dashboard_page(self):
        page, box = self.page()
        self.tabs.add_page(page, "Home", "Overview",
                           "dashboard summary connection controller packets battery touchpad gyro")
        hero = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=18)
        hero.add_css_class("dashboard-hero")
        hero.set_valign(Gtk.Align.CENTER)
        box.append(hero)
        hero_copy = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=7)
        hero_copy.set_hexpand(True)
        hero.append(hero_copy)
        eyebrow = Gtk.Label(label="GVR CONTROL DECK  /  GEAR VR", xalign=0)
        eyebrow.add_css_class("section-eyebrow")
        hero_copy.append(eyebrow)
        intro = Gtk.Label(label="Your controller.\nYour control.", xalign=0)
        intro.add_css_class("dashboard-hero-title")
        hero_copy.append(intro)
        hint = Gtk.Label(label="Live status, input activity and configuration in one place.",
                         xalign=0, wrap=True)
        hint.add_css_class("dashboard-hero-copy")
        hero_copy.append(hint)
        hero_icon = Gtk.Image.new_from_icon_name("input-gaming-symbolic")
        hero_icon.set_pixel_size(58)
        hero_icon.add_css_class("dashboard-hero-icon")
        hero.append(hero_icon)

        section = Gtk.Label(label="LIVE OVERVIEW", xalign=0)
        section.add_css_class("section-eyebrow")
        section.set_margin_top(8)
        box.append(section)
        grid = Gtk.Grid(column_spacing=14, row_spacing=14)
        grid.set_column_homogeneous(True)
        grid.set_margin_top(12)
        box.append(grid)
        self.dashboard_values = {}
        cards = (
            ("connection", "CONNECTION", "Checking…", "network-wireless-symbolic"),
            ("rate", "PACKETS / SEC", "—", "speedometer-symbolic"),
            ("address", "CONTROLLER ADDRESS", "—", "bluetooth-symbolic"),
            ("buttons", "BUTTONS PRESSED", "None", "input-gaming-symbolic"),
            ("touch", "TOUCHPAD", "—", "input-mouse-symbolic"),
            ("gyro", "GYROSCOPE", "—", "compass-symbolic"),
            ("uptime", "CONNECTION UPTIME", "—", "timer-symbolic"),
            ("disconnects", "DISCONNECTS THIS RUN", "0", "network-error-symbolic"),
        )
        for index, (key, label, initial, icon_name) in enumerate(cards):
            card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
            card.add_css_class("dashboard-card")
            card_header = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
            icon = Gtk.Image.new_from_icon_name(icon_name)
            icon.add_css_class("dashboard-card-icon")
            card_header.append(icon)
            caption = Gtk.Label(label=label, xalign=0)
            caption.add_css_class("dashboard-label")
            card_header.append(caption)
            card.append(card_header)
            value = Gtk.Label(label=initial, xalign=0, wrap=True)
            value.add_css_class("dashboard-value")
            value.set_selectable(True)
            card.append(value)
            grid.attach(card, index % 2, index // 2, 1, 1)
            self.dashboard_values[key] = value

        actions = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        actions.set_margin_top(12)
        actions.add_css_class("dashboard-actions")
        box.append(actions)
        for action in ("start", "stop", "restart"):
            button = Gtk.Button(label=action.title() + " daemon")
            if action == "start":
                button.add_css_class("suggested-action")
            button.connect("clicked", lambda _button, name=action: self.control(name))
            actions.append(button)

        self.dashboard_hint = Gtk.Label(
            label="Start the daemon, then wake your controller to see live readings.",
            xalign=0, wrap=True)
        self.dashboard_hint.add_css_class("dim-label")
        box.append(self.dashboard_hint)

    def update_dashboard(self, frame):
        values = self.dashboard_values
        state = str(frame.get("state", "unknown")).replace("_", " ").title()
        values["connection"].set_text(state)
        history = self.connection_history.update(state)
        seconds = int(history["uptime_seconds"])
        hours, remainder = divmod(seconds, 3600)
        minutes, seconds = divmod(remainder, 60)
        values["uptime"].set_text(f"{hours}h {minutes:02d}m {seconds:02d}s" if hours
                                  else f"{minutes}m {seconds:02d}s")
        values["disconnects"].set_text(str(history["disconnects"]))
        connected = state.casefold() == "connected"
        self.status_panel.remove_css_class("connected")
        self.status_panel.remove_css_class("disconnected")
        self.status_panel.add_css_class("connected" if connected else "disconnected")
        self.status_icon.set_from_icon_name(
            "network-wireless-symbolic" if connected else "network-offline-symbolic")
        values["rate"].set_text(f"{frame.get('rate', 0)}")
        values["address"].set_text(frame.get("address") or "—")
        values["buttons"].set_text(", ".join(frame.get("buttons") or []) or "None")
        touch = frame.get("touch")
        values["touch"].set_text(f"{touch[0]}, {touch[1]}" if touch else "Inactive")
        imu = (frame.get("imu") or [{}])[-1]
        gyro = imu.get("gyro")
        values["gyro"].set_text(", ".join(f"{axis.upper()} {gyro[i]:.1f}"
                                            for i, axis in enumerate("xyz"))
                                 if gyro and len(gyro) >= 3 else "Waiting for data")
        self.dashboard_hint.set_text(
            "Live readings are updating." if state.casefold() == "connected"
            else "Daemon is running; wake or reconnect the controller.")

    def make_controller_illustration_page(self):
        page, box = self.page()
        self.tabs.add_page(page, "Controller", "Controller diagram",
                           "live illustration physical buttons trigger home back volume touchpad")
        box.append(Gtk.Label(
            label="Button highlights reflect the latest daemon status frame. "
                  "This is an observed state view, not a packet-level hardware test.",
            xalign=0, wrap=True))
        self.controller_diagram = Gtk.DrawingArea()
        self.controller_diagram.set_content_width(620)
        self.controller_diagram.set_content_height(300)
        self.controller_diagram.set_hexpand(True)
        self.controller_diagram.set_draw_func(self.draw_controller_diagram)
        box.append(self.controller_diagram)
        self.controller_button_status = Gtk.Label(label="Waiting for controller state…", xalign=0)
        box.append(self.controller_button_status)

    def draw_controller_diagram(self, _area, cr, width, height, _data=None):
        buttons = set((self.last_frame or {}).get("buttons") or [])
        cr.set_source_rgba(.055, .065, .085, 1)
        cr.rectangle(0, 0, width, height)
        cr.fill()
        cr.set_line_width(2)
        # Simplified original top-down controller silhouette.
        cr.set_source_rgba(.28, .30, .36, 1)
        cr.move_to(width*.18, height*.25)
        cr.curve_to(width*.10, height*.28, width*.10, height*.70, width*.24, height*.78)
        cr.line_to(width*.76, height*.78)
        cr.curve_to(width*.90, height*.70, width*.90, height*.28, width*.82, height*.25)
        cr.close_path()
        cr.fill_preserve()
        cr.set_source_rgba(.55, .58, .66, .8)
        cr.stroke()
        layout = (
            ("vol_up", "VOL +", .25, .34), ("home", "HOME", .50, .32),
            ("back", "BACK", .50, .48), ("vol_down", "VOL −", .25, .62),
            ("trigger", "TRIGGER", .75, .34), ("click", "TOUCH CLICK", .75, .62))
        for key, label, x, y in layout:
            active = key in buttons
            cr.set_source_rgba(.50, .20, .85, .95) if active else cr.set_source_rgba(.12, .14, .19, 1)
            cr.arc(width*x, height*y, 25, 0, math.tau)
            cr.fill_preserve()
            cr.set_source_rgba(.90, .82, 1, 1) if active else cr.set_source_rgba(.68, .70, .76, 1)
            cr.stroke()
            cr.set_source_rgba(1, 1, 1, 1)
            cr.select_font_face("Sans", 0, 1)
            cr.set_font_size(10)
            ext = cr.text_extents(label)
            cr.move_to(width*x-ext.width/2, height*y+ext.height/2)
            cr.show_text(label)
        cr.set_source_rgba(.20, .24, .30, 1)
        cr.arc(width*.50, height*.68, 31, 0, math.tau)
        cr.fill()

    def make_feature_suite_pages(self):
        # Gesture editor stores allowlisted actions. Live execution remains gated
        # until physical touchpad contact/coordinate semantics are validated.
        gesture_page, gesture_box = self.page()
        self.tabs.add_page(gesture_page, "Input controls", "Gesture actions",
                           "tap hold swipe left right up down configure bind actions")
        gesture_box.append(Gtk.Label(
            label="Choose an action for each gesture. These bindings are saved locally; "
                  "live execution is not enabled until touchpad contact semantics are verified.",
            xalign=0, wrap=True))
        self.gesture_widgets = {}
        for gesture in GESTURES:
            picker = Gtk.DropDown.new_from_strings(list(GESTURE_ACTIONS))
            current = self.feature_state["gesture_actions"].get(gesture, "none")
            picker.set_selected(GESTURE_ACTIONS.index(current))
            self.gesture_widgets[gesture] = picker
            self.row(gesture_box, gesture.replace("-", " ").title(), picker)
        save_gestures = Gtk.Button(label="Save gesture bindings")
        save_gestures.connect("clicked", self.save_gesture_bindings)
        gesture_box.append(save_gestures)
        self.gesture_status = Gtk.Label(label="Gesture actions are stored but not yet active.", xalign=0, wrap=True)
        gesture_box.append(self.gesture_status)

        app_page, app_box = self.page()
        self.tabs.add_page(app_page, "Profiles", "Per-application profiles",
                           "application executable app id process auto profile switch steam game")
        app_box.append(Gtk.Label(
            label="Save the current Air Mouse settings against an application executable name. "
                  "Automatic detection currently works on X11 when xdotool is installed; "
                  "Wayland requires a supported window-identity portal.",
            xalign=0, wrap=True))
        self.app_id_entry = Gtk.Entry(placeholder_text="Executable name, e.g. steam")
        self.row(app_box, "Application ID", self.app_id_entry)
        self.app_profile_label = Gtk.Entry(placeholder_text="Profile label")
        self.row(app_box, "Profile label", self.app_profile_label)
        app_actions = Gtk.Box(spacing=8)
        detect = Gtk.Button(label="Detect active app")
        detect.connect("clicked", self.detect_active_app)
        save_app = Gtk.Button(label="Save current Air Mouse profile")
        save_app.connect("clicked", self.save_app_profile)
        app_actions.append(detect)
        app_actions.append(save_app)
        app_box.append(app_actions)
        self.app_profile_status = Gtk.Label(label="No application profile selected.", xalign=0, wrap=True)
        app_box.append(self.app_profile_status)
        self.app_profile_list = Gtk.Label(label="", xalign=0, wrap=True, selectable=True)
        app_box.append(self.app_profile_list)
        self.refresh_app_profile_list()

        game_page, game_box = self.page()
        self.tabs.add_page(game_page, "Input devices", "Virtual gamepad",
                           "uinput controller xbox gamepad opt in steam sdl")
        game_box.append(Gtk.Label(
            label="Experimental uinput gamepad. It creates a separate virtual device only "
                  "when you explicitly press Enable. While enabled, controller buttons map "
                  "to gamepad buttons and touchpad coordinates map to the left stick. "
                  "If the daemon stream drops, held buttons are released and sticks are centred.",
            xalign=0, wrap=True))
        self.gamepad_status = Gtk.Label(label="Virtual gamepad disabled.", xalign=0, wrap=True)
        game_box.append(self.gamepad_status)
        game_actions = Gtk.Box(spacing=8)
        enable = Gtk.Button(label="Enable virtual gamepad")
        enable.add_css_class("suggested-action")
        enable.connect("clicked", self.enable_virtual_gamepad)
        disable = Gtk.Button(label="Disable virtual gamepad")
        disable.connect("clicked", self.disable_virtual_gamepad)
        game_actions.append(enable)
        game_actions.append(disable)
        game_box.append(game_actions)

        game_box.append(Gtk.Label(label="Touchpad stick tuning", xalign=0,
                                  css_classes=["heading"]))
        gamepad_cfg = self.feature_state["gamepad"]
        self.gamepad_sensitivity = Gtk.Scale.new_with_range(
            Gtk.Orientation.HORIZONTAL, 0.1, 4.0, 0.1)
        self.gamepad_sensitivity.set_value(float(gamepad_cfg.get("sensitivity", 1.0)))
        self.gamepad_sensitivity.set_draw_value(True)
        self.row(game_box, "Stick sensitivity", self.gamepad_sensitivity)
        self.gamepad_deadzone = Gtk.Scale.new_with_range(
            Gtk.Orientation.HORIZONTAL, 0.0, 0.8, 0.01)
        self.gamepad_deadzone.set_value(float(gamepad_cfg.get("deadzone", 0.12)))
        self.gamepad_deadzone.set_draw_value(True)
        self.row(game_box, "Stick deadzone", self.gamepad_deadzone)
        self.gamepad_curve = Gtk.Scale.new_with_range(
            Gtk.Orientation.HORIZONTAL, 0.5, 2.5, 0.05)
        self.gamepad_curve.set_value(float(gamepad_cfg.get("response_curve", 1.0)))
        self.gamepad_curve.set_draw_value(True)
        self.row(game_box, "Response curve", self.gamepad_curve)
        self.gamepad_invert_x = Gtk.CheckButton(label="Invert horizontal axis")
        self.gamepad_invert_x.set_active(bool(gamepad_cfg.get("invert_x", False)))
        game_box.append(self.gamepad_invert_x)
        self.gamepad_invert_y = Gtk.CheckButton(label="Invert vertical axis")
        self.gamepad_invert_y.set_active(bool(gamepad_cfg.get("invert_y", False)))
        game_box.append(self.gamepad_invert_y)

        game_box.append(Gtk.Label(label="Button layout preset", xalign=0,
                                  css_classes=["heading"]))
        self.gamepad_preset_picker = Gtk.DropDown.new_from_strings(
            ["Default Xbox-style", "Nintendo-style", "Trigger-only"])
        gamepad_preset_row = Gtk.Box(spacing=8)
        gamepad_preset_row.set_hexpand(True)
        gamepad_preset_row.append(self.gamepad_preset_picker)
        apply_preset = Gtk.Button(label="Apply preset")
        apply_preset.connect("clicked", self.apply_gamepad_preset)
        gamepad_preset_row.append(apply_preset)
        game_box.append(gamepad_preset_row)

        game_box.append(Gtk.Label(label="Physical button mapping", xalign=0,
                                  css_classes=["heading"]))
        self.gamepad_map_widgets = {}
        self.gamepad_physical_labels = {
            "trigger": "Trigger", "click": "Touchpad click", "home": "Home",
            "back": "Back", "vol_up": "Volume up", "vol_down": "Volume down"}
        self.gamepad_targets = ("Unmapped", "south", "east", "west", "north",
                                "left_shoulder", "right_shoulder", "select",
                                "start", "left_stick", "right_stick")
        for physical, label in self.gamepad_physical_labels.items():
            picker = Gtk.DropDown.new_from_strings(list(self.gamepad_targets))
            current = gamepad_cfg.get("button_map", {}).get(physical)
            shown = "Unmapped" if current in (None, "none") else current
            picker.set_selected(self.gamepad_targets.index(shown)
                                if shown in self.gamepad_targets else 0)
            self.gamepad_map_widgets[physical] = picker
            self.row(game_box, label, picker)
        gamepad_config_actions = Gtk.Box(spacing=8)
        save_gamepad_config = Gtk.Button(label="Save gamepad settings")
        save_gamepad_config.connect("clicked", self.save_gamepad_settings)
        reset_gamepad_config = Gtk.Button(label="Restore default mappings")
        reset_gamepad_config.connect("clicked", self.reset_gamepad_mappings)
        gamepad_config_actions.append(save_gamepad_config)
        gamepad_config_actions.append(reset_gamepad_config)
        game_box.append(gamepad_config_actions)
        self.gamepad_live_label = Gtk.Label(
            label="Live test: enable the virtual device and move the touchpad or press a button.",
            xalign=0, wrap=True, selectable=True)
        game_box.append(self.gamepad_live_label)
        game_box.append(Gtk.Label(
            label="The virtual device is always closed when the desktop app exits. "
                  "It does not open Bluetooth or send commands to the physical controller.",
            xalign=0, wrap=True))

        integration_page, integration_box = self.page()
        self.tabs.add_page(integration_page, "Integration", "Steam & SDL",
                           "steam sdl gamepad compatibility diagnostics wayland x11")
        integration_box.append(Gtk.Label(
            label="Read-only environment checks. Detection does not guarantee that a game "
                  "will accept the virtual device; verify through Steam Input or an SDL gamepad tester.",
            xalign=0, wrap=True))
        self.integration_values = {}
        for key, label in (("steam", "Steam executable"), ("steamcmd", "SteamCMD"),
                           ("sdl2", "SDL2 development tools"), ("sdl3", "SDL3 development tools"),
                           ("session", "Desktop session"), ("display", "Display server"),
                           ("steam_runtime", "Steam runtime environment"),
                           ("sdl2_library", "SDL2 runtime library"),
                           ("sdl3_library", "SDL3 runtime library"),
                           ("uinput_writable", "Virtual gamepad device access")):
            value = Gtk.Label(label="Checking…", xalign=1, selectable=True)
            self.integration_values[key] = self.row(integration_box, label, value)
        refresh_integration = Gtk.Button(label="Refresh integration checks")
        refresh_integration.connect("clicked", self.refresh_integration_report)
        integration_box.append(refresh_integration)
        self.refresh_integration_report()

        bluetooth_page, bluetooth_box = self.page()
        self.tabs.add_page(bluetooth_page, "Controller", "Bluetooth recovery",
                           "bluetooth reconnect restart daemon connection stale recovery")
        bluetooth_box.append(Gtk.Label(
            label="The Python BLE daemon remains the sole owner of the physical connection. "
                  "Reconnect requests restart the owned daemon; they never create a second BLE client.",
            xalign=0, wrap=True))
        self.bluetooth_status = Gtk.Label(label="Waiting for daemon status…", xalign=0, wrap=True)
        bluetooth_box.append(self.bluetooth_status)
        reconnect = Gtk.Button(label="Request controller reconnect")
        reconnect.add_css_class("suggested-action")
        reconnect.connect("clicked", self.request_controller_reconnect)
        bluetooth_box.append(reconnect)
        bluetooth_box.append(Gtk.Label(
            label="If another service owns the daemon, its owner must perform the reconnect. "
                  "The app will not kill or adopt an external BLE process.",
            xalign=0, wrap=True))

        backup_page, backup_box = self.page()
        self.tabs.add_page(backup_page, "Settings", "Backup & restore",
                           "export import backup restore all settings calibration profiles json")
        backup_box.append(Gtk.Label(
            label="Export or restore the complete dashboard backup: settings, daemon config, "
                  "Air Mouse profiles, calibration and experimental feature profiles.",
            xalign=0, wrap=True))
        export_button = Gtk.Button(label="Export complete backup…")
        export_button.connect("clicked", self.choose_backup_export)
        import_button = Gtk.Button(label="Import backup…")
        import_button.connect("clicked", self.choose_backup_import)
        backup_box.append(export_button)
        backup_box.append(import_button)
        self.backup_status = Gtk.Label(label="Backups are local JSON files.", xalign=0, wrap=True)
        backup_box.append(self.backup_status)

    def save_gesture_bindings(self, _button):
        try:
            actions = {name: GESTURE_ACTIONS[picker.get_selected()]
                       for name, picker in self.gesture_widgets.items()}
            state = dict(self.feature_state, gesture_actions=actions)
            self.feature_state = save_feature_state(self.feature_state_path, state)
            self.gesture_status.set_text("Gesture bindings saved. Live execution remains disabled pending hardware validation.")
        except (OSError, ValueError, TypeError) as exc:
            self.gesture_status.set_text(f"Could not save gesture bindings: {exc}")

    def detect_active_app(self, _button):
        app_id = active_application_id()
        self.app_id_entry.set_text(app_id or "")
        self.app_profile_status.set_text(
            f"Detected active application: {app_id}" if app_id else
            "Active app detection unavailable. X11 + xdotool is required; Wayland intentionally reports unavailable.")

    def save_app_profile(self, _button):
        app_id = self.app_id_entry.get_text().strip()
        try:
            profiles = dict(self.feature_state["app_profiles"])
            profiles[app_id] = {"label": self.app_profile_label.get_text().strip(),
                                "air_mouse": self.current_air_values(),
                                "gesture_actions": self.feature_state["gesture_actions"],
                                "gamepad": self.feature_state["gamepad"]}
            self.feature_state = save_feature_state(
                self.feature_state_path, dict(self.feature_state, app_profiles=profiles))
            self.refresh_app_profile_list()
            self.app_profile_status.set_text(f"Saved profile for {app_id}.")
        except (OSError, ValueError, TypeError) as exc:
            self.app_profile_status.set_text(f"Could not save application profile: {exc}")

    def refresh_app_profile_list(self):
        profiles = self.feature_state.get("app_profiles", {})
        self.app_profile_list.set_text("\\n".join(
            f"{app_id} · {profile.get('label') or 'Unnamed'}"
            for app_id, profile in sorted(profiles.items())) or "No application profiles saved.")

    def apply_active_app_profile(self, frame):
        now = time.monotonic()
        if now - self.last_profile_check < 1.5:
            return
        self.last_profile_check = now
        app_id = active_application_id()
        if app_id == self.last_profile_app:
            return
        self.last_profile_app = app_id
        profile = self.feature_state.get("app_profiles", {}).get(app_id)
        try:
            if self.pre_app_profile_air is not None:
                save_air(self.pre_app_profile_air)
                self.pre_app_profile_air = None
            if self.pre_app_profile_gamepad is not None:
                self.feature_state = save_feature_state(
                    self.feature_state_path,
                    dict(self.feature_state, gamepad=self.pre_app_profile_gamepad))
                self.pre_app_profile_gamepad = None
            if profile:
                if profile.get("air_mouse"):
                    self.pre_app_profile_air = load_air()
                    save_air(profile["air_mouse"])
                if profile.get("gamepad"):
                    self.pre_app_profile_gamepad = dict(self.feature_state["gamepad"])
                    self.feature_state = save_feature_state(
                        self.feature_state_path,
                        dict(self.feature_state, gamepad=profile["gamepad"]))
                    self.refresh_gamepad_controls_from_state()
                self.app_profile_status.set_text(
                    f"Active application profile: {profile.get('label') or app_id}")
            elif app_id:
                self.app_profile_status.set_text(
                    f"No profile for {app_id}; restored previous Air Mouse and gamepad settings.")
        except (OSError, ValueError, TypeError) as exc:
            self.app_profile_status.set_text(f"Profile could not be applied: {exc}")

    def refresh_gamepad_controls_from_state(self):
        config = self.feature_state["gamepad"]
        self.gamepad_sensitivity.set_value(float(config.get("sensitivity", 1.0)))
        self.gamepad_deadzone.set_value(float(config.get("deadzone", 0.12)))
        self.gamepad_curve.set_value(float(config.get("response_curve", 1.0)))
        self.gamepad_invert_x.set_active(bool(config.get("invert_x", False)))
        self.gamepad_invert_y.set_active(bool(config.get("invert_y", False)))
        mapping = config.get("button_map", {})
        for physical, picker in self.gamepad_map_widgets.items():
            target = mapping.get(physical)
            shown = "Unmapped" if target in (None, "none") else target
            picker.set_selected(self.gamepad_targets.index(shown)
                                if shown in self.gamepad_targets else 0)

    def sync_virtual_gamepad(self, frame):
        if not self.virtual_gamepad.enabled:
            return
        config = self.feature_state["gamepad"]
        mapping = config.get("button_map", {})
        pressed = set(frame.get("buttons") or [])
        wanted = {pad for physical, pad in mapping.items()
                  if physical in pressed and pad not in (None, "none")}
        try:
            for button in sorted(self.gamepad_pressed - wanted):
                self.virtual_gamepad.write_button(button, False)
            for button in sorted(wanted - self.gamepad_pressed):
                self.virtual_gamepad.write_button(button, True)
            self.gamepad_pressed = wanted
            touch = frame.get("touch")
            axis_x, axis_y = touchpad_to_stick(
                touch, sensitivity=config.get("sensitivity", 1.0),
                deadzone=config.get("deadzone", 0.12),
                response_curve=config.get("response_curve", 1.0),
                invert_x=config.get("invert_x", False),
                invert_y=config.get("invert_y", False))
            self.virtual_gamepad.write_axis("left_x", axis_x)
            self.virtual_gamepad.write_axis("left_y", axis_y)
            if hasattr(self, "gamepad_live_label"):
                self.gamepad_live_label.set_text(
                    f"Live test · device: active · buttons: {', '.join(sorted(wanted)) or 'none'} · "
                    f"left stick: {axis_x}, {axis_y}")
        except (RuntimeError, OSError, ValueError, TypeError) as exc:
            self.virtual_gamepad.disable()
            self.gamepad_pressed.clear()
            self.gamepad_status.set_text(f"Gamepad output stopped safely: {exc}")

    def save_gamepad_settings(self, _button):
        try:
            current = dict(self.feature_state["gamepad"])
            current["sensitivity"] = self.gamepad_sensitivity.get_value()
            current["deadzone"] = self.gamepad_deadzone.get_value()
            current["response_curve"] = self.gamepad_curve.get_value()
            current["invert_x"] = self.gamepad_invert_x.get_active()
            current["invert_y"] = self.gamepad_invert_y.get_active()
            current["button_map"] = {
                physical: (None if picker.get_selected() == 0 else
                           self.gamepad_targets[picker.get_selected()])
                for physical, picker in self.gamepad_map_widgets.items()
            }
            state = dict(self.feature_state, gamepad=current)
            self.feature_state = save_feature_state(self.feature_state_path, state)
            self.gamepad_status.set_text(
                "Gamepad settings saved. Disable and re-enable the virtual device if a game cached its layout.")
        except (OSError, ValueError, TypeError) as exc:
            self.gamepad_status.set_text(f"Could not save gamepad settings: {exc}")

    def apply_gamepad_preset(self, _button):
        presets = {
            0: {"trigger": "south", "click": "east", "home": "start",
                "back": "select", "vol_up": "right_shoulder",
                "vol_down": "left_shoulder"},
            1: {"trigger": "east", "click": "south", "home": "start",
                "back": "select", "vol_up": "right_shoulder",
                "vol_down": "left_shoulder"},
            2: {"trigger": "south", "click": None, "home": "start",
                "back": "select", "vol_up": None, "vol_down": None},
        }
        mapping = presets.get(self.gamepad_preset_picker.get_selected(), presets[0])
        for physical, picker in self.gamepad_map_widgets.items():
            target = mapping[physical]
            shown = "Unmapped" if target is None else target
            picker.set_selected(self.gamepad_targets.index(shown))
        self.save_gamepad_settings(_button)

    def reset_gamepad_mappings(self, _button):
        defaults = {"trigger": "south", "click": "east", "home": "start",
                    "back": "select", "vol_up": "right_shoulder",
                    "vol_down": "left_shoulder"}
        for physical, picker in self.gamepad_map_widgets.items():
            target = defaults[physical]
            picker.set_selected(self.gamepad_targets.index(target))
        self.gamepad_sensitivity.set_value(1.0)
        self.gamepad_deadzone.set_value(0.12)
        self.gamepad_curve.set_value(1.0)
        self.gamepad_invert_x.set_active(False)
        self.gamepad_invert_y.set_active(False)
        self.save_gamepad_settings(_button)

    def enable_virtual_gamepad(self, _button):
        try:
            result = self.virtual_gamepad.enable()
            self.gamepad_pressed.clear()
            self.gamepad_status.set_text(
                f"Created: {result['name']} · touchpad → left stick; buttons → gamepad buttons.")
        except (RuntimeError, OSError) as exc:
            self.gamepad_status.set_text(f"Could not enable virtual gamepad: {exc}")

    def disable_virtual_gamepad(self, _button):
        try:
            self.virtual_gamepad.disable()
            self.gamepad_pressed.clear()
            self.gamepad_status.set_text("Virtual gamepad disabled and device closed.")
        except OSError as exc:
            self.gamepad_status.set_text(f"Gamepad close error: {exc}")

    def refresh_integration_report(self, _button=None):
        report = integration_report()
        for key, value in report.items():
            shown = ("Available" if value else "Not detected") if key in ("steam_runtime",) else (value or "Not found")
            self.integration_values[key].set_text(str(shown))

    def request_controller_reconnect(self, _button):
        self.bluetooth_status.set_text("Requesting restart through the existing daemon owner…")
        self.control("restart")

    def choose_backup_export(self, _button):
        chooser = Gtk.FileChooserNative.new("Export GVR Control Deck backup", self,
                                             Gtk.FileChooserAction.SAVE, "Export", "Cancel")
        chooser.set_current_name("gvr-control-deck-backup.json")
        chooser.connect("response", self.backup_export_response)
        chooser.show()

    def backup_export_response(self, chooser, response):
        if response != Gtk.ResponseType.ACCEPT:
            return
        file = chooser.get_file()
        path = file.get_path() if file else None
        if not path:
            self.backup_status.set_text("Choose a local file path.")
            return
        try:
            request = urllib.request.Request("http://127.0.0.1:8766/api/export")
            with urllib.request.urlopen(request, timeout=4) as response_stream:
                base = json.loads(response_stream.read())
            payload = make_backup(base.get("settings", {}), base.get("profiles", {}),
                                  base.get("calibration", {}), base.get("daemon_config", ""),
                                  self.feature_state["gesture_actions"],
                                  self.feature_state["app_profiles"],
                                  self.feature_state["gamepad"], self.current_theme)
            write_backup(path, payload)
            self.backup_status.set_text(f"Backup exported: {path}")
        except (OSError, ValueError, KeyError, TypeError, urllib.error.URLError) as exc:
            self.backup_status.set_text(f"Export failed: {exc}")

    def choose_backup_import(self, _button):
        chooser = Gtk.FileChooserNative.new("Import GVR Control Deck backup", self,
                                             Gtk.FileChooserAction.OPEN, "Import", "Cancel")
        chooser.connect("response", self.backup_import_response)
        chooser.show()

    def backup_import_response(self, chooser, response):
        if response != Gtk.ResponseType.ACCEPT:
            return
        file = chooser.get_file()
        path = file.get_path() if file else None
        if not path:
            self.backup_status.set_text("Choose a local backup file.")
            return
        try:
            payload = read_backup(path)
            legacy = {key: payload[key] for key in
                      ("settings", "profiles", "calibration", "daemon_config")}
            legacy["format"] = "gearvr-control-center-backup-v1"
            request = urllib.request.Request(
                "http://127.0.0.1:8766/api/import",
                data=json.dumps(legacy, allow_nan=False).encode("utf-8"),
                headers={"Content-Type": "application/json"}, method="POST")
            with urllib.request.urlopen(request, timeout=8) as response_stream:
                result = json.loads(response_stream.read())
            if not result.get("ok"):
                raise ValueError(result.get("error", "Backup restore was rejected"))
            self.feature_state = save_feature_state(self.feature_state_path, {
                "gesture_actions": payload.get("gesture_actions", {}),
                "app_profiles": payload.get("app_profiles", {}),
                "gamepad": payload.get("gamepad", {})})
            if payload.get("theme") in ("Purple", "Red", "Matrix AMOLED", "The Classic"):
                self.apply_theme(payload["theme"])
            self.backup_status.set_text(
                "Backup restored. Restart the daemon if prompted; imported profiles are now available.")
        except (OSError, ValueError, KeyError, TypeError, urllib.error.URLError) as exc:
            self.backup_status.set_text(f"Import failed: {exc}")

    def make_testing_page(self):
        page, box = self.page()
        self.test_page = self.tabs.add_page(page, "Diagnostics", "Live input test",
                                            "test buttons touchpad gyro scope report telemetry")
        self.tabs.on_change = self.test_page_selected
        box.append(Gtk.Label(label="Feature testing", xalign=0, css_classes=["title-2"]))
        box.append(Gtk.Label(label="Tests do not emit input. Existing enabled mappings remain active. "
                                  "Press each button, slowly swipe the pad and rotate the controller.",
                              xalign=0, wrap=True))
        controls = Gtk.Box(spacing=8)
        box.append(controls)
        self.test_start = Gtk.Button(label="Start live test")
        self.test_start.connect("clicked", self.start_test)
        controls.append(self.test_start)
        self.test_stop = Gtk.Button(label="Stop test")
        self.test_stop.connect("clicked", self.stop_test)
        controls.append(self.test_stop)
        self.test_copy = Gtk.Button(label="Copy report")
        self.test_copy.connect("clicked", self.copy_test_report)
        controls.append(self.test_copy)
        self.test_start.set_sensitive(False)
        self.test_stop.set_sensitive(False)
        self.test_copy.set_sensitive(False)
        self.test_summary = Gtk.Label(label="Connect a controller to begin.", xalign=0, wrap=True)
        box.append(self.test_summary)
        self.test_checks = {}
        for key, label in (("stream", "Telemetry stream"), ("buttons", "All six buttons"),
                           ("touchpad", "Touchpad sweep"), ("gyro", "Gyro variation")):
            self.test_checks[key] = self.row(box, label, Gtk.Label(label="Pending", xalign=1))
        self.button_readout = Gtk.Label(label="Buttons: —", xalign=0, wrap=True)
        box.append(self.button_readout)
        self.scope = {}
        for key, label in (("touch_x", "Touch X"), ("touch_y", "Touch Y"),
                           ("gyro_x", "Gyro X"), ("gyro_y", "Gyro Y"), ("gyro_z", "Gyro Z")):
            bar = Gtk.ProgressBar(show_text=True)
            self.scope[key] = self.row(box, label, bar)
        offline_page, box = self.page()
        self.tabs.add_page(offline_page, "Diagnostics", "Offline self-tests",
                           "test configuration validation gyro synthetic")
        box.append(Gtk.Label(label="Check local gyro calculations and settings validation.",
                             xalign=0, wrap=True))
        offline = Gtk.Button(label="Run offline self-tests")
        offline.connect("clicked", self.self_test)
        box.append(offline)
        self.offline_results = Gtk.Label(label="Offline checks do not access the controller or emit input.",
                                         xalign=0, wrap=True, selectable=True)
        box.append(self.offline_results)

        setup_title = Gtk.Label(label="First-run setup check", xalign=0,
                                css_classes=["title-3"])
        box.append(setup_title)
        box.append(Gtk.Label(
            label="Non-invasive checks for Python, BLE dependencies, BlueZ, desktop session "
                  "and the existing daemon. Nothing is installed, started or modified.",
            xalign=0, wrap=True))
        self.setup_results = Gtk.Label(label="Run the setup check to inspect this system.",
                                       xalign=0, wrap=True, selectable=True)
        box.append(self.setup_results)
        setup_refresh = Gtk.Button(label="Check setup readiness")
        setup_refresh.connect("clicked", self.refresh_setup_checks)
        box.append(setup_refresh)
        advanced = Gtk.Button(label="Generate controller health report")
        advanced.connect("clicked", self.generate_controller_report)
        box.append(advanced)
        report_actions = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        box.append(report_actions)
        self.copy_controller_report_button = Gtk.Button(label="Copy report")
        self.copy_controller_report_button.set_sensitive(False)
        self.copy_controller_report_button.connect("clicked", self.copy_controller_report)
        report_actions.append(self.copy_controller_report_button)
        self.controller_report_text = ""
        self.advanced_report = Gtk.Label(
            label="The report uses only telemetry already observed by this app. "
                  "Generate it to see findings and suggested next steps.",
            xalign=0, wrap=True, selectable=True)
        box.append(self.advanced_report)
        self.refresh_setup_checks()

    def generate_controller_report(self, _button=None):
        calibration = read_json(CALIBRATION, {})
        report = build_controller_report(
            self.last_frame or {}, list(self.session_samples), calibration)
        assessment = assess_controller_health(report)
        overall_labels = {
            "attention": "NEEDS ATTENTION",
            "limited_data": "LIMITED DATA",
            "looks_good": "LOOKS GOOD",
        }
        lines = [
            "GVR CONTROL DECK · CONTROLLER HEALTH REPORT",
            f"Application version: {VERSION}",
            "Assessment: " + overall_labels.get(assessment["overall"], "UNKNOWN"),
            f"Warnings: {assessment['warning_count']} · Information: {assessment['info_count']}",
            "",
            "ASSESSMENT FINDINGS",
        ]
        for finding in assessment["findings"]:
            lines.append(f"[{finding['level'].upper()}] {finding['title']}: {finding['detail']}")
        lines.extend(["", "30-POINT OBSERVED TELEMETRY"])
        for key, value in report.items():
            if isinstance(value, float):
                shown = f"{value:.2f}"
            elif value is None:
                shown = "Not available"
            elif isinstance(value, list):
                shown = ", ".join(value) if value else "None"
            else:
                shown = str(value)
            lines.append(f"{key.replace('_', ' ').title()}: {shown}")
        self.controller_report_text = "\n".join(lines)
        self.advanced_report.set_text(self.controller_report_text)
        self.copy_controller_report_button.set_sensitive(True)

    def copy_controller_report(self, _button=None):
        if not self.controller_report_text:
            self.action_label.set_text("Generate a controller report first.")
            return
        value = GObject.Value(str, self.controller_report_text)
        provider = Gdk.ContentProvider.new_for_value(value)
        clipboard = self.get_display().get_clipboard()
        self.action_label.set_text(
            "Controller report copied." if clipboard.set_content(provider)
            else "Could not copy controller report.")

    def refresh_setup_checks(self, _button=None):
        checks = collect_setup_checks(self.last_frame or {})
        lines = []
        for key, item in checks.items():
            status = ("READY" if item["ok"] else
                      "OPTIONAL" if key == "evdev" else "CHECK")
            lines.append(f"{status} · {key.replace('_', ' ').title()} — {item['detail']}")
        self.setup_results.set_text("\n".join(lines))

    def test_page_selected(self, number):
        if number == self.test_page:
            self.refresh_testing()

    def start_test(self, _button):
        try:
            self.live_test = LiveTest(self.last_frame or {})
            self.action_label.set_text("Live test started.")
        except ValueError as exc:
            self.action_label.set_text(str(exc))
        self.refresh_testing()

    def stop_test(self, _button):
        if self.live_test:
            self.live_test.stop()
        self.refresh_testing()

    def copy_test_report(self, _button):
        if self.live_test:
            value = GObject.Value(str, self.live_test.report_text())
            provider = Gdk.ContentProvider.new_for_value(value)
            clipboard = self.get_display().get_clipboard()
            self.action_label.set_text("Report copied." if clipboard.set_content(provider)
                                       else "Could not copy report.")

    def self_test(self, _button):
        results = run_self_tests()
        self.offline_results.set_text("\n".join(
            f"{'PASS' if passed else 'FAIL'} · {name}" for name, passed in results.items()))

    def refresh_testing(self):
        frame = self.last_frame or {}
        available = live_available(frame)
        active = self.live_test is not None and self.live_test.ended is None
        self.test_start.set_sensitive(available and not active)
        self.test_stop.set_sensitive(active)
        self.test_copy.set_sensitive(self.live_test is not None)
        if self.live_test:
            report = self.live_test.report()
            state = ("Interrupted" if report["interrupted"] else
                     "Running" if active else "Finished")
            self.test_summary.set_text(f"{state} · {report['seconds']} s · "
                                       f"{report['packets']} packets · {report['samples']} samples")
            for key, passed in report["checks"].items():
                self.test_checks[key].set_text("PASS" if passed else "Pending" if active else "Incomplete")
            self.button_readout.set_text("Press counts: " + " · ".join(
                f"{key} {report['button_presses'][key]}" for key in BUTTONS))
        elif not available:
            self.test_summary.set_text("Connect the bundled daemon to enable live tests.")
        else:
            self.test_summary.set_text("Ready for a live test.")
        touch = frame.get("touch")
        gyro = ((frame.get("imu") or [{}])[-1]).get("gyro")
        for key, value, low, high in (
                ("touch_x", touch[0] if touch else None, 0, 1023),
                ("touch_y", touch[1] if touch else None, 0, 1023),
                *[(f"gyro_{axis}", gyro[i] if gyro else None, -2500, 2500)
                  for i, axis in enumerate("xyz")]):
            bar = self.scope[key]
            bar.set_fraction(max(0., min(1., (value - low) / (high - low))) if value is not None else 0)
            bar.set_text(str(value) if value is not None else "—")

    @staticmethod
    def page():
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        box.set_margin_top(12)
        box.set_margin_bottom(12)
        box.set_margin_start(12)
        box.set_margin_end(12)
        scroll = Gtk.ScrolledWindow()
        scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        scroll.set_child(box)
        return scroll, box

    @staticmethod
    def row(box, label, widget):
        line = Gtk.Box(spacing=12)
        line.add_css_class("settings-row")
        text = Gtk.Label(label=label, xalign=0)
        text.set_hexpand(True)
        line.append(text)
        line.append(widget)
        box.append(line)
        return widget

    @staticmethod
    def spin(low, high, step, value):
        widget = Gtk.SpinButton.new_with_range(low, high, step)
        widget.set_value(value)
        widget.set_digits(2)
        return widget

    @staticmethod
    def combo(values, value):
        widget = Gtk.DropDown.new_from_strings([item.upper() if len(item) == 1 else item for item in values])
        widget.values = tuple(values)
        widget.set_selected(widget.values.index(value) if value in widget.values else 0)
        return widget

    def make_air_page(self):
        page, box = self.page()
        self.tabs.add_page(page, "Air mouse", "Sensitivity", "gyro motion speed smoothing deadzone acceleration")
        try:
            config = load_air()
        except (OSError, ValueError, TypeError) as exc:
            self.action_label.set_text(f"Air-mouse config error: {exc}")
            config = dict(AIR_DEFAULTS)
        self.air_widgets = {}
        self.air_live_status = Gtk.Label(label="Waiting for gyro telemetry", xalign=0, wrap=True)
        box.append(self.air_live_status)
        self.gyro_drift_monitor = GyroDriftMonitor(window=120)
        self.gyro_drift_summary = Gtk.Label(label="Drift estimate: collecting samples…", xalign=0, wrap=True)
        self.gyro_noise_summary = Gtk.Label(label="Noise estimate: —", xalign=0, wrap=True)
        box.append(self.gyro_drift_summary)
        box.append(self.gyro_noise_summary)
        drift_reset = Gtk.Button(label="Reset drift sample window")
        drift_reset.connect("clicked", self.reset_gyro_drift_monitor)
        box.append(drift_reset)
        box.append(Gtk.Label(
            label="Read-only rolling estimates from recent raw gyro samples. They do not change calibration or pointer movement.",
            xalign=0, wrap=True))
        self.air_live_bars = {}
        for axis in "xyz":
            bar = Gtk.ProgressBar(show_text=True)
            self.air_live_bars[axis] = self.row(box, f"Live gyro {axis.upper()}", bar)
        self.air_widgets["enabled"] = self.row(box, "Enable gyro mouse", Gtk.CheckButton())
        self.air_widgets["enabled"].set_active(config["enabled"])
        self.air_widgets["clutch_button"] = self.row(
            box, "Hold button to pause pointer motion",
            self.combo(("none", "trigger", "click", "home", "back", "vol_up", "vol_down"),
                       config.get("clutch_button", "none")))
        box.append(Gtk.Label(
            label="Motion clutch: hold the selected physical button to pause pointer movement. "
                  "The gyro timeline resets while held, preventing a cursor jump on release. "
                  "The button's normal mapping is otherwise unchanged.",
            xalign=0, wrap=True))
        for key, label, low, high, step in (
                ("sensitivity", "Master sensitivity", .05, 10, .05),
                ("x_sensitivity", "Horizontal sensitivity", .05, 10, .05),
                ("y_sensitivity", "Vertical sensitivity", .05, 10, .05),
                ("smoothing", "Smoothing", 0, .95, .05),
                ("deadzone", "Deadzone (raw counts)", 0, 80, 1),
                ("response_curve", "Response curve", .5, 2.5, .05),
                ("max_speed", "Maximum speed (px/s)", 100, 6000, 50)):
            self.air_widgets[key] = self.row(box, label, self.spin(low, high, step, config[key]))

        preset_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        preset_box.set_homogeneous(True)
        for label, values in (
                ("Precision", {"sensitivity": 0.8, "x_sensitivity": 1.0,
                               "y_sensitivity": 1.0, "response_curve": 1.25,
                               "max_speed": 1400, "deadzone": 14, "smoothing": 0.25}),
                ("Balanced", {"sensitivity": 1.4, "x_sensitivity": 1.0,
                              "y_sensitivity": 1.0, "response_curve": 0.9,
                              "max_speed": 2600, "deadzone": 8, "smoothing": 0.12}),
                ("Long reach", {"sensitivity": 2.2, "x_sensitivity": 1.0,
                                "y_sensitivity": 1.0, "response_curve": 0.65,
                                "max_speed": 4200, "deadzone": 5, "smoothing": 0.05})):
            preset = Gtk.Button(label=label)
            preset.connect("clicked", self.apply_air_preset, values, label)
            preset_box.append(preset)
        box.append(Gtk.Label(label="Quick tuning presets · choose one, then fine-tune below.",
                             xalign=0, wrap=True))
        box.append(preset_box)

        axes_page, axes_box = self.page()
        self.tabs.add_page(axes_page, "Air mouse", "Axes & calibration", "gyro invert horizontal vertical bias")
        for key, label in (("horizontal_axis", "Horizontal raw axis"), ("vertical_axis", "Vertical raw axis")):
            self.air_widgets[key] = self.row(axes_box, label, self.combo(("x", "y", "z"), config[key]))
        for key in ("invert_x", "invert_y"):
            self.air_widgets[key] = self.row(axes_box, "Invert " + key[-1].upper(), Gtk.CheckButton())
            self.air_widgets[key].set_active(config[key])
        air_actions = Gtk.Box(spacing=8)
        save = Gtk.Button(label="Save air-mouse settings")
        save.add_css_class("suggested-action")
        save.connect("clicked", self.save_air)
        reset_air = Gtk.Button(label="Reset to defaults")
        reset_air.connect("clicked", self.reset_air_settings)
        air_actions.append(save)
        air_actions.append(reset_air)
        box.append(air_actions)
        axes_save = Gtk.Button(label="Save air-mouse settings")
        axes_save.connect("clicked", self.save_air)
        axes_box.append(axes_save)
        calibrate = Gtk.Button(label="Calibrate gyro · hold controller still for 5 seconds")
        calibrate.connect("clicked", self.calibrate)
        axes_box.append(calibrate)
        self.make_profile_controls(box)

    def make_profile_controls(self, box):
        profiles_page, profiles_box = self.page()
        self.tabs.add_page(profiles_page, "Air mouse", "Profiles",
                           "save load delete named gyro settings game profiles")
        profiles_box.append(Gtk.Label(
            label="Save different gyro setups for desktop use, games or applications. "
                  "Profiles only change air-mouse settings; they do not alter daemon mappings.",
            xalign=0, wrap=True))
        self.profile_picker = Gtk.DropDown.new_from_strings(["No saved profiles"])
        self.profile_picker.values = ()
        self.row(profiles_box, "Saved profile", self.profile_picker)
        self.profile_name = Gtk.Entry(placeholder_text="Profile name")
        self.row(profiles_box, "Name", self.profile_name)
        actions = Gtk.Box(spacing=8)
        save = Gtk.Button(label="Save current settings")
        save.connect("clicked", self.save_named_profile)
        load = Gtk.Button(label="Load selected")
        load.connect("clicked", self.load_named_profile)
        delete = Gtk.Button(label="Delete selected")
        delete.connect("clicked", self.delete_named_profile)
        for button in (save, load, delete):
            actions.append(button)
        profiles_box.append(actions)
        self.refresh_profile_picker()

    def refresh_profile_picker(self, selected=None):
        try:
            profiles = load_profiles()
            names = tuple(sorted(profiles))
            self.profile_picker.set_model(Gtk.StringList.new(list(names) or ["No saved profiles"]))
            self.profile_picker.values = names
            if selected in names:
                self.profile_picker.set_selected(names.index(selected))
            elif names:
                self.profile_picker.set_selected(0)
            self.action_label.set_text(f"{len(names)} saved air-mouse profile(s).")
        except (OSError, ValueError, TypeError) as exc:
            self.profile_picker.set_model(Gtk.StringList.new(["Profiles unavailable"]))
            self.profile_picker.values = ()
            self.action_label.set_text(f"Profile error: {exc}")

    def apply_air_preset(self, _button, values, name):
        try:
            for key, value in values.items():
                widget = self.air_widgets.get(key)
                if isinstance(widget, Gtk.SpinButton):
                    widget.set_value(value)
            save_air(self.current_air_values())
            self.action_label.set_text(
                f"{name} preset applied and saved. Adjust sensitivity if the pointer still falls short.")
        except (OSError, ValueError, TypeError) as exc:
            self.action_label.set_text(f"Preset failed: {exc}")

    def current_air_values(self):
        values = {}
        for key, widget in self.air_widgets.items():
            if isinstance(widget, Gtk.CheckButton):
                values[key] = widget.get_active()
            elif isinstance(widget, Gtk.SpinButton):
                values[key] = widget.get_value()
            else:
                values[key] = widget.values[widget.get_selected()]
        return values

    def save_named_profile(self, _button):
        try:
            name = self.profile_name.get_text()
            save_profile(name, self.current_air_values())
            self.refresh_profile_picker(name.strip())
            self.action_label.set_text(f"Saved profile: {name.strip()}")
        except (OSError, ValueError, TypeError) as exc:
            self.action_label.set_text(f"Profile save failed: {exc}")

    def load_named_profile(self, _button):
        try:
            name = self.profile_picker.values[self.profile_picker.get_selected()]
            values = load_profiles()[name]
            for key, value in values.items():
                widget = self.air_widgets.get(key)
                if isinstance(widget, Gtk.CheckButton):
                    widget.set_active(value)
                elif isinstance(widget, Gtk.SpinButton):
                    widget.set_value(value)
                elif widget is not None:
                    widget.set_selected(widget.values.index(value))
            save_air(self.current_air_values())
            self.action_label.set_text(f"Loaded profile: {name}")
        except (OSError, ValueError, TypeError, KeyError, IndexError) as exc:
            self.action_label.set_text(f"Profile load failed: {exc}")

    def delete_named_profile(self, _button):
        try:
            name = self.profile_picker.values[self.profile_picker.get_selected()]
            delete_profile(name)
            self.refresh_profile_picker()
            self.action_label.set_text(f"Deleted profile: {name}")
        except (OSError, ValueError, TypeError, IndexError) as exc:
            self.action_label.set_text(f"Profile delete failed: {exc}")


    def make_calibration_guide_page(self):
        page, box = self.page()
        self.tabs.add_page(page, "Air mouse", "Calibration guide",
                           "guided gyro calibration stationary bias sensitivity axes")
        box.append(Gtk.Label(label="Set up a steady, predictable gyro pointer in three steps.",
                             xalign=0, wrap=True))
        for heading, detail in (
                ("1 · Prepare", "Connect the controller and place it on a stable, level surface. "
                                "Keep it still during the capture."),
                ("2 · Capture", "Collect five seconds of gyro and accelerometer samples. "
                                "The result is saved to your local calibration file."),
                ("3 · Tune", "Adjust sensitivity, smoothing, deadzone and axis selection. "
                             "Test small movements before relying on the pointer.")):
            title = Gtk.Label(label=heading, xalign=0)
            title.add_css_class("title-3")
            box.append(title)
            box.append(Gtk.Label(label=detail, xalign=0, wrap=True))
        capture = Gtk.Button(label="Start 5-second calibration")
        capture.add_css_class("suggested-action")
        capture.connect("clicked", self.calibrate)
        box.append(capture)
        self.calibration_progress = Gtk.ProgressBar(show_text=True)
        self.calibration_progress.set_fraction(0)
        self.calibration_progress.set_text("Ready")
        box.append(self.calibration_progress)
        self.calibration_progress_label = Gtk.Label(
            label="Calibration has not started.", xalign=0, wrap=True)
        box.append(self.calibration_progress_label)
        box.append(Gtk.Label(
            label="Calibration records sensor offsets; it does not prove the axis directions "
                  "or physical sensor units are correct.",
            xalign=0, wrap=True))

        history_title = Gtk.Label(label="Calibration history", xalign=0)
        history_title.add_css_class("title-3")
        box.append(history_title)
        box.append(Gtk.Label(
            label="Keep the last 10 successful captures. Select one to inspect its raw offsets "
                  "or restore it as the active calibration.",
            xalign=0, wrap=True))
        self.calibration_history_picker = Gtk.DropDown.new_from_strings(["No saved captures"])
        box.append(self.calibration_history_picker)
        self.calibration_history_detail = Gtk.Label(
            label="No calibration history yet.", xalign=0, wrap=True, selectable=True)
        box.append(self.calibration_history_detail)
        history_actions = Gtk.Box(spacing=8)
        refresh_history = Gtk.Button(label="Refresh history")
        refresh_history.connect("clicked", self.refresh_calibration_history)
        restore_history = Gtk.Button(label="Restore selected calibration")
        restore_history.connect("clicked", self.restore_selected_calibration)
        history_actions.append(refresh_history)
        history_actions.append(restore_history)
        box.append(history_actions)
        self.calibration_history_snapshots = []
        self.calibration_history_picker.connect(
            "notify::selected", self.show_calibration_history_detail)
        self.refresh_calibration_history()

    def refresh_calibration_history(self, _button=None):
        try:
            self.calibration_history_snapshots = load_calibration_history()
            labels = []
            for item in self.calibration_history_snapshots:
                stamp = time.strftime("%Y-%m-%d %H:%M:%S",
                                      time.localtime(item.get("updated", 0)))
                labels.append(f"{stamp} · {item['samples']} samples")
            if not labels:
                labels = ["No saved captures"]
            self.calibration_history_picker.set_model(
                Gtk.StringList.new(labels))
            self.calibration_history_picker.set_selected(0)
            self.show_calibration_history_detail()
        except (OSError, ValueError, TypeError) as exc:
            self.calibration_history_snapshots = []
            self.calibration_history_detail.set_text(
                f"Could not load calibration history: {exc}")

    def show_calibration_history_detail(self, *_args):
        index = self.calibration_history_picker.get_selected()
        if not self.calibration_history_snapshots or index >= len(self.calibration_history_snapshots):
            self.calibration_history_detail.set_text("No saved calibration captures.")
            return
        item = self.calibration_history_snapshots[index]
        gyro = item["gyroscope_offset"]
        accel = item["accelerometer_offset"]
        quality = item.get("stationary_quality", {})
        spreads = []
        if isinstance(quality, dict):
            for sensor in ("gyroscope_raw", "accelerometer_raw"):
                axes = quality.get(sensor, {})
                if isinstance(axes, dict):
                    spreads.extend(float(value.get("p90_deviation", 0))
                                   for value in axes.values() if isinstance(value, dict))
        spread_text = (f"max P90 spread {max(spreads):.2f} raw counts"
                       if spreads else "quality summary unavailable")
        self.calibration_history_detail.set_text(
            f"Gyro offset · X {gyro['x']:.2f}  Y {gyro['y']:.2f}  Z {gyro['z']:.2f}\n"
            f"Accel offset · X {accel['x']:.2f}  Y {accel['y']:.2f}  Z {accel['z']:.2f}\n"
            f"Stationary check · {spread_text}")

    def restore_selected_calibration(self, _button):
        index = self.calibration_history_picker.get_selected()
        try:
            restored = restore_calibration_snapshot(index)
            self.calibration_progress_label.set_text(
                f"Restored calibration from {restored['samples']} samples. "
                "Recheck pointer drift before using it.")
            self.action_label.set_text("Previous calibration restored.")
        except (OSError, ValueError, TypeError) as exc:
            self.calibration_progress_label.set_text(
                f"Could not restore calibration: {exc}")

    def make_input_page(self):
        page, box = self.page()
        self.tabs.add_page(page, "Input controls", "Touchpad", "pointer mouse speed acceleration smoothing invert live visualizer")
        self.input_widgets = {}
        box.append(Gtk.Label(label="LIVE TOUCHPAD", xalign=0, css_classes=["title-2"]))
        self.touchpad_preview = Gtk.DrawingArea()
        self.touchpad_preview.set_content_width(480)
        self.touchpad_preview.set_content_height(250)
        self.touchpad_preview.set_hexpand(True)
        self.touchpad_preview.set_draw_func(self.draw_touchpad_preview)
        box.append(self.touchpad_preview)
        self.touchpad_readout = Gtk.Label(label="Touch inactive · X — · Y —", xalign=0)
        self.touchpad_range_readout = Gtk.Label(
            label="Observed range · waiting for touch samples", xalign=0, wrap=True)
        self.touchpad_range_readout.add_css_class("dim-label")
        touch_actions = Gtk.Box(spacing=8)
        clear_trail = Gtk.Button(label="Clear movement trail")
        clear_trail.connect("clicked", self.clear_touchpad_trail)
        reset_touch = Gtk.Button(label="Reset touchpad defaults")
        reset_touch.connect("clicked", self.reset_touchpad_settings)
        touch_actions.append(clear_trail)
        touch_actions.append(reset_touch)
        box.append(self.touchpad_readout)
        box.append(self.touchpad_range_readout)
        box.append(touch_actions)
        try:
            config = input_config.read_settings(DAEMON_CONFIG)
        except (OSError, ValueError) as exc:
            self.action_label.set_text(f"Config error: {exc}")
            return
        tuning = Gtk.Box(spacing=8)
        for label, speed, acceleration, smoothing in (
                ("Precision", 0.75, 1.0, 0.65),
                ("Balanced", 1.0, 1.35, 0.5),
                ("Fast", 1.8, 1.8, 0.3),
                ("Raw", 1.0, 1.0, 0.0)):
            preset = Gtk.Button(label=label)
            preset.connect("clicked", self.apply_touchpad_preset,
                           {"speed": speed, "acceleration": acceleration, "smoothing": smoothing}, label)
            tuning.append(preset)
        box.append(Gtk.Label(label="Quick feel presets", xalign=0))
        box.append(tuning)
        for key, label, low, high, step in (
                ("speed", "Touchpad speed", .05, 10, .05),
                ("acceleration", "Touchpad acceleration", 1, 3, .05),
                ("smoothing", "Touchpad smoothing", 0, .95, .05)):
            self.input_widgets[("pointer", key)] = self.row(box, label, self.spin(low, high, step, config["pointer"][key]))
        scroll_page, scroll_box = self.page()
        self.tabs.add_page(scroll_page, "Input controls", "Scrolling", "scroll wheel natural modifier")
        buttons_page, buttons_box = self.page()
        self.tabs.add_page(buttons_page, "Input controls", "Button mapping", "trigger click home back volume keyboard keys")
        for section, keys in (("pointer", ("invert_x", "invert_y")),
                              ("features", ("touchpad", "buttons", "scroll")),
                              ("scroll", ("natural",))):
            for key in keys:
                widget = Gtk.CheckButton()
                widget.set_active(config[section][key])
                target = scroll_box if section == "scroll" or key == "scroll" else buttons_box if key == "buttons" else box
                self.input_widgets[(section, key)] = self.row(target, section.title() + " · " + key, widget)
        scroll_presets = Gtk.Box(spacing=8)
        for label, speed in (("Slow", 0.6), ("Normal", 1.0), ("Fast", 1.8)):
            preset = Gtk.Button(label=label)
            preset.connect("clicked", self.apply_scroll_preset, speed, label)
            scroll_presets.append(preset)
        scroll_box.append(Gtk.Label(label="Scroll speed presets", xalign=0))
        scroll_box.append(scroll_presets)
        self.input_widgets[("scroll", "speed")] = self.row(
            scroll_box, "Scroll speed", self.spin(.05, 10, .05, config["scroll"]["speed"]))
        self.input_widgets[("scroll", "modifier")] = self.row(
            scroll_box, "Scroll modifier", self.combo(("trigger", "click", "home", "back", "vol_up", "vol_down"),
                                              config["scroll"]["modifier"]))
        for key, value in config["buttons"].items():
            entry = Gtk.Entry()
            entry.set_text(value)
            entry.set_tooltip_text("Evdev key names joined by +, or none")
            self.input_widgets[("buttons", key)] = self.row(buttons_box, "Button · " + key, entry)
        for target in (box, scroll_box, buttons_box):
            save = Gtk.Button(label="Save input settings")
            save.connect("clicked", self.save_input)
            target.append(save)
            target.append(Gtk.Label(label="Restart the daemon to apply input changes.", xalign=0, wrap=True))

    def draw_touchpad_preview(self, _area, cr, width, height, _data=None):
        cr.set_source_rgba(0.035, 0.045, 0.06, 1.0)
        cr.rectangle(0, 0, width, height)
        cr.fill()
        cr.set_line_width(1)
        cr.set_source_rgba(0.55, 0.58, 0.65, 0.22)
        for fraction in (0.25, 0.5, 0.75):
            cr.move_to(width * fraction, 0)
            cr.line_to(width * fraction, height)
            cr.move_to(0, height * fraction)
            cr.line_to(width, height * fraction)
        cr.stroke()
        cr.set_source_rgba(0.65, 0.68, 0.76, 0.55)
        cr.rectangle(1, 1, max(0, width - 2), max(0, height - 2))
        cr.stroke()
        points = list(self.touchpad_trail)
        if len(points) > 1:
            cr.set_line_width(2.5)
            cr.set_source_rgba(0.55, 0.32, 0.95, 0.8)
            for index, (x, y) in enumerate(points):
                px, py = x / 1023 * width, y / 1023 * height
                if index == 0:
                    cr.move_to(px, py)
                else:
                    cr.line_to(px, py)
            cr.stroke()
        if points:
            x, y = points[-1]
            px, py = x / 1023 * width, y / 1023 * height
            cr.set_source_rgba(0.72, 0.45, 1.0, 0.24)
            cr.arc(px, py, 13, 0, math.tau)
            cr.fill()
            cr.set_source_rgba(0.88, 0.76, 1.0, 1.0)
            cr.arc(px, py, 5, 0, math.tau)
            cr.fill()

    def update_touchpad_range_readout(self):
        report = self.touchpad_range_tracker.snapshot()
        if not report["count"]:
            self.touchpad_range_readout.set_text("Observed range · waiting for touch samples")
            return
        x, y = report["x"], report["y"]
        self.touchpad_range_readout.set_text(
            f"Observed range · X {x['minimum']:.0f}–{x['maximum']:.0f} "
            f"({x['coverage_percent']:.1f}%) · "
            f"Y {y['minimum']:.0f}–{y['maximum']:.0f} "
            f"({y['coverage_percent']:.1f}%) · {report['count']} UI samples")
 
    def update_air_mouse_monitor(self, frame):
        imu = (frame.get("imu") or [{}])[-1]
        gyro = imu.get("gyro")
        if not isinstance(gyro, (list, tuple)) or len(gyro) < 3:
            self.air_live_status.set_text("Waiting for gyro telemetry")
            return
        try:
            values = [float(value) for value in gyro[:3]]
        except (TypeError, ValueError):
            self.air_live_status.set_text("Gyro telemetry is invalid")
            return
        if not all(math.isfinite(value) for value in values):
            self.air_live_status.set_text("Gyro telemetry is non-finite")
            return
        for axis, value in zip("xyz", values):
            bar = self.air_live_bars[axis]
            bar.set_fraction(max(0.0, min(1.0, (value + 2500.0) / 5000.0)))
            bar.set_text(f"{value:+.1f}")
        magnitude = math.sqrt(sum(value * value for value in values))
        self.gyro_drift_monitor.add(values)
        report = self.gyro_drift_monitor.report()
        if report["mean"] is not None:
            mean = report["mean"]
            sigma = report["sigma"]
            self.gyro_drift_summary.set_text(
                "Drift estimate (raw): "
                + " · ".join(f"{axis.upper()} {value:+.1f}" for axis, value in zip("xyz", mean))
                + f" · magnitude {report['magnitude']:.1f}")
            self.gyro_noise_summary.set_text(
                "Noise σ (raw): "
                + " · ".join(f"{axis.upper()} {value:.1f}" for axis, value in zip("xyz", sigma))
                + f" · {report['quality']} · {report['samples']} samples")
        air_values = self.current_air_values()
        enabled = air_values.get("enabled", False)
        clutch = air_values.get("clutch_button", "none")
        clutch_held = clutch != "none" and clutch in (frame.get("buttons") or [])
        clutch_state = " · MOTION PAUSED" if clutch_held else ""
        self.air_live_status.set_text(
            f"Gyro {'active' if magnitude > 1.0 else 'steady'} · magnitude {magnitude:.1f} · "
            f"Air Mouse {'enabled' if enabled else 'disabled'}{clutch_state}")

    def reset_gyro_drift_monitor(self, _button):
        self.gyro_drift_monitor.reset()
        self.gyro_drift_summary.set_text("Drift estimate: collecting samples…")
        self.gyro_noise_summary.set_text("Noise estimate: —")
        self.action_label.set_text("Gyro drift sample window reset.")

    def clear_touchpad_trail(self, _button):
        self.touchpad_trail.clear()
        self.touchpad_range_tracker.reset()
        self.touchpad_range_readout.set_text("Observed range · waiting for touch samples")
        self.touchpad_preview.queue_draw()
        self.action_label.set_text("Touchpad trail and observed range reset.")

    def reset_touchpad_settings(self, _button):
        try:
            defaults = dict(input_config.DEFAULTS["pointer"])
            input_config.update_settings(DAEMON_CONFIG, {"pointer": defaults})
            for key, value in defaults.items():
                widget = self.input_widgets.get(("pointer", key))
                if isinstance(widget, Gtk.SpinButton):
                    widget.set_value(value)
                elif isinstance(widget, Gtk.CheckButton):
                    widget.set_active(value)
            self.action_label.set_text("Touchpad settings reset. Restart the daemon to apply them.")
        except (OSError, ValueError, TypeError) as exc:
            self.action_label.set_text(f"Touchpad reset failed: {exc}")

    def apply_scroll_preset(self, _button, speed, name):
        try:
            input_config.update_settings(DAEMON_CONFIG, {"scroll": {"speed": speed}})
            self.input_widgets[("scroll", "speed")].set_value(speed)
            self.action_label.set_text(f"{name} scrolling saved. Restart the daemon to apply it.")
        except (OSError, ValueError, TypeError) as exc:
            self.action_label.set_text(f"Scroll preset failed: {exc}")

    def reset_air_settings(self, _button):
        try:
            save_air(dict(AIR_DEFAULTS))
            for key, value in AIR_DEFAULTS.items():
                widget = self.air_widgets.get(key)
                if isinstance(widget, Gtk.CheckButton):
                    widget.set_active(value)
                elif isinstance(widget, Gtk.SpinButton):
                    widget.set_value(value)
                elif widget is not None:
                    widget.set_selected(widget.values.index(value))
            self.action_label.set_text("Air-mouse settings reset to defaults.")
        except (OSError, ValueError, TypeError) as exc:
            self.action_label.set_text(f"Air-mouse reset failed: {exc}")

    def apply_touchpad_preset(self, _button, values, name):
        try:
            input_config.update_settings(DAEMON_CONFIG, {"pointer": values})
            for key, value in values.items():
                self.input_widgets[("pointer", key)].set_value(value)
            self.action_label.set_text(
                f"{name} touchpad preset saved. Restart the daemon to apply it.")
        except (OSError, ValueError, TypeError) as exc:
            self.action_label.set_text(f"Touchpad preset failed: {exc}")

    def save_air(self, _button):
        try:
            save_air(self.current_air_values())
            self.action_label.set_text("Air-mouse settings saved.")
        except (OSError, ValueError, TypeError) as exc:
            self.action_label.set_text(f"Save failed: {exc}")

    def save_input(self, _button):
        changes = {}
        for (section, key), widget in self.input_widgets.items():
            if isinstance(widget, Gtk.CheckButton):
                value = widget.get_active()
            elif isinstance(widget, Gtk.SpinButton):
                value = widget.get_value()
            elif isinstance(widget, Gtk.DropDown):
                value = widget.values[widget.get_selected()]
            else:
                value = widget.get_text()
            changes.setdefault(section, {})[key] = value
        try:
            input_config.update_settings(DAEMON_CONFIG, changes)
            self.action_label.set_text("Input settings saved. Restart the daemon to apply them.")
        except (OSError, ValueError, TypeError) as exc:
            self.action_label.set_text(f"Save failed: {exc}")

    def control(self, action):
        self.action_label.set_text(action.title() + " requested…")
        self.client.action(action, lambda result: GLib.idle_add(self.show_result, result))

    def update_calibration_progress(self, progress):
        elapsed = min(5.0, max(0.0, 5.0 - progress.get("remaining", 5.0)))
        self.calibration_progress.set_fraction(elapsed / 5.0)
        self.calibration_progress.set_text(f"Capturing · {elapsed:.1f} / 5.0 s")
        self.calibration_progress_label.set_text(
            f"Unique samples collected: {progress.get('samples', 0)}. Keep the controller still.")
        return False

    def calibrate(self, _button):
        self.calibration_progress.set_fraction(0)
        self.calibration_progress.set_text("Starting…")
        self.calibration_progress_label.set_text("Hold the controller still on a stable surface.")
        self.action_label.set_text("Calibration capture started…")
        self.client.calibrate(
            lambda result: GLib.idle_add(self.show_result, result),
            progress_callback=lambda progress: GLib.idle_add(
                self.update_calibration_progress, progress))

    def show_result(self, result):
        if self.closing:
            return False
        message = result.get("message", "Unknown result")
        self.action_label.set_text(message)
        if hasattr(self, "calibration_progress") and (
                "calibration" in message.casefold() or "sample" in message.casefold()):
            if result.get("ok"):
                self.calibration_progress.set_fraction(1.0)
                self.calibration_progress.set_text("Complete")
            else:
                self.calibration_progress.set_fraction(0.0)
                self.calibration_progress.set_text("Not completed")
            self.calibration_progress_label.set_text(message)
            if result.get("ok") and hasattr(self, "calibration_history_picker"):
                self.refresh_calibration_history()
        if hasattr(self, "bluetooth_status") and ("restart" in message.casefold()
                                                   or "daemon" in message.casefold()):
            self.bluetooth_status.set_text(message)
        return False

    def queue_frame(self, frame):
        with self.pending_lock:
            self.pending_frame = frame
            if self.frame_scheduled:
                return
            self.frame_scheduled = True
        GLib.idle_add(self.render_frame)

    def queue_error(self, error):
        GLib.idle_add(self.show_error, error)

    def show_error(self, error):
        if not self.closing:
            self.notice.set_text("Daemon unavailable · " + error)
            history = self.connection_history.stream_error(error)
            self.dashboard_values["uptime"].set_text("Offline")
            self.dashboard_values["disconnects"].set_text(str(history["disconnects"]))
            self.connection_event_label.set_text(history["last_reason"])
            self.status_panel.remove_css_class("connected")
            self.status_panel.add_css_class("disconnected")
            self.status_icon.set_from_icon_name("network-offline-symbolic")
            self.telemetry.set_text("Waiting for controller telemetry.")
            self.dashboard_values["connection"].set_text("Unavailable")
            self.dashboard_hint.set_text(error)
            self.last_frame = None
            # A dropped event stream must never leave virtual buttons held.
            # Release every observed press and centre both sticks immediately.
            try:
                if self.virtual_gamepad.enabled:
                    for button in sorted(self.gamepad_pressed):
                        self.virtual_gamepad.write_button(button, False)
                    self.virtual_gamepad.write_axis("left_x", 0)
                    self.virtual_gamepad.write_axis("left_y", 0)
                    self.virtual_gamepad.write_axis("right_x", 0)
                    self.virtual_gamepad.write_axis("right_y", 0)
            except (RuntimeError, OSError, ValueError, TypeError):
                self.virtual_gamepad.disable()
            finally:
                self.gamepad_pressed.clear()
            if self.live_test:
                self.live_test.update({"state": "unavailable"})
            if self.tabs.get_current_page() == self.test_page:
                self.refresh_testing()
        return False

    def render_frame(self):
        with self.pending_lock:
            frame = self.pending_frame
            self.frame_scheduled = False
        if self.closing or not frame:
            return False
        self.last_frame = frame
        self.apply_active_app_profile(frame)
        self.sync_virtual_gamepad(frame)
        self.update_dashboard(frame)
        if hasattr(self, "controller_diagram"):
            self.controller_diagram.queue_draw()
            self.controller_button_status.set_text(
                "Pressed: " + (", ".join(frame.get("buttons") or []) or "none"))
        if hasattr(self, "bluetooth_status"):
            self.bluetooth_status.set_text(
                f"Daemon: {frame.get('owner', 'unknown')} · Controller: {frame.get('state', 'unknown')} · "
                f"Rate: {frame.get('rate', 0)} packets/s")
        self.update_session_monitor(frame)
        self.update_output_event_log(frame)
        touch = frame.get("touch")
        if isinstance(touch, (list, tuple)) and len(touch) >= 2:
            try:
                raw_point = (float(touch[0]), float(touch[1]))
                if not self.touchpad_range_tracker.add(raw_point):
                    raise ValueError("Touch coordinates are outside the supported range")
                point = raw_point
                if not self.touchpad_active:
                    self.touchpad_trail.clear()
                self.touchpad_active = True
                self.touchpad_trail.append(point)
                self.touchpad_readout.set_text(
                    f"Finger detected · X {point[0]:.0f} / 1023 · Y {point[1]:.0f} / 1023")
                self.update_touchpad_range_readout()
            except (TypeError, ValueError, OverflowError):
                self.touchpad_active = False
                self.touchpad_readout.set_text("Touch data unavailable or out of range")
        else:
            self.touchpad_active = False
            self.touchpad_readout.set_text("Touch inactive · move a finger on the controller pad")
        self.touchpad_preview.queue_draw()
        self.update_air_mouse_monitor(frame)
        if self.live_test and self.live_test.ended is None:
            self.live_test.update(frame)
            if not self.live_test.interrupted and all(self.live_test.results()["checks"].values()):
                self.live_test.stop()
        if self.tabs.get_current_page() == self.test_page:
            self.refresh_testing()
        state = frame.get("state", "unknown")
        output = frame.get("desktop_output") or {}
        error = output.get("error") or output.get("keyboard_error") or (output.get("gyro") or {}).get("error")
        self.notice.set_text(f"Daemon {frame.get('owner', 'unknown')} · Controller {state}"
                             + (f" · Input output: {error}" if error else ""))
        imu = (frame.get("imu") or [{}])[-1]
        text = (f"Address: {frame.get('address') or '—'}\n"
                f"Packets/s: {frame.get('rate', 0)}\n"
                f"Buttons: {', '.join(frame.get('buttons') or []) or 'None'}\n"
                f"Touch: {frame.get('touch') or '—'}\n"
                f"Accelerometer raw: {imu.get('accel', '—')}\n"
                f"Gyroscope raw: {imu.get('gyro', '—')}")
        if self.telemetry.get_text() != text:
            self.telemetry.set_text(text)
        return False

    def close_requested(self, _window):
        self.closing = True
        self.client.close()
        try:
            self.virtual_gamepad.disable()
            self.gamepad_pressed.clear()
        except OSError:
            pass
        return False


class ControlApplication(Gtk.Application):
    def __init__(self):
        flags = Gio.ApplicationFlags.DEFAULT_FLAGS
        if os.environ.get("GEARVR_DESKTOP_BENCHMARK") == "1":
            flags |= Gio.ApplicationFlags.NON_UNIQUE
        super().__init__(application_id="org.gearvr.ControlCenter",
                         flags=flags)
        self.window = None
        self.tray = None
        self.style_provider = None

    def do_activate(self):
        if self.window is None or self.window.closing:
            self.window = ControlWindow(self)
            if self.tray is None:
                self.tray = TrayItem(lambda: self.window.present() if self.window else self.activate(), self.close_and_quit)
        self.window.present()

    def close_and_quit(self):
        """Stop this app's dashboard server and controller daemon, then exit."""
        if getattr(self, "_quitting", False):
            return
        self._quitting = True
        if self.window is not None:
            self.window.closing = True
            self.window.client.close()
            self.window.close()

        def stop_services():
            errors = []
            try:
                check = subprocess.run(["systemctl", "--user", "cat", "vrcontroller.service"],
                    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=3, check=False)
                if check.returncode == 0:
                    stopped = subprocess.run(["systemctl", "--user", "stop", "vrcontroller.service"],
                        capture_output=True, text=True, timeout=10, check=False)
                    if stopped.returncode:
                        errors.append(stopped.stderr.strip() or "Could not stop vrcontroller.service")
            except (OSError, subprocess.TimeoutExpired) as exc:
                errors.append(str(exc))

            # Stop only dashboard/daemon processes launched from this installation.
            app_root = str(__import__("pathlib").Path(__file__).resolve().parents[1])
            for entry in os.scandir("/proc"):
                if not entry.name.isdigit() or int(entry.name) == os.getpid():
                    continue
                pid = int(entry.name)
                try:
                    raw = open(f"/proc/{pid}/cmdline", "rb").read().split(b"\\0")
                    args = [part.decode(errors="replace") for part in raw if part]
                    cwd = os.readlink(f"/proc/{pid}/cwd")
                    dashboard = cwd == app_root and any(arg.endswith("/app/server.py") or arg == "app/server.py" for arg in args)
                    daemon = cwd == os.path.join(app_root, "daemon") and len(args) >= 3 and args[-2:] == ["-m", "vrcontroller"]
                    if dashboard or daemon:
                        os.kill(pid, signal.SIGTERM)
                        for _ in range(50):
                            if process_identity(pid) is None:
                                break
                            time.sleep(0.1)
                except (OSError, ProcessLookupError, PermissionError):
                    continue

            result = DaemonControl().stop()
            if not result.get("ok"):
                errors.append(result.get("message", "Controller daemon did not stop"))
            GLib.idle_add(self._finish_quit, " · ".join(errors) if errors else None)

        threading.Thread(target=stop_services, name="gvr-close-and-quit", daemon=True).start()

    def _finish_quit(self, error):
        if error:
            print(f"GVR Control Deck shutdown: {error}", file=sys.stderr)
        self.quit()
        return False

    def do_shutdown(self):
        if self.tray is not None:
            self.tray.close()
        Gtk.Application.do_shutdown(self)


def main():
    if not Gtk.init_check():
        print("GTK could not open a display. Run this command in a graphical desktop session.", file=sys.stderr)
        return 1
    return ControlApplication().run(sys.argv)


if __name__ == "__main__":
    sys.exit(main())

#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
sudo pacman -S --needed python python-pip python-evdev python-gobject gtk4 bluez bluez-utils

install_dir="$HOME/.local/share/gearvr-control-center"

# Stop every vrcontroller daemon owned by this user before replacing files.
# The old process may be unmanaged, so DaemonControl.stop() alone is not enough.
if systemctl --user cat vrcontroller.service >/dev/null 2>&1; then
  systemctl --user disable --now vrcontroller.service || {
    echo "Could not stop vrcontroller.service; aborting update."
    exit 1
  }
fi

python3 - <<'PY'
import os
import signal
import time

uid = os.getuid()
targets = []
for name in os.listdir("/proc"):
    if not name.isdigit():
        continue
    pid = int(name)
    if pid == os.getpid():
        continue
    try:
        if os.stat(f"/proc/{pid}").st_uid != uid:
            continue
        raw = open(f"/proc/{pid}/cmdline", "rb").read().split(b"\\0")
        args = [part.decode(errors="replace") for part in raw if part]
        # Match the actual controller module command, not arbitrary Python apps.
        if any(args[i:i+2] == ["-m", "vrcontroller"] for i in range(len(args)-1)):
            targets.append(pid)
    except (OSError, ProcessLookupError):
        continue

for pid in targets:
    try:
        os.kill(pid, signal.SIGTERM)
    except ProcessLookupError:
        pass

deadline = time.monotonic() + 10
while targets and time.monotonic() < deadline:
    targets = [pid for pid in targets if os.path.exists(f"/proc/{pid}")]
    time.sleep(0.1)

if targets:
    for pid in targets:
        try:
            os.kill(pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
    time.sleep(0.3)
    still_running = [pid for pid in targets if os.path.exists(f"/proc/{pid}")]
    if still_running:
        raise SystemExit(f"Could not stop old controller daemon(s): {still_running}. Update aborted.")

print("Old controller daemon stopped.")
PY

# Clear stale ownership metadata only after confirming the old processes exited.
rm -f "$HOME/.cache/vrcontroller/managed.json"

mkdir -p "$install_dir"
cp -a app web daemon assets requirements.txt launch.sh desktop.sh gearvr-control-center.desktop "$install_dir/"

# Record exactly which source revision this installation contains.
build_commit="$(git rev-parse --short=12 HEAD 2>/dev/null || echo unknown)"
build_branch="$(git branch --show-current 2>/dev/null || echo unknown)"
installed_at="$(date -u +'%Y-%m-%d %H:%M UTC')"
app_version="$(PYTHONPATH="$install_dir" python3 -c 'from app.version import VERSION; print(VERSION)')"
printf '{"version":"%s","commit":"%s","branch":"%s","installed":"%s"}\n' \
  "$app_version" "$build_commit" "$build_branch" "$installed_at" \
  > "$install_dir/build-info.json"
python3 -m venv "$HOME/.local/share/gearvr-control-center/.venv"
"$install_dir/.venv/bin/pip" install -r "$install_dir/requirements.txt"
sudo systemctl enable --now bluetooth

# Start the daemon from the freshly installed source and verify it is new/managed.
start_result="$(PYTHONPATH="$install_dir" "$install_dir/.venv/bin/python" -m app.daemon_control start)" || {
  echo "ERROR: new controller daemon failed to start: $start_result"
  exit 1
}
echo "$start_result"
if ! grep -q '"message": "Daemon started\."' <<<"$start_result"; then
  echo "ERROR: expected a fresh daemon start, but the old daemon may still be active."
  exit 1
fi
mkdir -p "$HOME/.local/bin"
cat > "$HOME/.local/bin/gearvr-control-center" <<EOF
#!/usr/bin/env bash
cd "$HOME/.local/share/gearvr-control-center"
exec ./launch.sh
EOF
chmod +x "$HOME/.local/bin/gearvr-control-center"
cat > "$HOME/.local/bin/gearvr-desktop" <<EOF
#!/usr/bin/env bash
cd "$HOME/.local/share/gearvr-control-center"
exec ./desktop.sh
EOF
chmod +x "$HOME/.local/bin/gearvr-desktop"
mkdir -p "$HOME/.local/share/applications"
install -Dm644 assets/gearvr-control-center.svg "$HOME/.local/share/icons/hicolor/scalable/apps/gearvr-control-center.svg"

# Install the app-menu entry and a real shortcut on the user's desktop.
desktop_file="$HOME/.local/share/applications/gearvr-control-center.desktop"
sed -e "s|^Exec=.*|Exec=\\\"$HOME/.local/bin/gearvr-desktop\\\"|" \
    -e "s|^Icon=.*|Icon=$HOME/.local/share/icons/hicolor/scalable/apps/gearvr-control-center.svg|" \
    gearvr-control-center.desktop > "$desktop_file"
chmod 644 "$desktop_file"

# Remove stale browser-launcher entries for this app, keeping the native GTK entry.
remove_legacy_entry() {
  local candidate="$1"
  [[ -f "$candidate" && "$candidate" != "$desktop_file" ]] || return 0
  if grep -qx 'Name=Gear VR Control Center' "$candidate" &&
     ! grep -q '^Exec=.*gearvr-desktop' "$candidate"; then
    rm -f -- "$candidate"
  fi
}
shopt -s nullglob
for candidate in "$HOME/.local/share/applications/"*.desktop; do
  remove_legacy_entry "$candidate"
done

desktop_dir="$HOME/Desktop"
if command -v xdg-user-dir >/dev/null 2>&1; then
  desktop_dir="$(xdg-user-dir DESKTOP)"
fi
if [[ -n "$desktop_dir" && -d "$desktop_dir" ]]; then
  for candidate in "$desktop_dir/"*.desktop; do
    remove_legacy_entry "$candidate"
  done
  install -Dm755 "$desktop_file" "$desktop_dir/gearvr-control-center.desktop"
  if command -v gio >/dev/null 2>&1; then
    gio set "$desktop_dir/gearvr-control-center.desktop" metadata::trusted true 2>/dev/null || true
  fi
  echo "Desktop shortcut installed: $desktop_dir/gearvr-control-center.desktop"
else
  echo "Desktop folder not found; app-menu entry was installed."
fi

if command -v gtk-update-icon-cache >/dev/null 2>&1; then
  gtk-update-icon-cache -f -t "$HOME/.local/share/icons/hicolor" >/dev/null 2>&1 || true
fi

echo 'Installed. Run: gearvr-control-center'
echo 'Native desktop app: gearvr-desktop'
echo 'The app is also available in your application menu.'

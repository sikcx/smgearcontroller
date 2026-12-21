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
import re
import signal
import time

uid = os.getuid()
targets = set()
root_listeners = set()

# Find the actual owner of TCP port 8765. The old daemon can have a
# different command line (for example, an installed vrcontroller script).
socket_inodes = set()
for table in ("/proc/net/tcp", "/proc/net/tcp6"):
    try:
        with open(table) as stream:
            next(stream, None)
            for line in stream:
                fields = line.split()
                if len(fields) > 9 and fields[1].rsplit(":", 1)[-1].upper() == "2235" and fields[3] == "0A":
                    socket_inodes.add(fields[9])
    except OSError:
        pass

for name in os.listdir("/proc"):
    if not name.isdigit():
        continue
    pid = int(name)
    if pid == os.getpid():
        continue
    try:
        process_uid = os.stat(f"/proc/{pid}").st_uid
        raw = open(f"/proc/{pid}/cmdline", "rb").read().split(b"\\0")
        args = [part.decode(errors="replace") for part in raw if part]
        is_controller = any(args[i:i+2] == ["-m", "vrcontroller"] for i in range(len(args)-1))
        owns_status_port = False
        if socket_inodes:
            for fd in os.listdir(f"/proc/{pid}/fd"):
                try:
                    link = os.readlink(f"/proc/{pid}/fd/{fd}")
                    match = re.fullmatch(r"socket:\\[(\\d+)\\]", link)
                    if match and match.group(1) in socket_inodes:
                        owns_status_port = True
                        break
                except OSError:
                    continue
        if is_controller or owns_status_port:
            if process_uid == uid:
                targets.add(pid)
            else:
                root_listeners.add(pid)
    except (OSError, ProcessLookupError):
        continue

if root_listeners:
    raise SystemExit(
        "Controller status port 8765 is owned by another user/root process "
        f"(PID(s) {sorted(root_listeners)}). Refusing to leave an old daemon running."
    )

for pid in sorted(targets):
    try:
        os.kill(pid, signal.SIGTERM)
    except ProcessLookupError:
        pass

def alive(pid):
    try:
        fields = open(f"/proc/{pid}/stat").read().rsplit(")", 1)[1].split()
        return fields[0] != "Z"
    except (OSError, IndexError):
        return False

deadline = time.monotonic() + 10
while any(alive(pid) for pid in targets) and time.monotonic() < deadline:
    time.sleep(0.1)

remaining = [pid for pid in targets if alive(pid)]
for pid in remaining:
    try:
        os.kill(pid, signal.SIGKILL)
    except ProcessLookupError:
        pass
time.sleep(0.3)
remaining = [pid for pid in targets if alive(pid)]
if remaining:
    raise SystemExit(f"Could not stop old controller process(es): {remaining}. Update aborted.")

# Verify the status port is actually free before installing/restarting.
for table in ("/proc/net/tcp", "/proc/net/tcp6"):
    try:
        with open(table) as stream:
            next(stream, None)
            for line in stream:
                fields = line.split()
                if len(fields) > 3 and fields[1].rsplit(":", 1)[-1].upper() == "2235" and fields[3] == "0A":
                    raise SystemExit("TCP port 8765 is still occupied; update aborted.")
    except FileNotFoundError:
        pass

print("Old controller daemon stopped; TCP port 8765 is free.")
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

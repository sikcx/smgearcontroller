#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
sudo pacman -S --needed python python-pip python-evdev python-gobject gtk4 bluez bluez-utils

install_dir="$HOME/.local/share/gearvr-control-center"

# Stop the previous app-managed daemon before replacing its Python code.
if [[ -x "$install_dir/.venv/bin/python" && -d "$install_dir/app" ]]; then
  PYTHONPATH="$install_dir" "$install_dir/.venv/bin/python" -m app.daemon_control stop \
    || echo "Previous app-managed daemon was not stopped automatically; checking legacy service."
fi

# Retire the legacy systemd daemon so it cannot keep an old copy running
# or race the newly installed app-managed daemon.
if systemctl --user cat vrcontroller.service >/dev/null 2>&1; then
  systemctl --user disable --now vrcontroller.service || {
    echo "Could not stop legacy vrcontroller.service; aborting to avoid two BLE daemons."
    exit 1
  }
fi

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

# Start the daemon from the freshly installed source and virtualenv.
if ! PYTHONPATH="$install_dir" "$install_dir/.venv/bin/python" -m app.daemon_control start; then
  echo "WARNING: the new daemon did not become ready. Check ~/.cache/vrcontroller/desktop-daemon.log"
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

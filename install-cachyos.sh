#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
sudo pacman -S --needed python python-pip python-evdev python-gobject gtk4 bluez bluez-utils
mkdir -p "$HOME/.local/share/gearvr-control-center"
cp -a app web daemon assets requirements.txt launch.sh desktop.sh gearvr-control-center.desktop "$HOME/.local/share/gearvr-control-center/"
python3 -m venv "$HOME/.local/share/gearvr-control-center/.venv"
"$HOME/.local/share/gearvr-control-center/.venv/bin/pip" install -r "$HOME/.local/share/gearvr-control-center/requirements.txt"
sudo systemctl enable --now bluetooth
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
sed "s|^Exec=.*|Exec=\"$HOME/.local/bin/gearvr-desktop\"|" gearvr-control-center.desktop > "$desktop_file"
chmod 644 "$desktop_file"

desktop_dir="$HOME/Desktop"
if command -v xdg-user-dir >/dev/null 2>&1; then
  desktop_dir="$(xdg-user-dir DESKTOP)"
fi
if [[ -n "$desktop_dir" && -d "$desktop_dir" ]]; then
  install -Dm755 "$desktop_file" "$desktop_dir/gearvr-control-center.desktop"
  if command -v gio >/dev/null 2>&1; then
    gio set "$desktop_dir/gearvr-control-center.desktop" metadata::trusted true 2>/dev/null || true
  fi
  echo "Desktop shortcut installed: $desktop_dir/gearvr-control-center.desktop"
else
  echo "Desktop folder not found; app-menu entry was installed."
fi

echo 'Installed. Run: gearvr-control-center'
echo 'Native desktop app: gearvr-desktop'
echo 'The app is also available in your application menu.'

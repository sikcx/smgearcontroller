#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
sudo pacman -S --needed python python-pip python-evdev python-gobject gtk4 bluez bluez-utils
mkdir -p "$HOME/.local/share/gearvr-control-center"
cp -a app web daemon assets requirements.txt launch.sh desktop.sh gearvr-control-center.desktop "$HOME/.local/share/gearvr-control-center/"

# Record exactly which source revision this installation contains.
build_commit="$(git rev-parse --short=12 HEAD 2>/dev/null || echo unknown)"
build_branch="$(git branch --show-current 2>/dev/null || echo unknown)"
installed_at="$(date -u +'%Y-%m-%d %H:%M UTC')"
printf '{"commit":"%s","branch":"%s","installed":"%s"}\\n' \
  "$build_commit" "$build_branch" "$installed_at" \
  > "$HOME/.local/share/gearvr-control-center/build-info.json"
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

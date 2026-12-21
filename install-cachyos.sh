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
sed "s|^Exec=.*|Exec=\"$HOME/.local/bin/gearvr-desktop\"|" gearvr-control-center.desktop > "$HOME/.local/share/applications/gearvr-control-center.desktop"
echo 'Installed. Run: gearvr-control-center'
echo 'For the native window, run: gearvr-desktop'
echo 'If ~/.local/bin is not on PATH, run: ~/.local/bin/gearvr-control-center'

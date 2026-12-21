#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
sudo pacman -S --needed python python-pip python-evdev bluez bluez-utils
mkdir -p "$HOME/.local/share/gearvr-control-center"
cp -a app web daemon requirements.txt launch.sh "$HOME/.local/share/gearvr-control-center/"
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
echo 'Installed. Run: gearvr-control-center'
echo 'If ~/.local/bin is not on PATH, run: ~/.local/bin/gearvr-control-center'

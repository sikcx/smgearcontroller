#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"

echo 'Building the Rust application. Install rust, cargo, gtk4, dbus and bluez first.'
cargo build --release --locked --bins
install -d "$HOME/.local/bin" "$HOME/.local/share/applications"
for binary in gearvr-daemon gearvr-desktop gearvr-web gearvrctl gearvr-tray; do
  install -m 755 "target/release/$binary" "$HOME/.local/bin/$binary"
done
install -Dm644 assets/gearvr-control-center.svg \
  "$HOME/.local/share/icons/hicolor/scalable/apps/gearvr-control-center.svg"
sed "s|^Exec=.*|Exec=\"$HOME/.local/bin/gearvr-desktop\"|" gearvr-control-center.desktop \
  > "$HOME/.local/share/applications/gearvr-control-center.desktop"
echo 'Installed. Launch with ~/.local/bin/gearvr-desktop'
echo 'Optional web dashboard: ~/.local/bin/gearvr-web'

#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
cargo build --locked --release --lib --features openvr-driver
target_dir="${CARGO_TARGET_DIR:-target}"
driver="$target_dir/openvr/gearvr"
mkdir -p "$driver/bin/linux64" "$driver/resources/input"
cp "$target_dir/release/libgearvr_motion.so" "$driver/bin/linux64/driver_gearvr.so"
cp openvr/driver.vrdrivermanifest "$driver/"
cp openvr/resources/input/gearvr_profile.json "$driver/resources/input/"
echo "OpenVR driver prepared at $driver"

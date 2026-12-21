#!/usr/bin/env python3
"""Create a local desktop shortcut pointing at this checkout."""
import os
import shutil
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def main():
    if not shutil.which("xdg-user-dir"):
        raise SystemExit("xdg-user-dir is required to locate the desktop.")
    desktop = Path(subprocess.check_output(["xdg-user-dir", "DESKTOP"], text=True).strip())
    if not desktop.is_absolute() or desktop == Path.home():
        raise SystemExit("No desktop directory is configured.")
    launcher = ROOT / "desktop.sh"
    icon = ROOT / "assets" / "gearvr-control-center.svg"
    if not os.access(launcher, os.X_OK) or not icon.is_file():
        raise SystemExit("The desktop launcher or icon is missing.")
    # Desktop Entry Exec quoting treats percent signs as field codes.
    command = str(launcher).replace("%", "%%")
    for char in ("\\", '"', "`", "$"):
        command = command.replace(char, "\\" + char)
    content = ("[Desktop Entry]\nType=Application\nName=Gear VR Control Center\n"
               "Comment=Configure and monitor the Gear VR controller\n"
               f'Exec="{command}"\nIcon={icon}\nTerminal=false\n'
               "Categories=Settings;HardwareSettings;\nStartupWMClass=org.gearvr.ControlCenter\n")
    desktop.mkdir(parents=True, exist_ok=True)
    for index in range(100):
        name = "Gear VR Control Center" + (f" ({index})" if index else "") + ".desktop"
        target = desktop / name
        try:
            with target.open("x", encoding="utf-8") as file:
                file.write(content)
            target.chmod(0o755)
            print(target)
            return
        except FileExistsError:
            if target.is_file() and target.read_text(encoding="utf-8") == content:
                target.chmod(target.stat().st_mode | 0o111)
                print(target)
                return
    raise SystemExit("No unused shortcut name available.")


if __name__ == "__main__":
    main()

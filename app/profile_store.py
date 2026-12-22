"""Persistent named air-mouse profiles for the desktop control center."""
import json
import os
import tempfile
from pathlib import Path

from .air_config import AIR_DEFAULTS, validate_air

PROFILE_FILE = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / "gearvr-control-center" / "profiles.json"


def load_profiles(path=PROFILE_FILE):
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {}
    if not isinstance(data, dict):
        raise ValueError("Profiles file must contain an object")
    result = {}
    for name, values in data.items():
        if not isinstance(name, str) or not name or len(name) > 32:
            raise ValueError("Invalid profile name")
        if not isinstance(values, dict):
            raise ValueError(f"Invalid profile: {name}")
        profile = {**AIR_DEFAULTS,
                   **{key: value for key, value in values.items() if key in AIR_DEFAULTS}}
        validate_air(profile)
        result[name] = profile
    return result


def save_profile(name, values, path=PROFILE_FILE):
    name = name.strip()
    if not name or len(name) > 32 or any(ord(char) < 32 for char in name):
        raise ValueError("Profile name must be 1–32 printable characters")
    profile = {key: value for key, value in values.items() if key in AIR_DEFAULTS}
    validate_air(profile)
    profiles = load_profiles(path)
    profiles[name] = profile
    _write(path, profiles)
    return profiles


def delete_profile(name, path=PROFILE_FILE):
    profiles = load_profiles(path)
    if name not in profiles:
        raise ValueError("Choose a saved profile first")
    del profiles[name]
    _write(path, profiles)
    return profiles


def _write(path, data):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = None
    try:
        with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent,
                                         delete=False) as stream:
            temp = Path(stream.name)
            json.dump(data, stream, indent=2, allow_nan=False)
            stream.write("\n")
        temp.replace(path)
    finally:
        if temp is not None:
            temp.unlink(missing_ok=True)

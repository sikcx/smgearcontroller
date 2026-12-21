"""Application version and installed build metadata."""
import json
from pathlib import Path

APP_NAME = "GVR Control Deck"
VERSION = "0.3.0"
BUILD_INFO = Path(__file__).resolve().parent.parent / "build-info.json"


def read_build_info():
    try:
        data = json.loads(BUILD_INFO.read_text(encoding="utf-8"))
        if isinstance(data, dict):
            return data
    except (OSError, ValueError, TypeError):
        pass
    return {"commit": "Development build", "branch": "Working tree", "installed": "Not installed"}

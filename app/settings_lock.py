"""Serialize settings updates across the desktop and browser processes."""
import contextlib
import copy
import fcntl
import json
import tempfile
from pathlib import Path


@contextlib.contextmanager
def settings_transaction(path):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.with_name(path.name + ".lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        yield


def read_for_update(path, default):
    def reject_constant(value):
        raise ValueError(f"Invalid numeric constant {value}")

    try:
        data = json.loads(path.read_text(), parse_constant=reject_constant)
    except FileNotFoundError:
        return copy.deepcopy(default)
    except ValueError as exc:
        raise ValueError(f"Invalid {path.name}: {exc}") from exc
    if not isinstance(data, dict):
        raise ValueError(f"{path.name} must contain a JSON object")
    return data


def atomic_write_text(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = None
    try:
        with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent,
                                         delete=False) as output:
            temp = Path(output.name)
            output.write(text)
        if path.exists():
            temp.chmod(path.stat().st_mode & 0o777)
        temp.replace(path)
    finally:
        if temp:
            temp.unlink(missing_ok=True)

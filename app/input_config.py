"""Read and update the daemon's input settings without replacing unrelated TOML."""
import json
import re
import sys
import tempfile
import tomllib
from pathlib import Path

try:
    from .settings_lock import settings_transaction
except ImportError:
    from settings_lock import settings_transaction

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "daemon"))
from vrcontroller.config import DEFAULTS, ConfigError, build, merge

EDITABLE = ("pointer", "scroll", "buttons", "features")


def read_settings(path):
    text = path.read_text(encoding="utf-8") if path.exists() else ""
    data = tomllib.loads(text)
    build(data)
    values = merge(data)
    return {section: values[section] for section in EDITABLE}


def validate_text(text):
    build(tomllib.loads(text))


def update_settings(path, changes):
    with settings_transaction(path):
        return _update_settings(path, changes)


def _update_settings(path, changes):
    if not isinstance(changes, dict) or any(key not in EDITABLE for key in changes):
        raise ConfigError("Expected input settings sections")
    text = path.read_text(encoding="utf-8") if path.exists() else ""
    original = tomllib.loads(text)
    build(original)
    expected = {key: dict(value) for key, value in original.items()}
    for section, values in changes.items():
        if not isinstance(values, dict):
            raise ConfigError(f"{section} must be a table")
        expected.setdefault(section, {}).update(values)
    build(expected)
    pending = {(section, key): value for section, values in changes.items()
               for key, value in values.items()}
    lines = text.splitlines(keepends=True)
    result = []
    section = None

    def add_missing(current):
        for (table, key), value in list(pending.items()):
            if table == current:
                result.append(f"{key} = {json.dumps(value)}\n")
                del pending[table, key]

    for line in lines:
        header = re.fullmatch(r"\s*\[([A-Za-z_]+)\]\s*(?:#.*)?", line.rstrip("\r\n"))
        if header:
            if result and not result[-1].endswith("\n"):
                result[-1] += "\n"
            add_missing(section)
            section = header.group(1)
        match = re.match(r"^(\s*([A-Za-z_]+)\s*=\s*)(.*?)(\r?\n)?$", line)
        if match and (section, match.group(2)) in pending:
            value = pending.pop((section, match.group(2)))
            tail = match.group(3)
            comment = re.search(r"\s+#.*$", tail)
            result.append(match.group(1) + json.dumps(value)
                          + (comment.group() if comment else "") + (match.group(4) or "\n"))
        else:
            result.append(line)
    if result and not result[-1].endswith("\n"):
        result[-1] += "\n"
    add_missing(section)
    for table in EDITABLE:
        if any(key[0] == table for key in pending):
            result.append(f"\n[{table}]\n")
            add_missing(table)
    updated = "".join(result)
    if tomllib.loads(updated) != expected:
        raise ConfigError("This TOML layout cannot be edited safely. Use the config editor.")
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = None
    try:
        with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent,
                                         delete=False) as output:
            temp = Path(output.name)
            output.write(updated)
        if path.exists():
            temp.chmod(path.stat().st_mode & 0o777)
        temp.replace(path)
    finally:
        if temp and temp.exists():
            temp.unlink()
    return read_settings(path)

from __future__ import annotations

import json
import os
import tempfile
from pathlib import Path
from typing import Any


class StorageError(Exception):
    """Raised when the connections config file cannot be read or parsed."""


def get_config_file() -> Path:
    xdg_config_home = os.environ.get("XDG_CONFIG_HOME")
    base = Path(xdg_config_home).expanduser() if xdg_config_home else Path.home() / ".config"
    return base / "sshmate" / "connections.json"


def _normalize_connection(raw: Any, index: int, path: Path) -> dict[str, str]:
    if not isinstance(raw, dict):
        raise StorageError(f"Invalid entry at index {index} in {path}: expected an object.")
    host = str(raw.get("host", "")).strip()
    if not host:
        raise StorageError(f"Invalid entry at index {index} in {path}: missing 'host'.")
    alias = str(raw.get("alias", "")).strip() or host
    user = str(raw.get("user", "")).strip()
    port_raw = raw.get("port", "22")
    port = str(port_raw).strip() if port_raw is not None else "22"
    port = port or "22"
    key = str(raw.get("key", "")).strip()
    return {
        "alias": alias,
        "user": user,
        "host": host,
        "port": port,
        "key": key,
    }


def load(config_file: Path | None = None) -> list[dict[str, str]]:
    path = config_file or get_config_file()
    if not path.exists():
        return []
    try:
        text = path.read_text(encoding="utf-8")
    except OSError as exc:
        raise StorageError(f"Could not read {path}: {exc}") from exc

    if not text.strip():
        return []

    try:
        data = json.loads(text)
    except json.JSONDecodeError as exc:
        raise StorageError(f"Invalid JSON in {path}: {exc}") from exc

    if not isinstance(data, list):
        raise StorageError(f"Invalid format in {path}: expected a JSON list.")

    return [_normalize_connection(item, i, path) for i, item in enumerate(data)]


def save(connections: list[dict[str, str]], config_file: Path | None = None) -> None:
    path = config_file or get_config_file()
    path.parent.mkdir(parents=True, exist_ok=True)
    if os.name == "posix":
        try:
            os.chmod(path.parent, 0o700)
        except OSError:
            pass

    payload = json.dumps(connections, indent=2) + "\n"
    tmp_path: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w",
            dir=path.parent,
            prefix=".connections.",
            suffix=".tmp",
            encoding="utf-8",
            delete=False,
        ) as tmp:
            tmp_path = Path(tmp.name)
            if os.name == "posix":
                os.chmod(tmp_path, 0o600)
            tmp.write(payload)
            tmp.flush()
            os.fsync(tmp.fileno())
        os.replace(tmp_path, path)
    except Exception:
        if tmp_path is not None:
            try:
                tmp_path.unlink(missing_ok=True)
            except OSError:
                pass
        raise

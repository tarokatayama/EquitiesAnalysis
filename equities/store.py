"""Local storage: settings, peer lists and downloaded data.

Everything lives in one folder on this computer, outside the repository.
"""
import json
import os
import re
import tempfile
import time
from pathlib import Path

DAY = 86400


def data_dir():
    return Path(os.environ.get("EQUITIES_DATA_DIR", "~/.equities-analysis")).expanduser()


def _read(path):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (FileNotFoundError, json.JSONDecodeError):
        return None


def _write(path, value):
    """Write to a temporary file first, so a crash cannot leave half a file."""
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(value, f)
        os.replace(tmp, path)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise


def get_settings():
    return _read(data_dir() / "settings.json") or {}


def save_settings(**changes):
    _write(data_dir() / "settings.json", {**get_settings(), **changes})


def get_peers(ticker):
    """The peers the user confirmed. Empty means none exist; None means not yet confirmed."""
    return (_read(data_dir() / "peers.json") or {}).get(ticker)


def save_peers(ticker, peers):
    saved = _read(data_dir() / "peers.json") or {}
    saved[ticker] = peers
    _write(data_dir() / "peers.json", saved)


def forget_peers(ticker):
    saved = _read(data_dir() / "peers.json") or {}
    if saved.pop(ticker, None) is not None:
        _write(data_dir() / "peers.json", saved)


def cached(key, max_age, fetch, refresh=False, usable=lambda value: True):
    """Return (value, fetched_at, error).

    A saved copy that is not `usable` is fetched again whatever its age.

    If fetching fails but an older copy exists, the older copy is returned with
    the error, so the report can say that it is out of date.
    """
    path = data_dir() / "cache" / (re.sub(r"[^A-Za-z0-9_.-]", "_", key) + ".json")
    old = _read(path)
    if old and usable(old["value"]) and not refresh and time.time() - old["at"] < max_age:
        return old["value"], old["at"], None
    try:
        value = fetch()
    except Exception as e:
        if old:
            return old["value"], old["at"], e
        raise
    now = time.time()
    _write(path, {"at": now, "value": value})
    return value, now, None

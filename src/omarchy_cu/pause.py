"""State for the shared kill switch and per-session indicators."""
from __future__ import annotations

import fcntl
import hashlib
import os
from contextlib import contextmanager
from pathlib import Path


def state_dir() -> Path:
    # Stdio hosts can strip XDG_CACHE_HOME. All local clients still have the same home.
    return Path.home() / ".cache" / "omarchy-cu"


def indicator_dir() -> Path:
    session = os.environ.get("HYPRLAND_INSTANCE_SIGNATURE") or os.environ.get("WAYLAND_DISPLAY")
    if not session:
        return state_dir()
    runtime = os.environ.get("XDG_RUNTIME_DIR") or f"/run/user/{os.getuid()}"
    key = hashlib.sha256(os.fsencode(str(Path(runtime) / session))).hexdigest()
    return state_dir() / "indicators" / key


def _markers() -> tuple[Path, Path]:
    custom = os.environ.get("XDG_CACHE_HOME")
    marker = state_dir() / "paused"
    return marker, Path(custom) / "omarchy-cu" / "paused" if custom else marker


@contextmanager
def _lock(marker: Path):
    marker.parent.mkdir(parents=True, exist_ok=True)
    with marker.with_name("pause.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        yield


def _legacy_pending(marker: Path, legacy: Path) -> bool:
    if marker == legacy:
        return False
    try:
        paused_at = legacy.stat().st_mtime_ns
    except FileNotFoundError:
        return False
    try:
        resumed_at = marker.with_name("resumed").stat().st_mtime_ns
    except FileNotFoundError:
        return True
    return paused_at > resumed_at


def _migrate(marker: Path, legacy: Path) -> None:
    # The inherited cache can also be a symlink to the canonical directory.
    if _legacy_pending(marker, legacy) and not legacy.parent.samefile(marker.parent):
        marker.touch()
        try:
            legacy.unlink(missing_ok=True)
        except OSError:
            # The common marker is active even when the previous cache is read-only.
            pass


def is_paused() -> bool:
    marker, legacy = _markers()
    if _legacy_pending(marker, legacy):
        with _lock(marker):
            _migrate(marker, legacy)
            return marker.exists()
    return marker.exists()


def set_paused(paused: bool | None = None) -> bool:
    """Set the state or toggle it when no value is supplied. Return the resulting state."""
    marker, legacy = _markers()
    with _lock(marker):
        _migrate(marker, legacy)
        if paused is None:
            paused = not marker.exists()
        if paused:
            marker.touch()
        else:
            # A read-only legacy marker must not reassert a pause the user just lifted.
            marker.with_name("resumed").touch()
            marker.unlink(missing_ok=True)
        return paused

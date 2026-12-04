"""Recover local desktop settings for stdio clients that filter their child environment."""
from __future__ import annotations

import os
import shlex
import socket
import subprocess
from pathlib import Path
from urllib.parse import quote

SIGNATURE = "HYPRLAND_INSTANCE_SIGNATURE"
DISPLAY = "WAYLAND_DISPLAY"
# Recover the shell's cache and data paths when the manager has them.
XDG_SETTINGS = ("XDG_CACHE_HOME", "XDG_DATA_DIRS")


def _manager_environment() -> dict[str, str]:
    try:
        result = subprocess.run(
            ["systemctl", "--user", "show-environment"], check=True, timeout=2,
            stdin=subprocess.DEVNULL, capture_output=True, text=True, errors="replace",
        )
    except (OSError, subprocess.SubprocessError):
        return {}
    values = {}
    for line in result.stdout.splitlines():
        name, _, raw = line.partition("=")
        if name not in (SIGNATURE, DISPLAY, *XDG_SETTINGS):
            continue
        try:
            (value,) = shlex.split(raw)
        except ValueError:
            continue
        if value:
            values[name] = value
    return values


def _hyprland_sessions(runtime: Path):
    for lock in (runtime / "hypr").glob("*/hyprland.lock"):
        # Hyprland writes its PID and the name of its Wayland socket on separate lines.
        try:
            pid, display = lock.read_text().splitlines()[:2]
        except (OSError, ValueError):
            continue
        ipc = lock.with_name(".socket.sock")
        if not (pid.isdecimal() and ipc.is_socket() and (runtime / display).is_socket()):
            continue
        # A stale socket inode can survive Hyprland. The listener also works as a liveness
        # check when the compositor's PID is invisible from this process's namespace.
        try:
            with socket.socket(socket.AF_UNIX) as probe:
                probe.settimeout(0.1)
                probe.connect(str(ipc))
        except OSError:
            continue
        yield lock.parent.name, display


def restore_desktop_env() -> None:
    env = os.environ
    runtime = Path(env.get("XDG_RUNTIME_DIR") or f"/run/user/{os.getuid()}")
    if not runtime.is_dir():
        return
    env["XDG_RUNTIME_DIR"] = str(runtime)
    bus = runtime / "bus"
    if not env.get("DBUS_SESSION_BUS_ADDRESS") and bus.is_socket():
        env["DBUS_SESSION_BUS_ADDRESS"] = f"unix:path={quote(str(bus))}"
    if all(env.get(name) for name in (SIGNATURE, DISPLAY, *XDG_SETTINGS)):
        return

    manager = _manager_environment() if env.get("DBUS_SESSION_BUS_ADDRESS") else {}
    for name in XDG_SETTINGS:
        if name in manager:
            env.setdefault(name, manager[name])

    signature, display = env.get(SIGNATURE), env.get(DISPLAY)
    if signature and display:
        return
    sessions = list(_hyprland_sessions(runtime))
    if not sessions:
        return
    matches = [
        (instance, socket_name) for instance, socket_name in sessions
        if (not signature or signature == instance) and (not display or runtime / display == runtime / socket_name)
    ]
    preferred = (manager.get(SIGNATURE, ""), manager.get(DISPLAY, ""))
    if preferred in matches:
        instance, socket_name = preferred
    elif len(matches) == 1:
        (instance, socket_name), = matches
    else:
        raise RuntimeError("could not select a Hyprland session; set HYPRLAND_INSTANCE_SIGNATURE and WAYLAND_DISPLAY")
    env[SIGNATURE] = signature or instance
    env[DISPLAY] = display or socket_name

"""Windows startup registration via HKCU Run (spec §11.5).

Uses stdlib ``winreg``; no admin rights required. Only used by the Release build.
``--background`` keeps the app from forcing a window on startup.
"""

from __future__ import annotations

import sys
from pathlib import Path

if sys.platform == "win32":
    import winreg

REG_PATH = r"Software\Microsoft\Windows\CurrentVersion\Run"
APP_NAME = "AiTokenMonitor"


def _executable_path() -> str | None:
    """Best-effort detection of the launched executable."""
    exe = Path(sys.executable)
    if exe.name.lower().endswith(".exe"):
        # Frozen PyInstaller build or a python.exe we can wrap with -m.
        if getattr(sys, "frozen", False):
            return str(exe)
        # Dev mode: avoid writing registry (spec: dev env must not auto-write).
        return None
    return str(exe)


def is_supported() -> bool:
    return sys.platform == "win32"


def enable() -> bool:
    if not is_supported():
        return False
    path = _executable_path()
    if path is None:
        return False
    cmd = f'"{path}" --background'
    try:
        with winreg.OpenKey(
            winreg.HKEY_CURRENT_USER, REG_PATH, 0, winreg.KEY_SET_VALUE
        ) as key:
            winreg.SetValueEx(key, APP_NAME, 0, winreg.REG_SZ, cmd)
        return True
    except OSError:
        return False


def disable() -> bool:
    if not is_supported():
        return False
    try:
        with winreg.OpenKey(
            winreg.HKEY_CURRENT_USER, REG_PATH, 0, winreg.KEY_SET_VALUE
        ) as key:
            winreg.DeleteValue(key, APP_NAME)
        return True
    except FileNotFoundError:
        return True
    except OSError:
        return False


def is_enabled() -> bool:
    if not is_supported():
        return False
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, REG_PATH, 0, winreg.KEY_READ) as key:
            winreg.QueryValueEx(key, APP_NAME)
        return True
    except FileNotFoundError:
        return False
    except OSError:
        return False

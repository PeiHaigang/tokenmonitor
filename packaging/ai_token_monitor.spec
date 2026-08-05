# PyInstaller spec for AI Token Monitor (spec §8.2, §15).
# Build: pyinstaller packaging/ai_token_monitor.spec
# Run from the project root so the paths below resolve correctly.

import platform
from pathlib import Path

ROOT = Path(SPECPATH).resolve().parent

block_cipher = None

a = Analysis(
    [str(ROOT / "src" / "ai_token_monitor" / "__main__.py")],
    pathex=[str(ROOT / "src")],
    binaries=[],
    datas=[],
    hiddenimports=[
        "ai_token_monitor.presentation.app",
        "ai_token_monitor.presentation.windows.main_window",
        "ai_token_monitor.presentation.windows.settings_window",
        "ai_token_monitor.presentation.windows.stats_window",
        "ai_token_monitor.presentation.dialogs.provider_editor",
        "ai_token_monitor.presentation.dialogs.about_dialog",
        "ai_token_monitor.presentation.tray.tray_icon",
        "ai_token_monitor.presentation.widgets.usage_chart",
        "ai_token_monitor.presentation.viewmodels.stats_vm",
        "ai_token_monitor.presentation.behaviors.drag_behavior",
        "ai_token_monitor.presentation.behaviors.docking_behavior",
        "ai_token_monitor.presentation.behaviors.dpi_helper",
        "ai_token_monitor.infrastructure.providers",
        "ai_token_monitor.infrastructure.usage_history_store",
    ],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=["tkinter", "unittest", "test", "tests"],
    noarchive=False,
)

pyz = PYZ(a.pure, a.zipped_data, cipher=block_cipher)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.zipfiles,
    a.datas,
    [],
    name="AiTokenMonitor",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
)

# -*- mode: python ; coding: utf-8 -*-


a = Analysis(
    ['src\\ai_token_monitor\\__main__.py'],
    pathex=['src'],
    binaries=[],
    datas=[],
    hiddenimports=['ai_token_monitor.presentation.app', 'ai_token_monitor.presentation.windows.main_window', 'ai_token_monitor.presentation.windows.settings_window', 'ai_token_monitor.presentation.dialogs.provider_editor', 'ai_token_monitor.presentation.dialogs.about_dialog', 'ai_token_monitor.presentation.tray.tray_icon', 'ai_token_monitor.presentation.behaviors.drag_behavior', 'ai_token_monitor.presentation.behaviors.docking_behavior', 'ai_token_monitor.presentation.behaviors.dpi_helper', 'ai_token_monitor.infrastructure.providers'],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=['tkinter', 'unittest', 'test', 'tests', 'PyQt6'],
    noarchive=False,
    optimize=0,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name='AiTokenMonitor',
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

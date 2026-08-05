"""Theme definitions and application (spec §12.3).

Built-in dark (default, neon-accent glass) and light themes. System mode follows
the Windows app theme when detectable, else falls back to dark.
"""

from __future__ import annotations

import sys

from PySide6.QtGui import QColor
from PySide6.QtWidgets import QApplication

from ai_token_monitor.domain.enums import ThemePreference


def is_windows_dark() -> bool:
    """Best-effort detection of Windows dark mode via registry."""
    if sys.platform != "win32":  # pragma: no cover - non-Windows
        return True
    try:
        import winreg

        with winreg.OpenKey(
            winreg.HKEY_CURRENT_USER,
            r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize",
        ) as key:
            value, _ = winreg.QueryValueEx(key, "AppsUseLightTheme")
        return bool(value == 0)
    except OSError:  # pragma: no cover
        return True


DARK_QSS = """
QWidget {
    background-color: #14161c;
    color: #e6e9ef;
    font-family: "Segoe UI", "Microsoft YaHei", sans-serif;
    font-size: 13px;
}
QFrame#Card {
    background-color: rgba(30, 34, 44, 0.82);
    border: 1px solid rgba(120, 130, 160, 0.18);
    border-radius: 12px;
}
QFrame#Card[status="error"], QFrame#Card[status="unauthorized"],
QFrame#Card[status="offline"], QFrame#Card[status="rate_limited"] {
    border: 1px solid rgba(255, 100, 100, 0.55);
}
QFrame#Card[status="loading"] {
    border: 1px solid rgba(120, 160, 255, 0.5);
}
QLabel#Title { font-size: 14px; font-weight: 600; }
QLabel#Primary { font-size: 22px; font-weight: 700; color: #7fe0ff; }
QLabel#Secondary { color: #9aa3b5; font-size: 12px; }
QLabel#ErrorText { color: #ff9a9a; font-size: 12px; }
QPushButton {
    background-color: rgba(60, 66, 84, 0.9);
    border: none;
    border-radius: 8px;
    padding: 6px 12px;
    color: #e6e9ef;
}
QPushButton:hover { background-color: rgba(80, 88, 112, 0.95); }
QPushButton#Accent {
    background-color: qlineargradient(x1:0, y1:0, x2:1, y2:0,
        stop:0 #4f8cff, stop:1 #7f5cff);
    color: white; font-weight: 600;
}
QPushButton#Icon { background: transparent; padding: 2px; }
QSlider::groove:horizontal {
    height: 6px; border-radius: 3px; background: #2a2f3c;
}
QSlider::handle:horizontal {
    width: 14px; height: 14px; border-radius: 7px;
    background: #7fe0ff;
}
QProgressBar {
    border: none; border-radius: 5px; background: #20242e; height: 8px;
    text-align: center;
}
QProgressBar::chunk {
    border-radius: 5px;
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0,
        stop:0 #4f8cff, stop:1 #7f5cff);
}
QScrollArea { border: none; background: transparent; }
QLineEdit, QComboBox, QSpinBox {
    background: #1f2330; border: 1px solid #2c3140; border-radius: 6px;
    padding: 5px 8px;
}
QComboBox QAbstractItemView { background: #1f2330; selection-background-color: #4f8cff; }
"""

LIGHT_QSS = """
QWidget {
    background-color: #f4f6fb;
    color: #1c2230;
    font-family: "Segoe UI", "Microsoft YaHei", sans-serif;
    font-size: 13px;
}
QFrame#Card {
    background-color: rgba(255, 255, 255, 0.92);
    border: 1px solid rgba(40, 60, 110, 0.15);
    border-radius: 12px;
}
QFrame#Card[status="error"], QFrame#Card[status="unauthorized"],
QFrame#Card[status="offline"], QFrame#Card[status="rate_limited"] {
    border: 1px solid rgba(220, 60, 60, 0.55);
}
QLabel#Title { font-size: 14px; font-weight: 600; }
QLabel#Primary { font-size: 22px; font-weight: 700; color: #1f6fff; }
QLabel#Secondary { color: #5a6275; font-size: 12px; }
QLabel#ErrorText { color: #d33; font-size: 12px; }
QPushButton {
    background-color: rgba(228, 232, 242, 0.95);
    border: none; border-radius: 8px; padding: 6px 12px; color: #1c2230;
}
QPushButton:hover { background-color: rgba(210, 216, 230, 1); }
QPushButton#Accent {
    background-color: qlineargradient(x1:0, y1:0, x2:1, y2:0,
        stop:0 #4f8cff, stop:1 #7f5cff); color: white; font-weight: 600;
}
QPushButton#Icon { background: transparent; padding: 2px; }
QProgressBar { border: none; border-radius: 5px; background: #dfe4ee; height: 8px; }
QProgressBar::chunk {
    border-radius: 5px;
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0,
        stop:0 #4f8cff, stop:1 #7f5cff);
}
QScrollArea { border: none; background: transparent; }
QLineEdit, QComboBox, QSpinBox {
    background: #ffffff; border: 1px solid #cdd4e0; border-radius: 6px; padding: 5px 8px;
}
"""

# LCD / pixel-matrix theme: glowing phosphor green on near-black, monospace
# segmented digits and chunked (segmented) progress bars. Fonts are bumped up
# so the pixellated glyphs read clearly; the main window height is unchanged
# (the scroll area absorbs taller cards).
LCD_QSS = """
QWidget {
    background-color: #05080a;
    color: #6dff7a;
    font-family: "Courier New", "Lucida Console", "Consolas", monospace;
    font-size: 13px;
    font-weight: 700;
}
QFrame#Card {
    background-color: #0a0f0c;
    border: 2px solid #1c3a22;
    border-radius: 4px;
    outline: 0;
}
QFrame#Card[status="error"], QFrame#Card[status="unauthorized"],
QFrame#Card[status="offline"], QFrame#Card[status="rate_limited"] {
    border: 2px solid #6e1f1f;
}
QFrame#Card[status="loading"] {
    border: 2px solid #1f4a6e;
}
QLabel#Title { font-size: 16px; font-weight: 700; color: #9dffb0; letter-spacing: 1px; }
QLabel#Primary {
    font-size: 24px; font-weight: 700; color: #39ff14;
    letter-spacing: 1px;
}
QLabel#Secondary { color: #4fae5a; font-size: 13px; letter-spacing: 1px; }
QLabel#ErrorText { color: #ff6b6b; font-size: 13px; letter-spacing: 1px; }
QPushButton {
    background-color: #0d1f12; border: 2px solid #1c3a22; border-radius: 4px;
    padding: 5px 10px; color: #6dff7a; font-family: "Courier New", monospace;
    font-size: 13px; font-weight: 700;
}
QPushButton:hover { background-color: #143019; border-color: #39ff14; color: #9dffb0; }
QPushButton#Accent {
    background-color: #143019; border: 2px solid #39ff14; color: #39ff14; font-weight: 700;
}
QPushButton#Icon {
    background: transparent; border: none; padding: 2px;
    color: #6dff7a; font-size: 14px;
}
QSlider::groove:horizontal {
    height: 6px; border-radius: 0; background: #102015;
}
QSlider::handle:horizontal {
    width: 14px; height: 14px; border-radius: 0; background: #39ff14;
}
QProgressBar {
    border: 2px solid #1c3a22;
    border-radius: 2px;
    background: #0a140d;
    height: 12px;
    text-align: center;
}
QProgressBar::chunk {
    background: #39ff14;
    width: 14px;
    margin-right: 4px;
}
QScrollArea { border: none; background: transparent; }
QLineEdit, QComboBox, QSpinBox {
    background: #0a140d; border: 2px solid #1c3a22; border-radius: 4px;
    padding: 4px 6px; color: #6dff7a;
    font-family: "Courier New", monospace; font-size: 13px; font-weight: 700;
}
QComboBox QAbstractItemView {
    background: #0a140d; selection-background-color: #143019; color: #6dff7a;
}
"""

THEMES = {"dark": DARK_QSS, "light": LIGHT_QSS, "lcd": LCD_QSS}


def resolve_theme(preference: ThemePreference) -> str:
    if preference == ThemePreference.LCD:
        return "lcd"
    if preference == ThemePreference.LIGHT:
        return "light"
    if preference == ThemePreference.SYSTEM:
        return "light" if not is_windows_dark() else "dark"
    return "dark"


def apply_theme(app: QApplication, preference: ThemePreference) -> str:
    name = resolve_theme(preference)
    app.setStyleSheet(THEMES[name])
    return name


def accent_color() -> QColor:
    return QColor("#7fe0ff")

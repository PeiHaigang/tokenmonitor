"""Application entry point (spec §8.1)."""

from __future__ import annotations

import asyncio
import sys

import qasync
from PySide6.QtWidgets import QApplication

from ai_token_monitor.bootstrap import create_application
from ai_token_monitor.presentation.behaviors.dpi_helper import setup_high_dpi


def main() -> None:
    setup_high_dpi()
    qt_app = QApplication(sys.argv)
    qt_app.setApplicationName("AI Token Monitor")

    start_hidden = "--background" in sys.argv
    if len(sys.argv) > 1 and sys.argv[1] == "--background":
        start_hidden = True

    loop = qasync.QEventLoop(qt_app)
    asyncio.set_event_loop(loop)

    app_instance = create_application(qt_app, start_hidden=start_hidden)

    with loop:
        loop.run_forever()
    _ = app_instance  # returned from loop context for lifecycle


if __name__ == "__main__":
    main()

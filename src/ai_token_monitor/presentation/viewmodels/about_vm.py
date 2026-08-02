"""About dialog view model (spec §11.6)."""

from __future__ import annotations

from ai_token_monitor import __version__


class AboutViewModel:
    version = __version__
    app_name = "AI Token Monitor"
    description = "Windows 桌面端 AI 用量与额度监测工具"
    links = [
        ("GitHub", "https://github.com/"),
        ("使用文档", "https://ai-token-monitor.readthedocs.io/"),
    ]

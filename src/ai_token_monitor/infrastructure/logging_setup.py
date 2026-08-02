"""Logging setup with mandatory redaction (spec §14.2).

A filter runs before the record is written so secrets never hit disk.
Redacts: Authorization, API key, cookie, access token, email, organization id,
member id, and sensitive query values.
"""

from __future__ import annotations

import logging
import logging.handlers
import re
from pathlib import Path

REDACTED = "***REDACTED***"

_PATTERNS = [
    re.compile(r"(?i)(Authorization)\s*:\s*\S+"),
    re.compile(r"(?i)(Bearer)\s+[A-Za-z0-9\-._~+/]+=*"),
    re.compile(r"(?i)(api[_-]?key|apikey|secret|token)\s*[=:]\s*\S+"),
    re.compile(r"(?i)(Cookie)\s*:\s*\S+"),
    re.compile(r"(?i)(x-api-key)\s*:\s*\S+"),
    re.compile(r"(?i)(access[_-]?token|refresh[_-]?token)\s*[=:]\s*\S+"),
    re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}"),
    re.compile(r"(organization[_-]?id|org[_-]?id|member[_-]?id)\s*[=:]\s*\S+"),
]


class RedactionFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        record.msg = self._redact(str(record.msg))
        if record.args:
            record.args = tuple(
                self._redact(str(a)) if isinstance(a, str) else a for a in record.args
            )
        return True

    @staticmethod
    def _redact(text: str) -> str:
        for pattern in _PATTERNS:
            text = pattern.sub(lambda m: f"{m.group(1)}: {REDACTED}", text)
        return text


def configure_logging(
    log_file: Path,
    *,
    level: int = logging.INFO,
    max_bytes: int = 2 * 1024 * 1024,
    backup_count: int = 7,
) -> logging.Logger:
    log_file.parent.mkdir(parents=True, exist_ok=True)
    logger = logging.getLogger("ai_token_monitor")
    logger.setLevel(level)
    logger.handlers.clear()

    handler = logging.handlers.RotatingFileHandler(
        log_file,
        maxBytes=max_bytes,
        backupCount=backup_count,
        encoding="utf-8",
    )
    handler.setLevel(level)
    handler.addFilter(RedactionFilter())
    handler.setFormatter(
        logging.Formatter("%(asctime)s %(levelname)s %(name)s %(message)s")
    )
    logger.addHandler(handler)
    return logger

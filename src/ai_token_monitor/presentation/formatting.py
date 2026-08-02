"""Display formatting helpers (no Qt dependency beyond str formatting)."""

from __future__ import annotations

import datetime
from decimal import Decimal

_CURRENCY_SYMBOLS = {
    "CNY": "¥",
    "RMB": "¥",
    "USD": "$",
    "EUR": "€",
    "JPY": "¥",
    "GBP": "£",
}


def currency_symbol(currency: str | None) -> str:
    if not currency:
        return ""
    return _CURRENCY_SYMBOLS.get(currency.upper(), currency)


def format_money(value: Decimal | None, currency: str | None, places: int = 2) -> str:
    if value is None:
        return "—"
    sym = currency_symbol(currency)
    quant = value.quantize(Decimal(10) ** -places) if places else value
    return f"{sym}{quant:,}"


def format_int(value: int | None) -> str:
    if value is None:
        return "—"
    return f"{value:,}"


def format_percent(value: float | None) -> str:
    if value is None:
        return "—"
    return f"{value:.0f}%"


def format_credits(value: Decimal | None, places: int = 0) -> str:
    if value is None:
        return "—"
    return f"{value:,.{places}f}"


def short_time(dt: datetime.datetime | None) -> str:
    if dt is None:
        return "—"
    return dt.strftime("%H:%M")


def short_datetime(dt: datetime.datetime | None) -> str:
    if dt is None:
        return "—"
    return dt.strftime("%m-%d %H:%M")

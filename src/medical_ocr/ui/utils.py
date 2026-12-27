"""Piccole utilità condivise dall'interfaccia."""

from __future__ import annotations

import unicodedata


def fold_text(text: str) -> str:
    """Minuscolo e senza accenti, per ricerche tolleranti."""

    normalized = unicodedata.normalize("NFKD", text or "")
    normalized = "".join(ch for ch in normalized if not unicodedata.combining(ch))
    return normalized.casefold()


def format_confidence(conf: float | None) -> str:
    if conf is None:
        return "—"
    return f"{max(0.0, min(1.0, conf)) * 100:.0f}%"


def display(value: str | None, placeholder: str = "—") -> str:
    value = (value or "").strip()
    return value if value else placeholder


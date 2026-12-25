"""特殊文字の一覧と、最近使った文字の覚え。"""

from __future__ import annotations

from PySide6.QtCore import QSettings

SYMBOL_GROUPS: tuple[tuple[str, str], ...] = (
    ("ギリシャ文字", "αβγδεζηθκλμνξπρστφχψωΓΔΘΛΞΠΣΦΨΩ"),
    ("単位と記号", "°℃Åµ±×÷·−–′″‰†"),
    ("関係と計算", "≤≥≠≈≡∝∞∂∇∫√∑→←↔⇌⊥∥∠"),
    ("よく使う", "ħℓ①②③④◯△□●▲■"),
)
MAX_RECENT = 8
_KEY = "text/recentSymbols"
_ALL = frozenset("".join(chars for _title, chars in SYMBOL_GROUPS))


def _settings() -> QSettings:
    return QSettings(QSettings.defaultFormat(), QSettings.Scope.UserScope, "Folica", "Folica")


def recent_symbols() -> str:
    """最近使った順。覚えが壊れていても、一覧にある文字だけを返す。"""
    saved = _settings().value(_KEY, "")
    return "".join(dict.fromkeys(ch for ch in saved if ch in _ALL))[:MAX_RECENT] if isinstance(saved, str) else ""


def remember_symbol(symbol: str) -> str:
    """使った文字を先頭にして、この PC に覚える。新しい並びを返す。"""
    recent = "".join(dict.fromkeys(symbol + recent_symbols()))[:MAX_RECENT]
    _settings().setValue(_KEY, recent)
    return recent

"""この PC に覚えておく、使い方の設定。図の中身は入れない。"""

from __future__ import annotations

from PySide6.QtCore import QSettings

from folica.model.sheet_style import SheetStyle, styles_from_text, styles_to_text

_OWN_STYLES = "sheet/ownStyles"


def user_settings() -> QSettings:
    return QSettings(QSettings.defaultFormat(), QSettings.Scope.UserScope, "Folica", "Folica")


def own_styles() -> tuple[SheetStyle, ...]:
    """自分で作ったシートスタイル。"""
    return styles_from_text(user_settings().value(_OWN_STYLES, ""))


def keep_own_styles(styles: tuple[SheetStyle, ...]) -> None:
    user_settings().setValue(_OWN_STYLES, styles_to_text(styles))

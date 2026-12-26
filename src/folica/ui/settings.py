"""この PC に覚えておく、使い方の設定。図の中身は入れない。"""

from __future__ import annotations

from PySide6.QtCore import QSettings


def user_settings() -> QSettings:
    return QSettings(QSettings.defaultFormat(), QSettings.Scope.UserScope, "Folica", "Folica")

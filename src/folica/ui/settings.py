"""この PC に覚えておく、使い方の設定。図の中身は入れない。"""

from __future__ import annotations

from dataclasses import fields

from PySide6.QtCore import QSettings

from folica.model.sheet_style import SheetStyle, styles_from_text, styles_to_text
from folica.model.snap_points import SnapKinds

_OWN_STYLES = "sheet/ownStyles"
_SNAP = "snap/"
_UPDATE = "update/"


def user_settings() -> QSettings:
    return QSettings(QSettings.defaultFormat(), QSettings.Scope.UserScope, "Folica", "Folica")


def own_styles() -> tuple[SheetStyle, ...]:
    """自分で作ったシートスタイル。"""
    return styles_from_text(user_settings().value(_OWN_STYLES, ""))


def keep_own_styles(styles: tuple[SheetStyle, ...]) -> None:
    user_settings().setValue(_OWN_STYLES, styles_to_text(styles))


def snap_kinds() -> SnapKinds:
    """吸い付く相手。覚えていないものは、入れておく。"""
    kept = user_settings()
    return SnapKinds(**{f.name: str(kept.value(_SNAP + f.name, "true")).lower() != "false" for f in fields(SnapKinds)})


def keep_snap_kinds(kinds: SnapKinds) -> None:
    kept = user_settings()
    for f in fields(SnapKinds):
        kept.setValue(_SNAP + f.name, "true" if getattr(kinds, f.name) else "false")


def checks_updates() -> bool:
    """起動したときに、新しい版を確かめるか。"""
    return str(user_settings().value(_UPDATE + "check", "true")).lower() != "false"


def keep_checks_updates(on: bool) -> None:
    user_settings().setValue(_UPDATE + "check", "true" if on else "false")


def update_checked_on() -> str:
    """最後に確かめた日。"""
    return str(user_settings().value(_UPDATE + "checkedOn", ""))


def keep_update_checked_on(day: str) -> None:
    user_settings().setValue(_UPDATE + "checkedOn", day)

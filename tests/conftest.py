"""テスト共通フィクスチャ。QT_QPA_PLATFORM=offscreen は使わず windows のまま動かす。"""

from __future__ import annotations

import sys

import pytest
from PySide6.QtCore import QEvent, QSettings


@pytest.fixture(scope="session")
def qapp():
    """テストセッション全体で共有する QApplication。"""
    from PySide6.QtWidgets import QApplication

    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    yield app


@pytest.fixture(autouse=True)
def _private_settings(tmp_path_factory):
    """使っている人の設定(最近使った文字など)を、読まない・書き換えない。"""
    QSettings.setDefaultFormat(QSettings.Format.IniFormat)
    folder = tmp_path_factory.mktemp("settings")
    QSettings.setPath(QSettings.Format.IniFormat, QSettings.Scope.UserScope, str(folder))


@pytest.fixture(autouse=True)
def _cleanup_top_level_widgets():
    """各テスト後に残ったトップレベルウィンドウを閉じ、テスト間干渉を防ぐ。"""
    existing: set[int] = set()
    widgets_mod = sys.modules.get("PySide6.QtWidgets")
    if widgets_mod is not None:
        app = widgets_mod.QApplication.instance()
        if app is not None:
            existing = {id(w) for w in app.topLevelWidgets()}
    yield
    widgets_mod = sys.modules.get("PySide6.QtWidgets")
    if widgets_mod is None:
        return
    app = widgets_mod.QApplication.instance()
    if app is None:
        return
    for widget in list(app.topLevelWidgets()):
        if id(widget) in existing:
            continue
        # 未保存変更の確認ダイアログが後処理で開いて止まらないよう、close() せず破棄する
        widget.hide()
        widget.deleteLater()
    # processEvents だけでは deleteLater が実行されず、窓がたまってテストが進むほど遅くなる
    app.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    app.processEvents()

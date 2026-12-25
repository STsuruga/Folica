"""テスト共通フィクスチャ。QT_QPA_PLATFORM=offscreen は使わず windows のまま動かす。"""

from __future__ import annotations

import atexit
import ctypes
import os
import sys

import pytest
from PySide6.QtCore import QEvent, QSettings

_exit_status: list[int] = []


def pytest_sessionfinish(session, exitstatus) -> None:
    _exit_status[:] = [int(exitstatus)]


@pytest.hookimpl(trylast=True)
def pytest_unconfigure(config) -> None:
    """結果を出し終えたら、Qt の後片づけを通らずに終わる。

    全部通った後、Qt6Widgets が自分の持ち物を片づける所で、10 回に 1 回ほどプロセスごと落ちる
    (PySide6 6.11。Folica のコードは通っていない)。失敗の番号は、そのまま返す。
    """
    if _exit_status and "PySide6.QtWidgets" in sys.modules:
        atexit._run_exitfuncs()
        sys.stdout.flush()
        sys.stderr.flush()
        if sys.platform == "win32":
            # os._exit でも、Windows が DLL を外すときに Qt の後片づけを呼ぶ。それも飛ばす
            kernel32 = ctypes.WinDLL("kernel32")
            kernel32.GetCurrentProcess.restype = ctypes.c_void_p
            kernel32.TerminateProcess.argtypes = (ctypes.c_void_p, ctypes.c_uint)
            kernel32.TerminateProcess(kernel32.GetCurrentProcess(), _exit_status[0])
        os._exit(_exit_status[0])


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

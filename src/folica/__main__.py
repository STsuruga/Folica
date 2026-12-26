"""Folica の起動入口。"""

import sys

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QGuiApplication, QIcon
from PySide6.QtWidgets import QApplication

from folica import receive
from folica.render.graphica import GraphicaRenderer
from folica.render.locate import find_graphica
from folica.self_check import FLAG, run
from folica.ui.backup_controller import default_backup_folder
from folica.ui.graph_edit_controller import default_editing_folder
from folica.ui.icons import APP_ICON
from folica.ui.main_window import MainWindow
from folica.ui.parts_controller import default_parts_folder
from folica.ui.theme import apply_theme

RUNNING_NAME = "Folica-Running"  # インストーラー(packaging/folica.iss)と同じ名前


def _tell_running() -> int | None:
    """動いている間の印。インストーラーが見て、保存していない図があるうちに上書きや削除をしないようにする。"""
    if sys.platform != "win32":
        return None
    import ctypes

    create = ctypes.windll.kernel32.CreateMutexW
    create.argtypes, create.restype = [ctypes.c_void_p, ctypes.c_int, ctypes.c_wchar_p], ctypes.c_void_p
    return create(None, 0, RUNNING_NAME)


def main(argv: list[str] | None = None) -> int:
    QGuiApplication.setHighDpiScaleFactorRoundingPolicy(
        Qt.HighDpiScaleFactorRoundingPolicy.PassThrough,
    )
    args = sys.argv if argv is None else argv
    if receive.FLAG in args[1:]:  # Graphica からの使い。窓は出さない
        return receive.run(args[args.index(receive.FLAG) + 1:])
    app = QApplication(args)
    app.setApplicationName("Folica")
    app.setWindowIcon(QIcon(str(APP_ICON)))
    apply_theme(app, "light")
    if FLAG in args[1:]:
        return run(app, args[args.index(FLAG) + 1:])
    _running = _tell_running()  # 閉じるまで持っておく  # noqa: F841
    renderer = GraphicaRenderer(find_graphica)
    window = MainWindow(renderer=renderer)
    renderer.unavailable.connect(window.show_toast)
    window.graph_controller.versions_mixed.connect(lambda new, old: window.show_toast(
        f"今描いたグラフは Graphica {new}、ほかのグラフは {old} の絵です。見た目が少し違うかもしれません",
    ))
    window.backup.start(default_backup_folder())
    window.graph_edit.start(default_editing_folder())
    window.parts.start(default_parts_folder())
    QTimer.singleShot(0, window.backup.offer)
    if len(args) > 1 and args[1]:
        window.open_file(args[1], prompt_if_dirty=False)
    window.show()
    window.receive.start()
    window.updates.start()
    code = app.exec()
    window.updates.run_installer()
    return code


if __name__ == "__main__":
    raise SystemExit(main())

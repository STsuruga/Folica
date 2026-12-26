"""Folica の起動入口。"""

import sys

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import QApplication

from folica.render.graphica import GraphicaRenderer
from folica.render.locate import find_graphica
from folica.ui.backup_controller import default_backup_folder
from folica.ui.graph_edit_controller import default_editing_folder
from folica.ui.main_window import MainWindow
from folica.ui.theme import apply_theme


def main(argv: list[str] | None = None) -> int:
    QGuiApplication.setHighDpiScaleFactorRoundingPolicy(
        Qt.HighDpiScaleFactorRoundingPolicy.PassThrough,
    )
    args = sys.argv if argv is None else argv
    app = QApplication(args)
    app.setApplicationName("Folica")
    apply_theme(app, "light")
    renderer = GraphicaRenderer(find_graphica)
    window = MainWindow(renderer=renderer)
    renderer.unavailable.connect(window.show_toast)
    window.graph_controller.versions_mixed.connect(lambda new, old: window.show_toast(
        f"今描いたグラフは Graphica {new}、ほかのグラフは {old} の絵です。見た目が少し違うかもしれません",
    ))
    window.backup.start(default_backup_folder())
    window.graph_edit.start(default_editing_folder())
    if len(args) > 1 and args[1]:
        window.open_file(args[1], prompt_if_dirty=False)
    window.show()
    QTimer.singleShot(0, window.backup.offer)
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())

"""Folica の起動入口。"""

import sys

from PySide6.QtCore import Qt
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import QApplication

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
    window = MainWindow()
    if len(args) > 1 and args[1]:
        window.open_file(args[1], prompt_if_dirty=False)
    window.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())

"""应用入口。"""
from __future__ import annotations

import sys
import traceback

from PySide6.QtGui import QFont
from PySide6.QtWidgets import QApplication, QMessageBox

from core.config import LOG_DIR, ensure_dirs
from core.context import AppContext
from ui.main_window import MainWindow
from ui.theme import DARK_QSS


def _install_excepthook() -> None:
    def hook(exc_type, exc_value, exc_tb):
        text = "".join(traceback.format_exception(exc_type, exc_value, exc_tb))
        ensure_dirs()
        try:
            (LOG_DIR / "app.log").open("a", encoding="utf-8").write(text + "\n")
        except Exception:
            pass
        QMessageBox.critical(None, "程序异常", text[-1500:])
    sys.excepthook = hook


def main() -> int:
    ensure_dirs()
    app = QApplication(sys.argv)
    app.setApplicationName("HikDeviceSync")
    app.setStyle("Fusion")
    app.setFont(QFont("Microsoft YaHei UI", 9))
    app.setStyleSheet(DARK_QSS)
    _install_excepthook()

    ctx = AppContext()
    window = MainWindow(ctx)
    window.show()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())

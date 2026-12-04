"""程序入口：python -m app.main [数据文件路径]"""
from __future__ import annotations

import os
import sys

os.environ.setdefault("QT_API", "PySide6")


def main() -> int:
    from PySide6.QtGui import QIcon
    from PySide6.QtWidgets import QApplication

    from .ui.shell import MainWindow

    app = QApplication(sys.argv)
    app.setApplicationName("DataLens")
    win = MainWindow()
    win.show()

    args = [a for a in sys.argv[1:] if not a.startswith("-")]
    if args and os.path.exists(args[0]):
        win.load_path(args[0])
    elif os.environ.get("DATALENS_DEMO"):
        win.load_demo()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())

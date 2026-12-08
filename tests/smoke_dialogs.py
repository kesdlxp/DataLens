"""目录/文件选择框的自动化测试。python3 tests/smoke_dialogs.py

界面里的 QFileDialog 用 DontUseNativeDialog，所以可以被脚本驱动：
用 QTimer 在对话框进入模态循环后执行"选中目标 + 点确定/取消"，
再断言主窗口真的按选择结果加载了数据。
"""
from __future__ import annotations

import os
import sys

import _support  # noqa: F401,E402  Windows 控制台切 UTF-8，避免打印 ✓ 等符号时崩溃

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("MPLBACKEND", "agg")
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from PySide6.QtCore import QItemSelectionModel, QTimer  # noqa: E402
from PySide6.QtWidgets import (  # noqa: E402
    QDialogButtonBox,
    QFileDialog,
    QListWidget,
    QTreeView,
)
from PySide6.QtWidgets import QApplication  # noqa: E402

from app.ui.shell import MainWindow  # noqa: E402

SAMPLES = os.path.join(ROOT, "data", "samples")
CREDIT = os.path.join(SAMPLES, "信用卡数据集.csv")
ASHARE = os.path.join(SAMPLES, "上证A股")
problems: list[str] = []
how: dict[str, str] = {}


def accept_with(dlg: QFileDialog, target: str) -> None:
    """在对话框的模态循环里选中 target 并点「选择/打开」按钮。"""
    def act():
        box = dlg.findChild(QDialogButtonBox)
        btn = box.button(QDialogButtonBox.Open) or box.button(QDialogButtonBox.Ok)
        if btn is None:
            problems.append("对话框里找不到确定按钮")
            dlg.reject()
            return
        if os.path.isfile(target):
            dlg.selectFile(os.path.basename(target))
            how["file"] = "selectFile+确定按钮"
        elif select_row_in_view(dlg, os.path.basename(target)):
            how["dir"] = "在视图里点选文件夹+确定按钮"
        else:
            # 视图里没找到就退回到目录路径本身，仍走同一条确定按钮
            dlg.setDirectory(target)
            how["dir"] = "退回 setDirectory+确定按钮"
        btn.click()

    QTimer.singleShot(0, act)


def select_row_in_view(dlg: QFileDialog, name: str) -> bool:
    """在文件对话框的列表/树视图里选中名为 name 的条目。"""
    for view_cls in (QTreeView, QListWidget):
        view = dlg.findChild(view_cls)
        if view is None:
            continue
        if isinstance(view, QListWidget):
            for i in range(view.count()):
                if view.item(i).text() == name:
                    view.setCurrentRow(i)
                    return True
            continue
        model = view.model()
        root = view.rootIndex()
        for r in range(model.rowCount(root)):
            idx = model.index(r, 0, root)
            if idx.data() == name:
                view.selectionModel().select(idx, QItemSelectionModel.Select | QItemSelectionModel.Rows)
                view.setCurrentIndex(idx)
                return True
    return False


def reject_later(dlg: QFileDialog) -> None:
    QTimer.singleShot(0, dlg.reject)


def main() -> int:
    app = QApplication(sys.argv)
    win = MainWindow()
    win.resize(1400, 860)
    win.show()
    app.processEvents()

    if not (os.path.exists(CREDIT) and os.path.isdir(ASHARE)):
        print("缺少 data/samples 里的样例数据，先运行 tests/smoke_ui.py 或手动放入")
        return 2

    # 1) 文件选择框：选信用卡数据集
    dlg = win._file_dialog(SAMPLES)
    accept_with(dlg, CREDIT)
    win.open_file(dialog=dlg)
    app.processEvents()
    if win.ds is None or win.ds.df.shape[1] != 23:
        problems.append(f"文件选择框未能加载信用卡数据（当前 {None if not win.ds else win.ds.shape_text}）")
    else:
        print(f"[文件框] 已加载 {win.ds.shape_text}，来源={os.path.basename(win.ds.source)}")

    # 2) 目录选择框：选上证A股文件夹
    dlg2 = win._directory_dialog(SAMPLES)
    accept_with(dlg2, ASHARE)
    win.open_folder(dialog=dlg2)
    app.processEvents()
    if win.ds is None or win.ds.group_col is None:
        problems.append("目录选择框未能加载 A股文件夹")
    else:
        stocks = win.ds.df[win.ds.group_col].nunique() if win.ds.group_col else 0
        print(f"[目录框] 已加载 {win.ds.shape_text}，{stocks} 个来源文件，时间列={win.ds.index_col}")
        if stocks < 2:
            problems.append(f"目录合并后分组数异常：{stocks}")

    # 3) 取消路径：不应改变已加载的数据
    how_dir = how.get("dir", "")
    keep = win.ds
    dlg3 = win._directory_dialog(SAMPLES)
    reject_later(dlg3)
    win.open_folder(dialog=dlg3)
    app.processEvents()
    if win.ds is not keep:
        problems.append("取消对话框后数据被意外替换")
    else:
        print("[取消] 数据保持不变 ✓")

    # 4) 指向一个空目录：应给出失败提示而不是崩掉
    empty = os.path.join(ROOT, "artifacts", "_empty_dir")
    os.makedirs(empty, exist_ok=True)
    keep2 = win.ds
    dlg4 = win._directory_dialog(empty)
    accept_with(dlg4, empty)
    win.open_folder(dialog=dlg4)
    app.processEvents()
    if win.ds is not keep2:
        problems.append("空目录不应导致数据被替换")
    else:
        print(f"[空目录] 状态栏提示：{win.statusBar().currentMessage()[:40]}…")
    os.rmdir(empty)

    print("选择方式：", {**how, "dir(第2步)": how_dir})
    if "点选" not in how_dir:
        print("提示：目录条目没能在视图里点选，本次只验证了 setDirectory 路径（视图结构随 Qt 版本可能变化）")
    print("问题：", problems or "无")
    return 1 if problems else 0


if __name__ == "__main__":
    raise SystemExit(main())

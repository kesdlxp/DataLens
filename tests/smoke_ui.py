"""界面自检：离屏跑通四个页签并截图。python3 tests/smoke_ui.py"""
from __future__ import annotations

import os
import sys

import _support  # noqa: F401,E402  Windows 控制台切 UTF-8，避免打印 ✓ 等符号时崩溃

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("MPLBACKEND", "agg")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from PySide6.QtCore import Qt  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from app.core import io as dsio  # noqa: E402
from app.ui.shell import MainWindow  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SHOTS = os.path.join(ROOT, "artifacts", "shots")
DATA = os.path.join(ROOT, "data", "demo_sales.csv")


def main() -> int:
    os.makedirs(SHOTS, exist_ok=True)
    if not os.path.exists(DATA):
        dsio.make_demo_dataset(DATA)
    app = QApplication(sys.argv)
    win = MainWindow()
    win.resize(1420, 880)
    win.load_path(DATA)
    win.show()
    app.processEvents()
    if win.overview.preview_table.rowCount() == 0:
        problems.append("数据预览表为空")
    if win.overview.preview_plot.canvas is not None:
        problems.append("初始状态不应已有画布")
    # 双击左侧变量应填入当前页第一个变量框
    win.tabs.setCurrentIndex(1)
    for i in range(win.var_list.count()):
        item = win.var_list.item(i)
        if item.data(Qt.UserRole) == "销售额":
            win._use_variable(item)
            break
    if win.observer.col.currentText() != "销售额":
        problems.append(f"双击变量没有填入观察页：{win.observer.col.currentText()}")

    problems = []

    # ① 总览
    win.tabs.setCurrentIndex(0)
    win.overview._preview()
    area = win.overview.preview_plot
    ax0 = area.canvas.figure.axes[0]
    from types import SimpleNamespace

    xm = sum(ax0.get_xlim()) / 2
    ym = sum(ax0.get_ylim()) / 2
    area._on_scroll(SimpleNamespace(inaxes=ax0, xdata=xm, ydata=ym, button="up"))
    area.reset_view()  # 图表交互复位不应报错
    app.processEvents()
    win.grab().save(os.path.join(SHOTS, "01_overview.png"))

    # ② 单变量：每个异常值方法都跑一遍
    win.tabs.setCurrentIndex(1)
    win.observer.col.setCurrentText("销售额")
    for i in range(win.observer.method.count()):
        win.observer.method.setCurrentIndex(i)
        win.observer.refresh()
        app.processEvents()
    win.grab().save(os.path.join(SHOTS, "02_observer.png"))
    if win.observer.out_table.rowCount() == 0:
        problems.append("异常值表为空")

    # ③ 对比：三种模式
    win.tabs.setCurrentIndex(2)
    for idx, tag in [(0, "03a_group"), (1, "03b_columns"), (2, "03c_period")]:
        win.comparator.mode_group.buttons()[idx].setChecked(True)
        win.comparator._switch()
        win.comparator.refresh()
        app.processEvents()
        win.grab().save(os.path.join(SHOTS, f"{tag}.png"))
    if win.comparator.table.rowCount() == 0:
        problems.append("对比结果表为空")
    headers = [win.comparator.table.horizontalHeaderItem(i).text() for i in range(win.comparator.table.columnCount())]
    if "期间" not in headers:
        problems.append(f"时间段对比表缺少期间列：{headers}")

    # ④ 回归
    win.tabs.setCurrentIndex(3)
    win.modeler.y.setCurrentText("销售额")
    win.modeler.vars.load(win.ds, exclude="销售额")
    win.modeler.vars.set_all(True)
    win.modeler.refresh()
    app.processEvents()
    win.grab().save(os.path.join(SHOTS, "04_modeler.png"))
    n_eq = win.modeler.eq_table.rowCount()
    if n_eq < 3:
        problems.append(f"候选方程只有 {n_eq} 个")
    if n_eq:
        win.modeler.eq_table.setCurrentCell(1, 0)
        app.processEvents()
        win.grab().save(os.path.join(SHOTS, "05_model_selected.png"))

    # 换一列因变量，确保不写死；切换因变量会清空勾选，需重新全选
    for yname in win.ds.numeric_cols:
        win.modeler.y.setCurrentText(yname)
        win.modeler.vars.set_all(True)
        win.modeler.refresh()
        app.processEvents()
        if win.modeler.eq_table.rowCount() == 0:
            problems.append(f"因变量={yname} 时没有方程")

    # 导出图表
    win.export_charts()

    print("截图目录：", SHOTS)
    print("候选方程数：", n_eq)
    print("问题：", problems or "无")
    return 1 if problems else 0


if __name__ == "__main__":
    raise SystemExit(main())

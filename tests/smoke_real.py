"""用两份真实数据在界面上跑一遍。python3 tests/smoke_real.py"""
from __future__ import annotations

import os
import sys

import _support  # noqa: F401,E402  Windows 控制台切 UTF-8，避免打印 ✓ 等符号时崩溃

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("MPLBACKEND", "agg")
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from PySide6.QtWidgets import QApplication  # noqa: E402

from app.ui.shell import MainWindow  # noqa: E402

SHOTS = os.path.join(ROOT, "artifacts", "shots_real")
CREDIT = os.path.join(ROOT, "data", "samples", "信用卡数据集.csv")
ASHARE = os.path.join(ROOT, "data", "samples", "上证A股")


def shot(win, name):
    win.grab().save(os.path.join(SHOTS, f"{name}.png"))


def main() -> int:
    import time

    t0 = time.time()
    os.makedirs(SHOTS, exist_ok=True)
    app = QApplication(sys.argv)
    win = MainWindow()
    win.resize(1500, 900)
    problems = []

    # Qt 槽函数里的异常默认只打印不抛出，这里抓下来当作失败，避免"测试通过但图没画出来"
    import traceback

    def hook(kind, value, tb):
        problems.append("未捕获异常：" + "".join(traceback.format_exception(kind, value, tb))[-300:])

    sys.excepthook = hook

    # ---------------- 信用卡数据集：二分类 Logistic ----------------
    win.load_path(CREDIT)
    app.processEvents()
    ds = win.ds
    print(f"[信用卡] {ds.shape_text}，模型池 {len(ds.model_pool)} 列，排除 {len(ds.suspect_cols)} 列")
    if len(ds.suspect_cols) != 3:
        problems.append(f"泄漏/标识列识别异常：{ds.suspect_cols}")
    win.tabs.setCurrentIndex(0)
    win.overview._preview()
    app.processEvents()
    shot(win, "01_credit_overview")

    win.tabs.setCurrentIndex(1)
    win.observer.col.setCurrentText("累计使用月数")
    win.observer.refresh()
    app.processEvents()
    shot(win, "02_credit_observer")

    win.tabs.setCurrentIndex(2)
    win.comparator.mode_group.buttons()[0].setChecked(True)
    win.comparator._switch()
    win.comparator.ycol.setCurrentText("信用卡额度")
    win.comparator.bycol.setCurrentText("是否流失")
    win.comparator.refresh()
    app.processEvents()
    shot(win, "03_credit_group")
    if "p=" not in win.comparator.test_lbl.text():
        problems.append("分组检验结论未生成")

    win.tabs.setCurrentIndex(3)
    win.modeler.y.load_specific(ds, list(ds.numeric_cols) + list(ds.binary_cols), prefer="是否流失")
    win.modeler.vars.load(ds, exclude="是否流失")
    win.modeler.vars.set_all(True)
    win.modeler.refresh()
    app.processEvents()
    shot(win, "04_credit_logistic")
    n_eq = win.modeler.eq_table.rowCount()
    if n_eq < 3:
        problems.append(f"Logistic 候选方程只有 {n_eq} 个")
    best = win.modeler.results[0] if win.modeler.results else None
    if best is not None:
        print(f"  最优模型 kind={best.kind} AUC(cv)={best.metrics.get('cv_auc', float('nan')):.3f}")
        if best.kind != "logit":
            problems.append("二分类因变量没有走 Logistic")
        if best.metrics.get("cv_auc", 0) > 0.95:
            problems.append("AUC 过高，疑似仍有标签泄漏")
        win.modeler.eq_table.setCurrentCell(0, 0)
        app.processEvents()
        shot(win, "05_credit_logistic_detail")

    # ---------------- 上证A股：文件夹 + 派生列 + 回归 ----------------
    win.load_path(ASHARE)
    app.processEvents()
    ds = win.ds
    print(f"[A股] {ds.shape_text}，分组列={ds.group_col}，时间列={ds.index_col}")
    if ds.group_col is None or ds.shape_text.startswith("0"):
        problems.append("文件夹合并异常")

    win.tabs.setCurrentIndex(2)
    win.comparator.mode_group.buttons()[0].setChecked(True)
    win.comparator._switch()
    win.comparator.ycol.setCurrentText("涨跌幅(%)")
    win.comparator.bycol.setCurrentText("简称")
    win.comparator.kind.setCurrentText("小提琴图")
    win.comparator.refresh()
    app.processEvents()
    shot(win, "06_ashare_by_stock")

    win.tabs.setCurrentIndex(1)
    win.observer.col.setCurrentText("涨跌幅(%)")
    win.observer.method.setCurrentText("MAD（稳健，抗污染）")
    win.observer.refresh()
    app.processEvents()
    shot(win, "07_ashare_outliers")

    # 派生列：走真实的对话框控件（不 exec，直接触发它的"确定"逻辑）
    from PySide6.QtWidgets import QListWidget

    dlg, apply_cb = win._derive_dialog()
    base_list = dlg.findChild(QListWidget)
    if base_list is None or base_list.count() == 0:
        problems.append("派生对话框没有可选的数值列")
    for i in range(base_list.count()):
        base_list.item(i).setSelected(base_list.item(i).text() in ("收盘价(元)", "换手率(%)"))
    ok = apply_cb()
    app.processEvents()
    if not ok:
        problems.append("派生对话框确定后未生成新列")
    new = win.ds
    print(f"[派生] 现有 {new.df.shape[1]} 列，其中派生列 {sum('·' in c for c in new.names)} 个")
    # 换数据集会清空其他页签的旧图（避免把上一份数据的图当成本次结果），这里重新生成
    win.tabs.setCurrentIndex(0)
    win.overview._preview()
    win.tabs.setCurrentIndex(1)
    win.observer.refresh()
    win.tabs.setCurrentIndex(2)
    win.comparator.refresh()
    app.processEvents()
    win.tabs.setCurrentIndex(3)
    win.modeler.y.load_specific(new, list(new.numeric_cols), prefer="涨跌幅(%)")
    win.modeler.vars.load(new, exclude="涨跌幅(%)")
    win.modeler.vars.set_all(True)
    win.modeler.refresh()
    app.processEvents()
    shot(win, "08_ashare_regression")
    if win.modeler.eq_table.rowCount() == 0:
        problems.append("A股回归没有产出方程")
    top = win.modeler.results[0] if win.modeler.results else None
    if top:
        print(f"  最优：{top.equation[:70]} R²={top.metrics['r2_level']:.4f}")

    # 每个绘图区都必须真的画出图（Qt 槽里的异常会被吞掉，只能靠这个兜底检查）
    for name, area in [
        ("总览", win.overview.preview_plot),
        ("趋势", win.observer.trend_plot),
        ("分布", win.observer.dist_plot),
        ("对比", win.comparator.plot),
        ("回归主图", win.modeler.fit_plot),
        ("模型验证", win.modeler.val_plot),
    ]:
        if area.canvas is None:
            problems.append(f"{name} 未生成图像")

    print(f"\n截图目录：{SHOTS}    用时 {time.time()-t0:.1f}s")
    print("问题：", problems or "无")
    return 1 if problems else 0


if __name__ == "__main__":
    raise SystemExit(main())

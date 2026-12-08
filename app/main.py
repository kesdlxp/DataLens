"""程序入口：python -m app.main [数据文件路径]"""
from __future__ import annotations

import os
import sys

os.environ.setdefault("QT_API", "PySide6")


def _render_probe(win) -> str:
    """让每个分析页真的画一次图：验证 matplotlib 后端与 Qt 画布在冻结环境下可用。"""
    win.tabs.setCurrentIndex(1)
    win.observer.refresh()
    win.tabs.setCurrentIndex(2)
    win.comparator.refresh()
    win.tabs.setCurrentIndex(3)
    win.modeler.refresh()
    win.tabs.setCurrentIndex(4)
    win.tvm.sub.setCurrentIndex(0)
    win.tvm._run_compound()
    canvases = sum(1 for area in win.findChildren(_plot_area_type()) if area.canvas is not None)
    if canvases == 0:
        raise RuntimeError("没有任何画布被创建，说明图表在打包版里画不出来")
    return f"{canvases} 张画布已渲染"


def _plot_area_type():
    from .ui.widgets import PlotArea

    return PlotArea


def selfcheck(win) -> int:
    """在真实运行环境里跑一遍关键链路，供打包产物自证可用。

    源码运行与 PyInstaller 产物走同一段代码，能抓出只在冻结环境暴露的问题
    （资源路径、matplotlib 后端、Qt 插件、依赖的数据文件）。
    """
    import numpy as np

    from .core import models as mdl
    from .core import stats as st
    from .core import tvm

    results: list[tuple[str, str]] = []

    def case(name, fn):
        try:
            results.append((name, f"OK　{fn() or ''}"))
        except Exception as e:
            results.append((name, f"FAIL　{type(e).__name__}: {e}"))

    def loaded_ds():
        if win.ds is None:
            raise RuntimeError("没有加载到数据")
        return win.ds

    def has_numeric(ds, need=2):
        if len(ds.numeric_cols) < need:
            raise RuntimeError(f"数值列不足 {need} 个")
        return ds

    case("数据已加载", lambda: loaded_ds().shape_text)
    case("列类型推断", lambda: f"数值 {len(loaded_ds().numeric_cols)} 列，类别 {len(loaded_ds().category_cols)} 列")
    case("异常检测", lambda: f"{st.detect_outliers(has_numeric(loaded_ds(), 1), loaded_ds().numeric_cols[0], 'IQR（四分位距）').count} 个命中")
    case("回归搜索", lambda: f"{len(mdl.search_equations(loaded_ds(), loaded_ds().numeric_cols[0], loaded_ds().numeric_cols[1:4], top=3))} 个候选方程")
    case("单利公式", lambda: abs(tvm.si_fv(100, 0.10, 1) - 110.0) < 1e-9 and "100×10%×1 = 110")
    case("EAR 公式", lambda: abs(tvm.ear(0.05, 2) - 0.050625) < 1e-12 and "半年复利 5% → 5.0625%")
    case("连续复利极限", lambda: abs(tvm.cc_fv(100, 0.10, 5) - 100 * np.e ** 0.5) < 1e-6 and "频数 m→∞")
    case("图表渲染", lambda: _render_probe(win))
    case("导出目录可写", lambda: win._chart_export_dir())

    bad = [n for n, s in results if s.startswith("FAIL")]
    for name, status in results:
        print(f"  {'✓' if not status.startswith('FAIL') else '✗'} {name:<12} {status}")
    print(f"自检结果：{len(results) - len(bad)}/{len(results)} 通过")
    return 1 if bad else 0


def main() -> int:
    from PySide6.QtWidgets import QApplication

    from .ui.shell import MainWindow

    app = QApplication(sys.argv)
    app.setApplicationName("DataLens")
    # Fusion 是 Qt 自带的自绘风格：不调用系统原生控件，Win/Mac/Linux 上长得一模一样，
    # 也让下面的样式表能真正生效（原生风格会忽略大部分 QSS 子控件）。
    app.setStyle("Fusion")
    win = MainWindow()
    win.show()

    args = [a for a in sys.argv[1:] if not a.startswith("-")]
    check = "--selfcheck" in sys.argv
    if args:
        win.load_path(args[0])
    elif check or os.environ.get("DATALENS_DEMO"):
        win.load_demo()

    if check:
        code = selfcheck(win)
        sys.stdout.flush()
        return code
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())

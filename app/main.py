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


def install_crash_hook(app) -> None:
    """未捕获异常必须留下痕迹。

    --windowed 打包后没有控制台，异常会静默消失，用户只会以为"软件打不开"。
    这里把完整 traceback 写到可写目录并弹窗告知路径。
    """
    import traceback

    from .core import paths

    def hook(kind, value, tb):
        text = "".join(traceback.format_exception(kind, value, tb))
        head = (f"DataLens 遇到未处理的错误\n\n{kind.__name__}: {value}\n\n"
                f"Python: {sys.version.split()[0]}\n"
                f"冻结环境: {bool(getattr(sys, 'frozen', False))}\n"
                f"程序目录: {paths.app_root()}\n\n完整堆栈：\n{text}")
        path = paths.write_crash_log(head)
        # 只有打包版才弹窗：源码运行有控制台可看，CI 里弹模态框会直接卡死流程。
        if not getattr(sys, "frozen", False):
            print(head, file=sys.stderr)
            return
        try:
            from PySide6.QtWidgets import QMessageBox

            box = QMessageBox()
            box.setIcon(QMessageBox.Critical)
            box.setWindowTitle("DataLens 出错了")
            box.setText(f"{kind.__name__}: {value}")
            box.setInformativeText(f"详细堆栈已保存到：\n{path or '（日志写入失败，请查看控制台）'}")
            box.setDetailedText(text)
            box.exec()
        except Exception:
            print(head, file=sys.stderr)

    sys.excepthook = hook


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
    lines = [f"{'✓' if not s.startswith('FAIL') else '✗'} {n}　{s}" for n, s in results]
    verdict = f"{len(results) - len(bad)}/{len(results)} 通过"
    for name, status in results:
        print(f"  {'✓' if not status.startswith('FAIL') else '✗'} {name:<12} {status}")
    print(f"自检结果：{verdict}")

    # --windowed 的 Windows 产物没有控制台，stdout 会被丢弃；
    # 再写一份报告文件，CI 与用户都能看到具体是哪一项挂了。
    try:
        import platform
        from datetime import datetime

        from .core import paths

        d = paths.writable_dir("logs")
        report = os.path.join(d, f"自检报告_{datetime.now():%Y%m%d_%H%M%S}.txt")
        with open(report, "w", encoding="utf-8") as fh:
            fh.write(f"DataLens 自检报告　{datetime.now():%Y-%m-%d %H:%M:%S}\n")
            fh.write(f"平台：{platform.platform()}　冻结：{bool(getattr(sys, 'frozen', False))}\n")
            fh.write(f"程序目录：{paths.app_root()}\n\n")
            fh.write("\n".join(lines))
            fh.write(f"\n\n结论：{verdict}\n")
        print(f"报告已写入：{report}")
    except Exception as e:
        print(f"报告写入失败：{type(e).__name__}: {e}")

    return 1 if bad else 0


def main() -> int:
    from PySide6.QtWidgets import QApplication

    from .ui.shell import MainWindow

    app = QApplication(sys.argv)
    app.setApplicationName("DataLens")
    install_crash_hook(app)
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

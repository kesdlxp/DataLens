"""主窗口：工具栏 + 左侧变量树 + 中间功能页 + 右侧结论面板。"""
from __future__ import annotations

import os
from datetime import datetime

from PySide6.QtCore import Qt, QUrl
from PySide6.QtGui import QAction, QColor, QDesktopServices, QFont
from PySide6.QtWidgets import (
    QApplication,
    QComboBox,
    QDialog,
    QDockWidget,
    QFileDialog,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QMainWindow,
    QTabWidget,
    QTextBrowser,
    QToolBar,
    QVBoxLayout,
    QWidget,
)

from ..core import io as dsio
from .tabs import ComparatorTab, ModelerTab, ObserverTab, OverviewTab
from .tvm_tab import TvmTab

STYLE = """
* { font-family: "PingFang SC", "Microsoft YaHei", "Segoe UI", sans-serif; font-size: 13px; }
QMainWindow, QWidget { background: #f7f8fa; color: #1f2937; }
QToolBar { background: #ffffff; border-bottom: 1px solid #e6e8eb; padding: 6px 10px; spacing: 8px; }
QToolBar QLabel { color: #6b7280; }
QPushButton { background: #ffffff; border: 1px solid #d6d9de; border-radius: 7px; padding: 6px 14px; }
QPushButton:hover { background: #f1f5f9; border-color: #94a3b8; }
QPushButton:pressed { background: #e2e8f0; }
QPushButton#Primary { background: #2563eb; color: white; border: none; font-weight: 600; }
QPushButton#Primary:hover { background: #1d4ed8; }
QComboBox, QSpinBox, QDoubleSpinBox { background: white; border: 1px solid #d6d9de; border-radius: 6px; padding: 4px 8px; }
QTabWidget::pane { border: none; background: transparent; }
QTabBar::tab { background: transparent; padding: 9px 18px; border-bottom: 2px solid transparent; color: #6b7280; }
QTabBar::tab:selected { color: #2563eb; border-bottom: 2px solid #2563eb; font-weight: 600; }
QGroupBox#Card { background: white; border: 1px solid #e6e8eb; border-radius: 10px; margin-top: 12px; padding-top: 6px; }
QGroupBox#Card::title { subcontrol-origin: margin; left: 12px; color: #374151; font-weight: 600; }
QTableWidget { background: white; border: 1px solid #e6e8eb; border-radius: 8px; gridline-color: #f1f3f5; }
QHeaderView::section { background: #f3f4f6; border: none; border-bottom: 1px solid #e6e8eb; padding: 6px 8px; color: #4b5563; font-weight: 600; }
QListWidget { background: white; border: 1px solid #e6e8eb; border-radius: 8px; padding: 4px; }
QLabel[role="muted"] { color: #6b7280; }
QLabel[role="hint"] { color: #9ca3af; }
QFrame[role="line"] { color: #e6e8eb; }
QDockWidget::title { background: #f3f4f6; padding: 6px 10px; }
QStatusBar { background: #ffffff; color: #6b7280; }
QCheckBox, QRadioButton { spacing: 6px; }
"""

DARK = """
* { color: #e5e7eb; }
QMainWindow, QWidget { background: #16181d; }
QToolBar { background: #1d2026; border-bottom: 1px solid #2a2e36; }
QPushButton, QComboBox, QSpinBox, QDoubleSpinBox, QTableWidget, QListWidget {
  background: #1d2026; border-color: #343941; }
QGroupBox#Card { background: #1d2026; border-color: #2a2e36; }
QHeaderView::section { background: #23272e; border-color: #2a2e36; }
QTabBar::tab { color: #9ca3af; }
QTabBar::tab:selected { color: #60a5fa; border-bottom: 2px solid #60a5fa; }
"""


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("DataLens 数据分析与回归建模")
        self.resize(1420, 880)
        self.ds = None
        self._dark = False

        tb = QToolBar()
        tb.setMovable(False)
        self.addToolBar(tb)
        tb.addWidget(QLabel("  DataLens "))
        for text, slot, tip in [
            ("打开数据…", self.open_file, "单个 CSV / Excel / JSON 文件"),
            ("打开文件夹…", self.open_folder, "同结构的多个文件，如按股票分文件的日线数据"),
            ("载入演示数据", self.load_demo, ""),
            ("时序派生列…", self.derive_columns, "生成收益率 / 差分 / 滞后项"),
        ]:
            act = QAction(text, self)
            act.triggered.connect(slot)
            if tip:
                act.setToolTip(tip)
            tb.addAction(act)
        tb.addSeparator()
        for text, slot in [
            ("导出图表", self.export_charts),
            ("深色/浅色", self.toggle_theme),
        ]:
            act = QAction(text, self)
            act.triggered.connect(slot)
            tb.addAction(act)
        tb.addWidget(QLabel("      "))
        self.path_label = QLabel("未加载数据")
        self.path_label.setProperty("role", "muted")
        tb.addWidget(self.path_label)

        self.tabs = QTabWidget()
        self.overview = OverviewTab()
        self.observer = ObserverTab()
        self.comparator = ComparatorTab()
        self.modeler = ModelerTab()
        self.tvm = TvmTab()
        for w, name in [
            (self.overview, "① 数据总览"),
            (self.observer, "② 变化 · 范围 · 异常"),
            (self.comparator, "③ 对比分析"),
            (self.modeler, "④ 回归建模与方程"),
            (self.tvm, "⑤ 货币时间价值"),
        ]:
            w.explain.connect(self.set_explain)
            self.tabs.addTab(w, name)

        container = QWidget()
        lay = QVBoxLayout(container)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.addWidget(self.tabs)
        self.setCentralWidget(container)

        # 左侧变量树
        self.var_list = QListWidget()
        left = QWidget()
        ll = QVBoxLayout(left)
        ll.setContentsMargins(10, 10, 6, 10)
        head = QLabel("变量")
        head.setFont(QFont("", 11, QFont.Bold))
        ll.addWidget(head)
        ll.addWidget(self.var_list, 1)
        self.hint_lbl = QLabel("列类型由程序自动推断，未写死任何列名。\n\n双击列名可把它填入当前页的第一个选择框。")
        self.hint_lbl.setProperty("role", "muted")
        self.hint_lbl.setWordWrap(True)
        ll.addWidget(self.hint_lbl)
        dock = QDockWidget("数据", self)
        dock.setWidget(left)
        dock.setFeatures(QDockWidget.DockWidgetMovable)
        dock.setMinimumWidth(210)
        self.addDockWidget(Qt.LeftDockWidgetArea, dock)

        # 右侧结论面板
        self.explain_view = QTextBrowser()
        self.explain_view.setOpenExternalLinks(False)
        self.explain_view.setStyleSheet("background:white;border:1px solid #e6e8eb;border-radius:8px;padding:10px;")
        rd = QWidget()
        rl = QVBoxLayout(rd)
        rl.setContentsMargins(6, 10, 10, 10)
        t = QLabel("分析结论")
        t.setFont(QFont("", 11, QFont.Bold))
        rl.addWidget(t)
        rl.addWidget(self.explain_view, 1)
        dock2 = QDockWidget("说明", self)
        dock2.setWidget(rd)
        dock2.setFeatures(QDockWidget.DockWidgetMovable)
        dock2.setMinimumWidth(260)
        self.addDockWidget(Qt.RightDockWidgetArea, dock2)

        self.statusBar().showMessage("就绪")
        self.setStyleSheet(STYLE)
        self.set_explain("欢迎使用 DataLens。第一步：打开你的数据文件，或点「载入演示数据」体验完整流程。")

    # ---------- 数据 ----------
    def _file_dialog(self, start: str) -> QFileDialog:
        dlg = QFileDialog(self, "选择数据文件", start)
        dlg.setNameFilter("数据文件 (*.csv *.CSV *.xlsx *.xls *.json);;所有文件 (*)")
        dlg.setFileMode(QFileDialog.ExistingFile)
        # 不用原生面板：既能被自动化脚本驱动，也保证在无桌面环境下行为一致
        dlg.setOption(QFileDialog.DontUseNativeDialog, True)
        return dlg

    def _directory_dialog(self, start: str) -> QFileDialog:
        dlg = QFileDialog(self, "选择包含同结构数据文件的文件夹", start)
        dlg.setFileMode(QFileDialog.Directory)
        dlg.setOption(QFileDialog.ShowDirsOnly, True)
        dlg.setOption(QFileDialog.DontUseNativeDialog, True)
        return dlg

    def open_file(self, dialog: QFileDialog | None = None):
        dlg = dialog or self._file_dialog(os.path.expanduser("~/Desktop"))
        if dlg.exec() != QDialog.Accepted:
            return
        files = dlg.selectedFiles()
        if files:
            self.load_path(files[0])

    def open_folder(self, start: str | None = None, dialog: QFileDialog | None = None):
        dlg = dialog or self._directory_dialog(start or os.path.expanduser("~/Desktop"))
        if dlg.exec() != QDialog.Accepted:
            return
        sel = dlg.selectedFiles()
        path = sel[0] if sel else dlg.directory().path()
        if os.path.isdir(path):
            self.load_folder_path(path)

    def load_demo(self):
        here = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        path = os.path.join(os.path.dirname(here), "data", "demo_sales.csv")
        if not os.path.exists(path):
            dsio.make_demo_dataset(path)
        self.load_path(path)

    def load_folder_path(self, folder: str, max_files: int = 300):
        self.statusBar().showMessage(f"正在合并 {folder} 下的文件…")
        QApplication.processEvents()
        try:
            ds = dsio.load_folder(folder, max_files=max_files)
        except Exception as e:
            self.statusBar().showMessage(f"加载失败：{e}")
            return
        self._apply_dataset(ds)

    def derive_columns(self):
        """时序派生：把价格水平转成收益率/差分/滞后，供时间序列建模使用。"""
        if self.ds is None:
            self.statusBar().showMessage("请先加载数据")
            return
        dlg, apply_cb = self._derive_dialog()
        if dlg.exec() == QDialog.Accepted:
            apply_cb()

    def _derive_dialog(self):
        from PySide6.QtWidgets import (
            QCheckBox,
            QDialog,
            QDialogButtonBox,
            QVBoxLayout,
        )

        from ..core import derive as dv

        dlg = QDialog(self)
        dlg.setWindowTitle("生成时间序列派生列")
        lay = QVBoxLayout(dlg)
        lay.addWidget(QLabel("基准数值列（可多选）："))
        base = QListWidget()
        base.setSelectionMode(QListWidget.ExtendedSelection)
        for c in self.ds.numeric_cols[:40]:
            base.addItem(QListWidgetItem(c))
        if self.ds.numeric_cols:
            base.item(0).setSelected(True)
        lay.addWidget(base)
        lay.addWidget(QLabel("派生方式："))
        ops = []
        for key, label in dv.OP_LABELS.items():
            cb = QCheckBox(label)
            cb.setChecked(key in ("pct", "lag1", "vol20"))
            ops.append((key, cb))
            lay.addWidget(cb)
        grp = QComboBox()
        grp.addItem("不分组（整表按时间排序）")
        for c in self.ds.category_cols[:20]:
            grp.addItem(f"按「{c}」分组", c)
        if self.ds.group_col:
            idx = grp.findData(self.ds.group_col)
            if idx >= 0:
                grp.setCurrentIndex(idx)
        lay.addWidget(QLabel("分组（多只股票/多实体必须分组，否则滞后项会跨实体串行）："))
        lay.addWidget(grp)
        btns = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        btns.accepted.connect(dlg.accept)
        btns.rejected.connect(dlg.reject)
        lay.addWidget(btns)

        def apply_cb():
            cols = [i.text() for i in base.selectedItems()]
            chosen = [k for k, cb in ops if cb.isChecked()]
            if not cols or not chosen:
                self.statusBar().showMessage("至少选一列和一个派生方式")
                return False
            try:
                before = self.ds.df.shape[1]
                new = dv.derive(self.ds, cols, chosen, group_col=grp.currentData())
            except Exception as e:
                self.statusBar().showMessage(f"派生失败：{e}")
                return False
            self._apply_dataset(new)
            self.statusBar().showMessage(f"已新增 {new.df.shape[1] - before} 个派生列")
            return True

        dlg._derive_apply = apply_cb  # 供自检脚本直接触发，无需人工点击
        return dlg, apply_cb

    def load_path(self, path: str):
        if os.path.isdir(path):
            self.load_folder_path(path)
            return
        try:
            ds = dsio.load_dataset(path)
        except Exception as e:
            self.statusBar().showMessage(f"加载失败：{e}")
            return
        self._apply_dataset(ds)

    def _apply_dataset(self, ds):
        self.ds = ds
        self.path_label.setText(f"{os.path.basename(ds.source.rstrip('/'))} · {ds.shape_text}")
        self.statusBar().showMessage(f"已加载 {ds.source}")
        self.refresh_var_tree()
        for tab in (self.overview, self.observer, self.comparator, self.modeler):
            tab.set_dataset(ds)
        self.tvm.set_dataset(ds)
        self.tabs.setCurrentIndex(0)
        if ds.warnings:
            self.set_explain("<b>加载提示</b><br>" + "<br>".join("· " + w for w in ds.warnings))

    def refresh_var_tree(self):
        self.var_list.clear()
        groups = [
            ("数值变量", dsio.KIND_NUMERIC),
            ("类别变量", dsio.KIND_CATEGORY),
            ("时间变量", dsio.KIND_DATETIME),
            ("布尔变量", dsio.KIND_BOOLEAN),
            ("文本变量", dsio.KIND_TEXT),
            ("标识列", dsio.KIND_IDENTIFIER),
        ]
        for label, kind in groups:
            cols = [c for c in self.ds.columns if c.kind == kind and not c.suspect]
            if not cols:
                continue
            head = QListWidgetItem(f"— {label} ({len(cols)})")
            head.setFlags(Qt.NoItemFlags)
            f = head.font()
            f.setBold(True)
            head.setFont(f)
            self.var_list.addItem(head)
            for c in cols:
                it = QListWidgetItem(f"{c.name}   {c.missing}缺")
                it.setData(Qt.UserRole, c.name)
                it.setToolTip(f"类型 {dsio.KIND_LABEL[c.kind]} / 原始 {c.original_dtype} / 取值 {c.distinct}")
                self.var_list.addItem(it)

        flagged = [c for c in self.ds.columns if c.suspect]
        if flagged:
            head = QListWidgetItem(f"— 已排除 ({len(flagged)})")
            head.setFlags(Qt.NoItemFlags)
            f = head.font()
            f.setBold(True)
            head.setFont(f)
            self.var_list.addItem(head)
            for c in flagged:
                it = QListWidgetItem(f"{c.name[:26]}   ⚠")
                it.setToolTip(c.suspect)
                it.setForeground(QColor("#b45309"))
                self.var_list.addItem(it)

    def set_explain(self, text: str):
        self.explain_view.setHtml(
            f"<div style='font-size:12.5px;line-height:1.6'>{text}</div>"
            f"<div style='color:#9ca3af;font-size:11px;margin-top:10px'>更新于 {datetime.now():%H:%M:%S}</div>"
        )

    # ---------- 导出 ----------
    def export_charts(self):
        if self.ds is None:
            self.statusBar().showMessage("请先加载数据")
            return
        out = os.path.join(os.path.dirname(self.ds.source), f"图表导出_{datetime.now():%m%d_%H%M}")
        os.makedirs(out, exist_ok=True)
        saved = []
        for name, area in [
            ("01_数据总览", getattr(self.overview, "preview_plot", None)),
            ("02_变化趋势", getattr(self.observer, "trend_plot", None)),
            ("02_分布范围", getattr(self.observer, "dist_plot", None)),
            ("03_对比分析", getattr(self.comparator, "plot", None)),
            ("04_回归拟合", getattr(self.modeler, "fit_plot", None)),
            ("04_模型验证", getattr(self.modeler, "val_plot", None)),
            ("05a_复利频数", getattr(self.tvm, "c_plot", None)),
            ("05b_还款计划", getattr(self.tvm, "l_plot", None)),
            ("05c_NPV曲线", getattr(self.tvm, "cf_plot1", None)),
            ("05d_久期分解", getattr(self.tvm, "cf_plot2", None)),
            ("05e_收益率", getattr(self.tvm, "p_plot", None)),
        ]:
            fig = area.current_figure() if area else None
            if fig is not None:
                p = os.path.join(out, f"{name}.png")
                fig.savefig(p, dpi=170)
                saved.append(p)
        self.statusBar().showMessage(f"已导出 {len(saved)} 张图到 {out}")
        QDesktopServices.openUrl(QUrl.fromLocalFile(out))

    def toggle_theme(self):
        self._dark = not self._dark
        self.setStyleSheet(STYLE if not self._dark else STYLE + DARK)
        for tab in (self.overview, self.observer, self.comparator, self.modeler):
            area = getattr(tab, "preview_plot", None)
            for a in (area, getattr(tab, "trend_plot", None), getattr(tab, "dist_plot", None),
                      getattr(tab, "plot", None), getattr(tab, "fit_plot", None), getattr(tab, "val_plot", None)):
                if a is not None and a.canvas is not None:
                    a.canvas.draw_idle()

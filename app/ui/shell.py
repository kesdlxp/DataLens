"""主窗口：工具栏 + 左侧变量树 + 中间功能页 + 右侧结论面板。"""
from __future__ import annotations

import base64
import html as htmllib
import os
import re
import sys
from datetime import datetime
from io import BytesIO

from PySide6.QtCore import Qt, QUrl
from PySide6.QtGui import QAction, QColor, QDesktopServices, QFont
from PySide6.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QDockWidget,
    QFileDialog,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMainWindow,
    QMenu,
    QProgressBar,
    QPushButton,
    QTableWidget,
    QTabWidget,
    QTextBrowser,
    QToolBar,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from ..core import history as history_mod
from ..core import io as dsio
from ..core import recent
from ..core import project as prj
from .clean_dialog import CleanDialog
from .edit_dialog import EditTableDialog
from .filter_dialog import FilterDialog
from .tabs import ComparatorTab, ModelerTab, ObserverTab, OverviewTab, fill_table
from .tvm_tab import TvmTab
from .validate import has_data, need, popup

_ARROW_UP = "url(:/qt-project.org/styles/commonstyle/images/arrow-up-16.png)"
_ARROW_DOWN = "url(:/qt-project.org/styles/commonstyle/images/arrow-down-16.png)"

STYLE = f"""
* {{ font-family: "PingFang SC", "Microsoft YaHei", "Segoe UI", sans-serif; font-size: 13px; }}
QMainWindow, QWidget {{ background: #f7f8fa; color: #1f2937; }}
QToolTip {{ background: #1f2937; color: #ffffff; border: none; padding: 6px 9px; border-radius: 6px; }}

/* ---- 工具栏：QAction 渲染成 QToolButton，原生风格下它们不受样式表控制 ---- */
QToolBar {{ background: #ffffff; border-bottom: 1px solid #e6e8eb; padding: 6px 10px; spacing: 6px; }}
QToolBar QLabel {{ color: #6b7280; }}
QToolBar QToolButton {{
  background: #ffffff; color: #1f2937; border: 1px solid #d6d9de;
  border-radius: 7px; padding: 6px 13px; }}
QToolBar QToolButton:hover {{ background: #f1f5f9; border-color: #94a3b8; }}
QToolBar QToolButton:pressed {{ background: #e2e8f0; }}

QPushButton {{ background: #ffffff; border: 1px solid #d6d9de; border-radius: 7px; padding: 6px 14px; }}
QPushButton:hover {{ background: #f1f5f9; border-color: #94a3b8; }}
QPushButton:pressed {{ background: #e2e8f0; }}
QPushButton:disabled {{ color: #b6bcc4; background: #f3f4f6; border-color: #e6e8eb; }}
QPushButton#Primary {{ background: #2563eb; color: white; border: none; font-weight: 600; }}
QPushButton#Primary:hover {{ background: #1d4ed8; }}
QPushButton#Primary:pressed {{ background: #1e40af; }}

QLineEdit {{ background: white; border: 1px solid #d6d9de; border-radius: 6px; padding: 5px 8px; selection-background-color: #2563eb; }}
QLineEdit:focus, QComboBox:focus {{ border-color: #2563eb; }}

/* ---- 下拉框：自绘箭头与下拉区，不用系统画的 ---- */
QComboBox {{ background: white; border: 1px solid #d6d9de; border-radius: 6px; padding: 4px 8px; }}
QComboBox::drop-down {{ subcontrol-origin: padding; subcontrol-position: top right;
  width: 22px; border-left: 1px solid #e6e8eb; border-top-right-radius: 6px; border-bottom-right-radius: 6px; }}
QComboBox::down-arrow {{ image: {_ARROW_DOWN}; width: 12px; height: 12px; }}
QComboBox QAbstractItemView {{ background: white; border: 1px solid #d6d9de;
  selection-background-color: #e0eaff; selection-color: #1f2937; outline: none; padding: 3px; }}

/* ---- 数字框：自绘上下按钮 ---- */
QSpinBox, QDoubleSpinBox {{ background: white; border: 1px solid #d6d9de; border-radius: 6px; padding: 4px 8px; }}
QSpinBox::up-button, QDoubleSpinBox::up-button {{ subcontrol-origin: border; subcontrol-position: top right;
  width: 18px; border-left: 1px solid #e6e8eb; border-top-right-radius: 6px; background: #f7f8fa; }}
QSpinBox::down-button, QDoubleSpinBox::down-button {{ subcontrol-origin: border; subcontrol-position: bottom right;
  width: 18px; border-left: 1px solid #e6e8eb; border-bottom-right-radius: 6px; background: #f7f8fa; }}
QSpinBox::up-button:hover, QDoubleSpinBox::up-button:hover,
QSpinBox::down-button:hover, QDoubleSpinBox::down-button:hover {{ background: #e0eaff; }}
QSpinBox::up-arrow, QDoubleSpinBox::up-arrow {{ image: {_ARROW_UP}; width: 9px; height: 9px; }}
QSpinBox::down-arrow, QDoubleSpinBox::down-arrow {{ image: {_ARROW_DOWN}; width: 9px; height: 9px; }}

/* ---- 勾选与单选：自绘指示器 ---- */
QCheckBox, QRadioButton {{ spacing: 7px; background: transparent; }}
QCheckBox::indicator, QRadioButton::indicator {{ width: 15px; height: 15px; border: 1px solid #c3c9d1; background: white; }}
QCheckBox::indicator {{ border-radius: 4px; }}
QRadioButton::indicator {{ border-radius: 8px; }}
QCheckBox::indicator:hover, QRadioButton::indicator:hover {{ border-color: #2563eb; }}
QCheckBox::indicator:checked, QRadioButton::indicator:checked {{ background: #2563eb; border-color: #2563eb; }}

QTabWidget::pane {{ border: none; background: transparent; }}
QTabBar {{ background: transparent; }}
QTabBar::tab {{ background: transparent; padding: 9px 18px; border: none; border-bottom: 2px solid transparent; color: #6b7280; }}
QTabBar::tab:selected {{ color: #2563eb; border-bottom: 2px solid #2563eb; font-weight: 600; }}
QTabBar::tab:!selected:hover {{ color: #1f2937; }}

QGroupBox#Card {{ background: white; border: 1px solid #e6e8eb; border-radius: 10px; margin-top: 12px; padding-top: 6px; }}
QGroupBox#Card::title {{ subcontrol-origin: margin; left: 12px; color: #374151; font-weight: 600; }}

QTableWidget, QTableView, QListWidget, QListView, QTreeView {{
  background: white; border: 1px solid #e6e8eb; border-radius: 8px; gridline-color: #f1f3f5; outline: none; }}
QTableWidget::item, QListWidget::item, QTreeView::item {{ padding: 4px 6px; border: none; }}
QTableWidget::item:selected, QListWidget::item:selected, QTreeView::item:selected {{
  background: #2563eb; color: white; }}
QListWidget::item:hover, QTreeView::item:hover {{ background: #f1f5f9; }}
QHeaderView::section {{ background: #f3f4f6; border: none; border-bottom: 1px solid #e6e8eb;
  padding: 6px 8px; color: #4b5563; font-weight: 600; }}
QHeaderView::up-arrow, QHeaderView::down-arrow {{ width: 0; height: 0; }}

/* ---- 滚动条：细、圆角、无系统箭头 ---- */
QScrollBar:vertical {{ background: transparent; width: 11px; margin: 2px; }}
QScrollBar::handle:vertical {{ background: #c9cfd7; border-radius: 5px; min-height: 26px; }}
QScrollBar::handle:vertical:hover {{ background: #94a3b8; }}
QScrollBar:horizontal {{ background: transparent; height: 11px; margin: 2px; }}
QScrollBar::handle:horizontal {{ background: #c9cfd7; border-radius: 5px; min-width: 26px; }}
QScrollBar::handle:horizontal:hover {{ background: #94a3b8; }}
QScrollBar::add-line, QScrollBar::sub-line, QScrollBar::add-page, QScrollBar::sub-page
  {{ background: none; border: none; width: 0; height: 0; }}

QSplitter::handle {{ background: #e6e8eb; }}
QSplitter::handle:horizontal {{ width: 3px; margin: 4px 1px; border-radius: 2px; }}
QSplitter::handle:vertical {{ height: 3px; margin: 1px 4px; border-radius: 2px; }}
QSplitter::handle:hover {{ background: #93b4f5; }}

QDockWidget {{ background: #f7f8fa; }}
QDockWidget::title {{ background: #f3f4f6; padding: 6px 10px; border-bottom: 1px solid #e6e8eb; color: #4b5563; }}
QStatusBar {{ background: #ffffff; color: #6b7280; border-top: 1px solid #e6e8eb; }}
QLabel[role="muted"] {{ color: #6b7280; }}
QLabel[role="hint"] {{ color: #9ca3af; }}
QFrame[role="line"] {{ color: #e6e8eb; }}
QMenu {{ background: white; border: 1px solid #d6d9de; border-radius: 8px; padding: 4px; }}
QMenu::item {{ padding: 6px 20px; border-radius: 6px; }}
QMenu::item:selected {{ background: #e0eaff; color: #1f2937; }}

/* 以下为远程新增规则，并入自绘样式表 */
QToolButton {{ background: #ffffff; border: 1px solid #d6d9de; border-radius: 7px; padding: 6px 10px; }}
QToolButton:hover {{ background: #f1f5f9; border-color: #94a3b8; }}
QListWidget:disabled, QListWidget::item:disabled {{ color: #9ca3af; }}
QCheckBox {{ padding: 2px 4px; border-radius: 4px; }}
QCheckBox:checked {{ color: #1d4ed8; background: #eff6ff; font-weight: 600; }}
QCheckBox:disabled {{ color: #9ca3af; background: transparent; }}
QTextBrowser#Explain {{ background: #ffffff; border: 1px solid #e6e8eb; border-radius: 8px; padding: 10px; }}
"""

DARK = """
* { color: #e5e7eb; }
/* 必须重新声明 QWidget：QSS 里更具体的选择器优先，STYLE 的 QWidget 规则会压过这里的 * */
QMainWindow, QWidget { background: #16181d; color: #e5e7eb; }
QToolTip { background: #2a2e36; color: #e5e7eb; }
QToolBar, QStatusBar, QDockWidget, QDockWidget::title { background: #1d2026; color: #d1d5db; border-color: #2a2e36; }
QToolBar QLabel { color: #9ca3af; }
QPushButton, QToolButton, QComboBox, QSpinBox, QDoubleSpinBox, QLineEdit,
QTableWidget, QTableView, QListWidget, QListView, QTreeView, QMenu {
  background: #1d2026; border-color: #343941; color: #e5e7eb; }
QPushButton:hover, QToolButton:hover { background: #24282f; border-color: #4b5563; }
QLabel[role="muted"], QToolBar QLabel { color: #9ca3af; }
QLabel[role="hint"] { color: #6b7280; }
QCheckBox, QRadioButton { color: #e5e7eb; background: transparent; }
QCheckBox::indicator, QRadioButton::indicator { background: #1d2026; border-color: #4b5563; }
QGroupBox#Card { background: #1d2026; border-color: #2a2e36; }
QGroupBox#Card::title { color: #d1d5db; }
QHeaderView::section { background: #23272e; border-color: #2a2e36; color: #9ca3af; }
QTabBar::tab { color: #9ca3af; background: transparent; }
QTabBar::tab:selected { color: #60a5fa; border-bottom: 2px solid #60a5fa; }
QSpinBox::up-button, QDoubleSpinBox::down-button, QSpinBox::down-button, QDoubleSpinBox::up-button {
  background: #23272e; border-color: #343941; }
QScrollBar::handle { background: #3a4048; }
QTableWidget::item:selected, QListWidget::item:selected, QTreeView::item:selected {
  background: #1d4ed8; color: #ffffff; }
QComboBox QAbstractItemView { background: #1d2026; color: #e5e7eb; selection-background-color: #24304a; }

QListWidget:disabled, QListWidget::item:disabled { color: #6b7280; }
QCheckBox:checked { color: #93c5fd; background: #1e3a5f; }
QCheckBox:disabled { color: #6b7280; background: transparent; }
QTableWidget { gridline-color: #2a2e36; }
QTextBrowser#Explain { background: #1d2026; border-color: #2a2e36; }
"""


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("DataLens 数据分析与回归建模")
        self.resize(1680, 980)
        self.ds = None
        self._dark = False
        self.history = history_mod.History()
        self._busy_text = ""
        self.busy_bar = QProgressBar()
        self.busy_bar.setRange(0, 0)
        self.busy_bar.setFixedWidth(190)
        self.busy_bar.setTextVisible(True)
        self.busy_bar.setFormat("正在生成图表…")
        self.busy_bar.setVisible(False)
        self.statusBar().addPermanentWidget(self.busy_bar)

        tb = QToolBar()
        tb.setMovable(False)
        self.addToolBar(tb)
        tb.addWidget(QLabel("  DataLens "))
        self._add_tool_menu(tb, "文件", [
            ("打开数据…", self.open_file),
            ("打开文件夹…", self.open_folder),
            ("打开项目…", self.open_project),
            ("保存项目…", self.save_project),
            ("载入演示数据", self.load_demo),
        ])
        self.recent_menu = QMenu(self)
        recent_btn = QToolButton()
        recent_btn.setText("最近打开")
        recent_btn.setPopupMode(QToolButton.InstantPopup)
        recent_btn.setMenu(self.recent_menu)
        tb.addWidget(recent_btn)
        self._refresh_recent_menu()

        self._add_tool_menu(tb, "数据处理", [
            ("全表编辑…", self.edit_data),
            ("数据清洗…", self.clean_data),
            ("按条件筛选行…", self.filter_rows),
            ("时序派生列…", self.derive_columns),
        ])
        self._add_tool_menu(tb, "导出", [
            ("导出图表（PNG）", self.export_charts),
            ("导出报告（HTML）…", self.export_report),
            ("导出报告（PDF）…", self.export_pdf),
        ])
        theme = QAction("深色/浅色", self)
        theme.triggered.connect(lambda: self.toggle_theme())
        tb.addAction(theme)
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
            w.busy.connect(self._show_busy)
            w.ready.connect(self._hide_busy)
            self.tabs.addTab(w, name)
        self.tabs.currentChanged.connect(self._retheme_current_tab)
        self.tabs.currentChanged.connect(self._restore_explain)
        self.overview.changed.connect(self._on_preview_edited)
        self.tvm.busy.connect(self._show_busy)
        self.tvm.ready.connect(self._hide_busy)

        container = QWidget()
        lay = QVBoxLayout(container)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.addWidget(self.tabs)
        self.setCentralWidget(container)

        # 左侧变量树：收窄 + 可搜索，列多时不至于靠滚动找
        self.var_list = QListWidget()
        self.var_list.setContextMenuPolicy(Qt.CustomContextMenu)
        self.var_list.customContextMenuRequested.connect(self._var_menu)
        self.var_list.itemDoubleClicked.connect(self._use_variable)
        self.var_list.setUniformItemSizes(True)
        left = QWidget()
        ll = QVBoxLayout(left)
        ll.setContentsMargins(8, 8, 6, 8)
        ll.setSpacing(6)
        self.var_summary = QLabel("尚未加载数据")
        self.var_summary.setProperty("role", "muted")
        self.var_summary.setWordWrap(True)
        ll.addWidget(self.var_summary)
        self.var_search = QLineEdit()
        self.var_search.setPlaceholderText("搜索变量名…")
        self.var_search.setClearButtonEnabled(True)
        self.var_search.textChanged.connect(self._filter_vars)
        ll.addWidget(self.var_search)
        ll.addWidget(self.var_list, 1)
        self.hint_lbl = QLabel("双击列名填入当前页变量框；右键可改列类型。")
        self.hint_lbl.setProperty("role", "muted")
        self.hint_lbl.setWordWrap(True)
        self.hint_lbl.setToolTip("列类型由程序自动推断，未写死任何列名。\n"
                                  "双击列名 → 填入当前页第一个变量框；\n"
                                  "右键列名 → 改为数值/类别/时间/布尔/文本/标识。")
        ll.addWidget(self.hint_lbl)
        dock = QDockWidget("数据", self)
        dock.setWidget(left)
        dock.setFeatures(QDockWidget.DockWidgetMovable)
        dock.setMinimumWidth(186)
        dock.resize(230, 700)
        self.addDockWidget(Qt.LeftDockWidgetArea, dock)

        # 右侧：分析结论 + 操作历史
        self.explain_view = QTextBrowser()
        self.explain_view.setObjectName("Explain")
        self.explain_view.setOpenExternalLinks(False)
        self.history_table = QTableWidget()
        self.history_table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.history_table.verticalHeader().hide()
        self.history_table.horizontalHeader().setStretchLastSection(True)
        hist_page = QWidget()
        hl = QVBoxLayout(hist_page)
        hl.setContentsMargins(0, 0, 0, 0)
        self.history_search = QLineEdit()
        self.history_search.setPlaceholderText("搜索动作或详情…")
        self.history_search.setClearButtonEnabled(True)
        hl.addWidget(self.history_search)
        hrow = QHBoxLayout()
        self.history_action = QComboBox()
        self.history_action.addItem("全部动作", "")
        export_hist = QPushButton("导出 Markdown…")
        hrow.addWidget(self.history_action, 1)
        hrow.addWidget(export_hist)
        hl.addLayout(hrow)
        hl.addWidget(self.history_table, 1)
        self.history_search.textChanged.connect(self._refresh_history)
        self.history_action.currentIndexChanged.connect(self._refresh_history)
        export_hist.clicked.connect(lambda: self.export_history())
        self.side_tabs = QTabWidget()
        self.side_tabs.addTab(self.explain_view, "分析结论")
        self.side_tabs.addTab(hist_page, "操作历史")
        rd = QWidget()
        rl = QVBoxLayout(rd)
        rl.setContentsMargins(6, 10, 10, 10)
        rl.addWidget(self.side_tabs, 1)
        dock2 = QDockWidget("说明", self)
        dock2.setWidget(rd)
        dock2.setFeatures(QDockWidget.DockWidgetMovable)
        dock2.setMinimumWidth(230)
        dock2.resize(300, 700)
        self.addDockWidget(Qt.RightDockWidgetArea, dock2)

        self._explain_by_tab: dict[int, str] = {}
        self.statusBar().showMessage("就绪")
        # 放在窗口构造里，保证自检脚本（不走 main）也用到同一套自绘风格
        app = QApplication.instance()
        if app is not None:
            app.setStyle("Fusion")
        self.setStyleSheet(STYLE)
        self.set_explain("欢迎使用 DataLens。第一步：打开你的数据文件，或点「载入演示数据」体验完整流程。")
        self.modeler.searched.connect(lambda detail: self._log("回归搜索", detail))
        self._refresh_history()

    # ---------- 操作历史 ----------
    def _show_busy(self, text: str = "正在生成图表…"):
        self._busy_text = text
        self.busy_bar.setFormat(text)
        self.busy_bar.setVisible(True)
        self.statusBar().showMessage(text)
        QApplication.processEvents()

    def _hide_busy(self):
        self.busy_bar.setVisible(False)
        if self.statusBar().currentMessage() == self._busy_text:
            self.statusBar().clearMessage()

    def _log(self, action: str, detail: str = ""):
        self.history.add(action, detail)
        self._refresh_history()

    def _sync_history_actions(self):
        current = self.history_action.currentData() or ""
        actions = sorted({e.action for e in self.history.entries})
        self.history_action.blockSignals(True)
        self.history_action.clear()
        self.history_action.addItem("全部动作", "")
        for action in actions:
            self.history_action.addItem(action, action)
        index = self.history_action.findData(current)
        if index >= 0:
            self.history_action.setCurrentIndex(index)
        self.history_action.blockSignals(False)

    def _refresh_history(self):
        self._sync_history_actions()
        entries = self.history.filtered(
            self.history_search.text(), self.history_action.currentData() or ""
        )
        fill_table(
            self.history_table,
            history_mod.History.entries_to_dataframe(entries),
            raw=True,
        )
        header = self.history_table.horizontalHeader()
        header.setSectionResizeMode(0, QHeaderView.ResizeToContents)
        header.setSectionResizeMode(1, QHeaderView.ResizeToContents)
        header.setSectionResizeMode(2, QHeaderView.Stretch)

    def export_history(self, path: str | None = None):
        """把当前筛选后的操作记录导出为 Markdown 表格。"""
        entries = self.history.filtered(
            self.history_search.text(), self.history_action.currentData() or ""
        )
        if not entries:
            self.statusBar().showMessage("当前筛选没有可导出的操作记录")
            return
        if path is None:
            base = self._chart_export_dir() if self.ds is not None else os.getcwd()
            start = os.path.join(base, "DataLens分析日志.md")
            dlg = QFileDialog(self, "导出操作历史", start, "Markdown 文件 (*.md)")
            dlg.setAcceptMode(QFileDialog.AcceptSave)
            dlg.setDefaultSuffix("md")
            dlg.setOption(QFileDialog.DontUseNativeDialog, True)
            if dlg.exec() != QDialog.Accepted:
                return
            files = dlg.selectedFiles()
            if not files:
                return
            path = files[0]
        if not path.lower().endswith((".md", ".markdown")):
            path += ".md"
        try:
            with open(path, "w", encoding="utf-8") as f:
                f.write(self.history.to_markdown(entries))
        except OSError as e:
            self.statusBar().showMessage(f"日志导出失败：{e}")
            return
        self.statusBar().showMessage(f"操作日志已导出：{path}")
        self._log("导出日志", os.path.basename(path))

    def edit_data(self):
        if not has_data(self, self.ds, "该操作"):
            return
        dlg = EditTableDialog(self.ds, self)
        dlg.exec()
        if dlg.model.undo_stack or dlg.structure_stack:
            self._apply_dataset(
                self.ds,
                "全表编辑已写回；其他页签结果需要重新生成",
                keep_tab=True,
            )
            self._log(
                "全表编辑",
                f"单元格修改 {len(dlg.model.undo_stack)} 处；增删行列 {len(dlg.structure_stack)} 次",
            )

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

    @staticmethod
    def _resource_root() -> str:
        """随包资源的根目录：冻结环境用 PyInstaller 的 _MEIPASS，源码运行用项目根。"""
        from ..core import paths

        return paths.resource_root()

    def _demo_path(self) -> str:
        """演示数据路径：优先随包资源；缺失时落到可写目录再生成。

        旧实现从 __file__ 往上推目录，在打包版里会指向 bundle 内部——
        只读安装位置上直接写失败。
        """
        from ..core import paths

        bundled = os.path.join(self._resource_root(), "data", "demo_sales.csv")
        if os.path.exists(bundled):
            return bundled
        return os.path.join(paths.writable_dir("data"), "demo_sales.csv")

    def load_demo(self):
        path = self._demo_path()
        if not os.path.exists(path):
            dsio.make_demo_dataset(path)
        self.load_path(path)

    # ---------- 清洗与列类型 ----------
    def clean_data(self):
        if not has_data(self, self.ds, "该操作"):
            return
        dlg = CleanDialog(self.ds, self)
        if dlg.exec() == QDialog.Accepted and dlg.result_ds is not None:
            notes = "；".join(dlg.result_ds.warnings[-2:])
            self._apply_dataset(dlg.result_ds, f"数据清洗完成：{notes}", keep_tab=True)
            self._log("数据清洗", f"{dlg.result_ds.shape_text}；{notes}")

    def _var_menu(self, pos):
        if self.ds is None:
            return
        item = self.var_list.itemAt(pos)
        name = item.data(Qt.UserRole) if item is not None else None
        if not name:
            return
        current = self.ds.info(name).kind
        menu = QMenu(self)
        sub = menu.addMenu(f"把「{name}」当作…")
        actions = {}
        for kind in (
            dsio.KIND_NUMERIC,
            dsio.KIND_CATEGORY,
            dsio.KIND_DATETIME,
            dsio.KIND_BOOLEAN,
            dsio.KIND_TEXT,
            dsio.KIND_IDENTIFIER,
        ):
            label = "标识列" if kind == dsio.KIND_IDENTIFIER else f"{dsio.KIND_LABEL[kind]}变量"
            act = sub.addAction(label)
            act.setCheckable(True)
            act.setChecked(kind == current)
            actions[act] = kind
        sub.addSeparator()
        act_reload = sub.addAction("重新加载以恢复自动推断")
        chosen = menu.exec(self.var_list.mapToGlobal(pos))
        if chosen is act_reload:
            path = self.ds.source
            if os.path.isfile(path):
                self.load_path(path)
            else:
                self.statusBar().showMessage("当前数据不是单个文件（或已被清洗），请重新打开原始文件以恢复推断")
            return
        kind = actions.get(chosen)
        if kind:
            self._change_kind(name, kind)

    def _change_kind(self, name: str, kind: str):
        try:
            notes = self.ds.set_kind(name, kind)
        except Exception as e:
            self.statusBar().showMessage(f"类型转换失败：{e}")
            return
        if not notes:
            self.statusBar().showMessage(f"「{name}」已经是该类型")
            return
        self._apply_dataset(self.ds, "；".join(notes), keep_tab=True)
        self._log("列类型", "；".join(notes))

    def _use_variable(self, item):
        """双击左栏变量：填入当前页最相关的变量框（多列对比模式改为勾选）。"""
        if self.ds is None or item is None:
            return
        name = item.data(Qt.UserRole)
        if not name:
            return
        idx = self.tabs.currentIndex()
        if idx == 2 and self.comparator._mode() == "columns":
            chosen = self.comparator.colsel.selected()
            if name not in chosen:
                chosen.append(name)
                self.comparator.colsel.set_checked(chosen)
            self.statusBar().showMessage(f"已在多列对比中勾选「{name}」")
            return
        combo = None
        if idx == 1:
            combo = self.observer.col
        elif idx == 2:
            combo = self.comparator.ycol if self.comparator._mode() == "group" else self.comparator.ycol2
        elif idx == 3:
            combo = self.modeler.y
        elif idx == 4:
            combo = self.tvm.p_col
        if combo is None:
            self.statusBar().showMessage("当前页没有可填入的变量框")
            return
        if combo.findText(str(name)) < 0:
            self.statusBar().showMessage(f"「{name}」的类型不适合当前页的变量框")
            return
        combo.setCurrentText(str(name))
        self.statusBar().showMessage(f"已把「{name}」填入当前页")

    # ---------- 项目与筛选 ----------
    def _add_tool_menu(self, tb, title: str, actions):
        btn = QToolButton()
        btn.setText(title)
        btn.setPopupMode(QToolButton.InstantPopup)
        menu = QMenu(btn)
        for text, slot in actions:
            act = menu.addAction(text)
            # triggered 会带一个 bool 参数，这里显式丢掉，避免被当成 path 传进方法
            act.triggered.connect(lambda checked=False, s=slot: s())
        btn.setMenu(menu)
        tb.addWidget(btn)

    def filter_rows(self):
        if not has_data(self, self.ds, "该操作"):
            return
        dlg = FilterDialog(self.ds, self)
        if dlg.exec() == QDialog.Accepted and dlg.result_ds is not None:
            notes = "；".join(dlg.result_ds.warnings[-2:])
            self._apply_dataset(dlg.result_ds, f"筛选完成：{notes}", keep_tab=True)
            self._log("条件筛选", f"{dlg.result_ds.shape_text}；{notes}")

    def save_project(self, path: str | None = None):
        if not has_data(self, self.ds, "该操作"):
            return
        if path is None:
            start = os.path.join(self._chart_export_dir(), "DataLens项目.datalens.json")
            dlg = QFileDialog(self, "保存项目", start, "DataLens 项目 (*.datalens.json *.json)")
            dlg.setAcceptMode(QFileDialog.AcceptSave)
            dlg.setOption(QFileDialog.DontUseNativeDialog, True)
            if dlg.exec() != QDialog.Accepted:
                return
            files = dlg.selectedFiles()
            if not files:
                return
            path = files[0]
        if not path.lower().endswith(".json"):
            path += ".datalens.json"
        try:
            prj.save_project(path, self.ds, self._project_state())
        except Exception as e:
            self.statusBar().showMessage(f"项目保存失败：{e}")
            return
        self.statusBar().showMessage(f"项目已保存：{path}")
        self._log("保存项目", os.path.basename(path))

    def open_project(self, path: str | None = None):
        if path is None:
            dlg = QFileDialog(self, "打开项目", os.getcwd(), "DataLens 项目 (*.datalens.json *.json)")
            dlg.setFileMode(QFileDialog.ExistingFile)
            dlg.setOption(QFileDialog.DontUseNativeDialog, True)
            if dlg.exec() != QDialog.Accepted:
                return
            files = dlg.selectedFiles()
            if not files:
                return
            path = files[0]
        try:
            ds, state = prj.load_project(path)
        except Exception as e:
            self.statusBar().showMessage(f"项目打开失败：{e}")
            return
        self._apply_dataset(ds, f"已打开项目：{os.path.basename(path)}")
        self._note_recent(path, "project")
        self._restore_state(state)
        self._log("打开项目", os.path.basename(path))

    def _project_state(self) -> dict:
        return {
            "tab": self.tabs.currentIndex(),
            "observer": {
                "col": self.observer.col.currentText(),
                "xcol": self.observer.xcol.currentText(),
                "method": self.observer.method.currentText(),
                "sens": self.observer.sens.value(),
                "window": self.observer.win_spin.value(),
            },
            "comparator": {
                "mode": self.comparator._mode(),
                "ycol": self.comparator.ycol.currentText(),
                "bycol": self.comparator.bycol.currentText(),
                "kind": self.comparator.kind.currentText(),
                "cols": self.comparator.colsel.selected(),
                "norm": self.comparator.norm.currentText(),
                "xcol2": self.comparator.xcol2.currentText(),
                "timecol": self.comparator.timecol.currentText(),
                "freq": self.comparator.freq.currentText(),
                "periodmode": self.comparator.periodmode.currentText(),
            },
            "modeler": {
                "y": self.modeler.y.currentText(),
                "xs": self.modeler.vars.selected(),
                "minr2": self.modeler.minr2.value(),
                "top": self.modeler.top.value(),
            },
            "tvm": {"sub": self.tvm.sub.currentIndex()},
            "history": self.history.to_dict(),
        }

    @staticmethod
    def _set_combo(combo, text):
        if not text:
            return
        index = combo.findText(str(text))
        if index >= 0:
            combo.setCurrentIndex(index)

    def _restore_state(self, state: dict):
        if not state:
            return
        obs = state.get("observer") or {}
        self._set_combo(self.observer.col, obs.get("col"))
        self._set_combo(self.observer.xcol, obs.get("xcol"))
        self._set_combo(self.observer.method, obs.get("method"))
        if obs.get("sens") is not None:
            self.observer.sens.setValue(int(obs["sens"]))
        if obs.get("window") is not None:
            self.observer.win_spin.setValue(int(obs["window"]))
        if obs.get("col"):
            try:
                self.observer.refresh()
            except Exception:
                pass

        comp = state.get("comparator") or {}
        for attr, key in (
            ("ycol", "ycol"), ("bycol", "bycol"), ("kind", "kind"), ("norm", "norm"),
            ("xcol2", "xcol2"), ("timecol", "timecol"), ("freq", "freq"), ("periodmode", "periodmode"),
        ):
            self._set_combo(getattr(self.comparator, attr), comp.get(key))
        mode = comp.get("mode")
        if mode:
            for btn in self.comparator.mode_group.buttons():
                if btn.property("mode") == mode:
                    btn.setChecked(True)
                    break
        cols = comp.get("cols") or []
        if cols:
            self.comparator.colsel.set_checked(cols)
        try:
            self.comparator._switch()
        except Exception:
            pass

        mod = state.get("modeler") or {}
        self._set_combo(self.modeler.y, mod.get("y"))
        xs = mod.get("xs") or []
        if xs:
            self.modeler.vars.set_checked(xs)
        if mod.get("minr2") is not None:
            self.modeler.minr2.setValue(float(mod["minr2"]))
        if mod.get("top") is not None:
            self.modeler.top.setValue(int(mod["top"]))

        tvm = state.get("tvm") or {}
        if tvm.get("sub") is not None:
            self.tvm.sub.setCurrentIndex(int(tvm["sub"]))
        if state.get("history") is not None:
            self.history = history_mod.History.from_dict(state["history"])
            self._refresh_history()
        tab = int(state.get("tab", 0))
        if 0 <= tab < self.tabs.count():
            self.tabs.setCurrentIndex(tab)
        self.set_explain("项目已恢复。回归方程需要点「生成关系方程」重新计算。")

    def _on_preview_edited(self):
        self._on_data_edited()
        self._log("编辑单元格", "数据预览（前 200 行）")

    def _on_data_edited(self):
        if self.ds is None:
            return
        self.refresh_var_tree()
        self.path_label.setText(f"{os.path.basename(self.ds.source.rstrip('/'))} · {self.ds.shape_text}")
        self.statusBar().showMessage("已修改预览中的单元格；其他页签的结果需要重新生成")

    def _note_recent(self, path: str, kind: str) -> None:
        try:
            items = recent.remember(path, kind,
                                    rows=len(self.ds.df) if self.ds is not None else None,
                                    cols=len(self.ds.df.columns) if self.ds is not None else None)
            self._refresh_recent_menu(items)
        except OSError:
            pass

    def _open_recent(self, path: str, kind: str) -> None:
        if not os.path.exists(path):
            self.statusBar().showMessage(f"路径已不存在：{path}")
            return
        if kind == "folder" or os.path.isdir(path):
            self.load_folder_path(path)
        elif path.endswith(".datalens.json") or path.endswith(".json") and "项目" in path:
            self.open_project(path)
        else:
            self.load_path(path)

    def _refresh_recent_menu(self, items=None) -> None:
        """重建「最近打开」子菜单；没有记录时显示不可点的说明项。"""
        menu = getattr(self, "recent_menu", None)
        if menu is None:
            return
        items = recent.load() if items is None else items
        menu.clear()
        if not items:
            empty = menu.addAction("（还没有打开记录）")
            empty.setEnabled(False)
            return
        for it in items:
            act = menu.addAction(recent.display(it))
            act.setToolTip(it["path"])
            act.triggered.connect(lambda checked=False, p=it["path"], k=it["kind"]: self._open_recent(p, k))
        menu.addSeparator()
        clear_act = menu.addAction("清空最近打开记录")
        clear_act.triggered.connect(lambda checked=False: (recent.clear(), self._refresh_recent_menu([])))

    def load_folder_path(self, folder: str, max_files: int = 300):
        self.statusBar().showMessage(f"正在合并 {folder} 下的文件…")
        QApplication.processEvents()
        try:
            ds = dsio.load_folder(folder, max_files=max_files)
        except Exception as e:
            self.statusBar().showMessage(f"加载失败：{e}")
            return
        self._apply_dataset(ds)
        self._note_recent(folder, "folder")
        self._log("合并目录", f"{os.path.basename(folder)} · {ds.shape_text}")

    def derive_columns(self):
        """时序派生：把价格水平转成收益率/差分/滞后，供时间序列建模使用。"""
        if not has_data(self, self.ds, "该操作"):
            return
        dlg, apply_cb = self._derive_dialog()
        if dlg.exec() == QDialog.Accepted:
            apply_cb()

    def _derive_dialog(self):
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
                need(self, False,
                     "时序派生需要同时选择「基准数值列」和至少一种「派生方式」。"
                     f"当前已选列 {len(cols)} 个、方式 {len(chosen)} 个。")
                return False
            try:
                before = self.ds.df.shape[1]
                new = dv.derive(self.ds, cols, chosen, group_col=grp.currentData())
            except Exception as e:
                self.statusBar().showMessage(f"派生失败：{e}")
                return False
            self._apply_dataset(new)
            self.statusBar().showMessage(f"已新增 {new.df.shape[1] - before} 个派生列")
            self._log("时序派生", f"新增 {new.df.shape[1] - before} 个派生列")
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
        self._note_recent(path, "file")
        self._log("加载数据", f"{os.path.basename(path)} · {ds.shape_text}")

    def _apply_dataset(self, ds, status: str | None = None, keep_tab: bool = False):
        current_tab = self.tabs.currentIndex()
        self.ds = ds
        self.path_label.setText(f"{os.path.basename(ds.source.rstrip('/'))} · {ds.shape_text}")
        self.statusBar().showMessage(status or f"已加载 {ds.source}")
        self.refresh_var_tree()
        for tab in (self.overview, self.observer, self.comparator, self.modeler):
            tab.set_dataset(ds)
        self.tvm.set_dataset(ds)
        self.tabs.setCurrentIndex(current_tab if keep_tab and 0 <= current_tab < self.tabs.count() else 0)
        if ds.warnings:
            self.set_explain("<b>加载提示</b><br>" + "<br>".join("· " + w for w in ds.warnings))

    def _filter_vars(self, text: str):
        q = (text or "").strip().lower()
        for i in range(self.var_list.count()):
            it = self.var_list.item(i)
            name = (it.data(Qt.UserRole) or "") or it.text()
            if not it.data(Qt.UserRole):          # 分组标题行始终显示
                it.setHidden(False)
                continue
            it.setHidden(bool(q) and q not in str(name).lower())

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
                missing = f"   {c.missing} 缺失" if c.missing else ""
                it = QListWidgetItem(f"{c.name}{missing}")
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
                it.setData(Qt.UserRole, c.name)
                it.setToolTip(c.suspect)
                it.setForeground(QColor("#b45309"))
                self.var_list.addItem(it)

        # 顶部一行总览：这块面板要值得它占的宽度
        cells = len(self.ds.df.index) * len(self.ds.df.columns)
        missing = int(self.ds.df.isna().sum().sum())
        self.var_summary.setText(
            f"<b>{self.ds.shape_text}</b>　缺失 {missing:,} 格"
            f"（{missing / cells:.1%}）<br>"
            f"数值 {len(self.ds.numeric_cols)} · 类别 {len(self.ds.category_cols)} · "
            f"时间 {len(self.ds.datetime_cols)} · 已排除 {len(flagged)}"
        )
        self.var_search.clear()

    def set_explain(self, text: str):
        # 按页签记住结论：否则在页签② 会看到上一次在页签④ 生成的回归方程
        self._explain_by_tab[self.tabs.currentIndex()] = text
        self._render_explain(text)

    def _restore_explain(self, index: int):
        text = self._explain_by_tab.get(index)
        self._render_explain(text or "<span style='color:#9ca3af'>这一页还没有生成过结论。</span>")

    def _render_explain(self, text: str):
        self.explain_view.setHtml(
            f"<div style='font-size:12.5px;line-height:1.6'>{text}</div>"
            f"<div style='color:#9ca3af;font-size:11px;margin-top:10px'>更新于 {datetime.now():%H:%M:%S}</div>"
        )

    # ---------- 导出 ----------
    def _chart_areas(self):
        """(导出文件名, 图区) 清单；导出图表与切换主题共用同一份映射。"""
        return [
            ("01_数据总览", self.overview.preview_plot),
            ("02_变化趋势", self.observer.trend_plot),
            ("02_分布范围", self.observer.dist_plot),
            ("03_对比分析", self.comparator.plot),
            ("04_回归拟合", self.modeler.fit_plot),
            ("04_模型验证", self.modeler.val_plot),
            ("05a_复利频数", self.tvm.c_plot),
            ("05b_还款计划", self.tvm.l_plot),
            ("05c_NPV曲线", self.tvm.cf_plot1),
            ("05d_久期分解", self.tvm.cf_plot2),
            ("05e_收益率", self.tvm.p_plot),
        ]

    @staticmethod
    def _app_root() -> str:
        from ..core import paths

        return paths.app_root()

    def _chart_export_dir(self) -> str:
        """导出落点：安装目录下的 exports/，只读安装位置自动回退到用户目录。

        旧行为是写到数据文件旁边——那会污染数据目录（实测把 5 个 PNG
        写进了 data/samples/ 并被提交进仓库），数据不可变的原则也被破坏。
        落点策略统一在 core/paths.py，崩溃日志与自检报告共用同一套规则。
        """
        from ..core import paths

        return paths.writable_dir("exports")

    def export_charts(self):
        if not has_data(self, self.ds, "该操作"):
            return
        out = os.path.join(self._chart_export_dir(), f"图表导出_{datetime.now():%m%d_%H%M%S}")
        os.makedirs(out, exist_ok=True)
        saved = []
        self._show_busy("正在导出图表…")
        try:
            for name, area in self._chart_areas():
                fig = area.current_figure() if area else None
                if fig is not None:
                    p = os.path.join(out, f"{name}.png")
                    fig.savefig(p, dpi=170)
                    saved.append(p)
        finally:
            self._hide_busy()
        self.statusBar().showMessage(f"已导出 {len(saved)} 张图到 {out}")
        self._log("导出图表", f"{len(saved)} 张")
        QDesktopServices.openUrl(QUrl.fromLocalFile(out))

    # ---------- 分析报告 ----------
    @staticmethod
    def _table_html(table: QTableWidget) -> str:
        cols, rows = table.columnCount(), table.rowCount()
        if cols == 0 or rows == 0:
            return "<p class='empty'>（暂无结果）</p>"
        head = "".join(
            f"<th>{htmllib.escape(table.horizontalHeaderItem(i).text() if table.horizontalHeaderItem(i) else '')}</th>"
            for i in range(cols)
        )
        body = []
        for r in range(rows):
            cells = []
            for c in range(cols):
                item = table.item(r, c)
                cells.append(f"<td>{htmllib.escape(item.text() if item else '')}</td>")
            body.append("<tr>" + "".join(cells) + "</tr>")
        return f"<table><thead><tr>{head}</tr></thead><tbody>{''.join(body)}</tbody></table>"

    @staticmethod
    def _figure_html(area) -> str:
        fig = area.current_figure() if area else None
        if fig is None:
            return ""
        buf = BytesIO()
        try:
            fig.savefig(buf, format="png", dpi=110)
        except Exception:
            return ""
        data = base64.b64encode(buf.getvalue()).decode("ascii")
        return f"<figure><img src='data:image/png;base64,{data}' alt='图'/></figure>"

    def _report_html(self, inline_images: bool = True) -> str:
        """生成报告 HTML。inline_images=False 时图表用相对文件名，由 PDF 导出逐张注册资源。"""
        info = f"<p><b>{self.ds.shape_text}</b>　来源：{htmllib.escape(self.ds.source)}</p>"
        if self.ds.warnings:
            info += "<ul>" + "".join(f"<li>{htmllib.escape(w)}</li>" for w in self.ds.warnings) + "</ul>"

        plain_explain = re.sub(r"<[^>]+>", "", self.comparator.test_lbl.text())
        sections = [
            ("数据概览", info + self._table_html(self.overview.table)),
            ("数据预览（前 200 行）", self._table_html(self.overview.preview_table)),
            ("描述统计与异常值", self._table_html(self.observer.stat_table) + self._table_html(self.observer.out_table)),
            ("对比分析", f"<p>{htmllib.escape(plain_explain)}</p>" + self._table_html(self.comparator.table)),
            ("回归方程与参数", self._table_html(self.modeler.eq_table) + self._table_html(self.modeler.param_table)),
            ("操作记录", self._table_html(self.history_table)),
        ]
        body = "".join(f"<section><h2>{title}</h2>{content}</section>" for title, content in sections)

        figs = []
        for i, (name, area) in enumerate(self._chart_areas()):
            fig = area.current_figure() if area else None
            if fig is None:
                continue
            if inline_images:
                figs.append(self._figure_html(area))
            else:
                figs.append(f"<figure><img src='fig_{i:02d}.png' alt='{htmllib.escape(name)}'/></figure>")

        return f"""<!DOCTYPE html>
<html lang="zh-CN"><head><meta charset="utf-8"><title>DataLens 分析报告</title>
<style>
body {{ font-family: "Microsoft YaHei", "PingFang SC", sans-serif; margin: 32px; color: #1f2937; }}
h1 {{ font-size: 22px; }} h2 {{ font-size: 16px; border-left: 4px solid #2563eb; padding-left: 8px; margin-top: 28px; }}
table {{ border-collapse: collapse; width: 100%; font-size: 12px; margin: 8px 0; }}
th, td {{ border: 1px solid #e5e7eb; padding: 4px 6px; text-align: right; }}
th {{ background: #f3f4f6; }} td:first-child, th:first-child {{ text-align: left; }}
figure {{ margin: 12px 0; }} img {{ max-width: 100%; border: 1px solid #e5e7eb; }}
.empty {{ color: #9ca3af; }} .meta {{ color: #6b7280; font-size: 12px; }}
</style></head><body>
<h1>DataLens 分析报告</h1>
<p class="meta">生成时间：{datetime.now():%Y-%m-%d %H:%M:%S}　数据：{htmllib.escape(os.path.basename(self.ds.source))}</p>
{body}
<section><h2>图表</h2>{"".join(figs) or "<p class='empty'>（暂无图表，先在对应页签生成后再导出）</p>"}</section>
</body></html>"""

    def export_report(self, path: str | None = None):
        """把当前数据字典、各页结果与已生成的图导出为一份 HTML 报告。

        path 为空时弹出保存框；传入路径则直接写入（自检脚本走这条路）。
        """
        if not has_data(self, self.ds, "该操作"):
            return
        if path is None:
            start = os.path.join(self._chart_export_dir(), "DataLens分析报告.html")
            dlg = QFileDialog(self, "保存分析报告", start, "HTML 报告 (*.html)")
            dlg.setAcceptMode(QFileDialog.AcceptSave)
            dlg.setDefaultSuffix("html")
            dlg.setOption(QFileDialog.DontUseNativeDialog, True)
            if dlg.exec() != QDialog.Accepted:
                return
            files = dlg.selectedFiles()
            if not files:
                return
            path = files[0]
        if not path.lower().endswith((".html", ".htm")):
            path += ".html"

        self._show_busy("正在生成 HTML 报告…")
        try:
            try:
                with open(path, "w", encoding="utf-8") as f:
                    f.write(self._report_html())
            except OSError as e:
                self.statusBar().showMessage(f"报告保存失败：{e}")
                return
        finally:
            self._hide_busy()
        self.statusBar().showMessage(f"报告已保存：{path}")
        self._log("导出报告", os.path.basename(path))

    def export_pdf(self, path: str | None = None):
        """把同一份报告用 Qt 打印引擎输出为 PDF；图表以 QTextDocument 资源注册，不写临时文件。"""
        if not has_data(self, self.ds, "该操作"):
            return
        if path is None:
            start = os.path.join(self._chart_export_dir(), "DataLens分析报告.pdf")
            dlg = QFileDialog(self, "保存 PDF 报告", start, "PDF 文件 (*.pdf)")
            dlg.setAcceptMode(QFileDialog.AcceptSave)
            dlg.setDefaultSuffix("pdf")
            dlg.setOption(QFileDialog.DontUseNativeDialog, True)
            if dlg.exec() != QDialog.Accepted:
                return
            files = dlg.selectedFiles()
            if not files:
                return
            path = files[0]
        if not path.lower().endswith(".pdf"):
            path += ".pdf"

        try:
            from PySide6.QtGui import QImage, QPageSize, QTextDocument
            from PySide6.QtPrintSupport import QPrinter
        except ImportError as e:
            self.statusBar().showMessage(f"当前环境缺少 Qt 打印模块，无法导出 PDF：{e}")
            return

        self._show_busy("正在生成 PDF 报告…")
        try:
            try:
                doc = QTextDocument()
                doc.setHtml(self._report_html(inline_images=False))
                # 图片以 QTextDocument 资源形式注册，不落临时文件，避免 Windows 上删不掉的句柄
                for i, (name, area) in enumerate(self._chart_areas()):
                    fig = area.current_figure() if area else None
                    if fig is None:
                        continue
                    buf = BytesIO()
                    try:
                        fig.savefig(buf, format="png", dpi=110)
                    except Exception:
                        continue
                    image = QImage.fromData(buf.getvalue(), "PNG")
                    if not image.isNull():
                        doc.addResource(QTextDocument.ImageResource, QUrl(f"fig_{i:02d}.png"), image)
                printer = QPrinter(QPrinter.HighResolution)
                printer.setOutputFormat(QPrinter.PdfFormat)
                printer.setOutputFileName(path)
                try:
                    printer.setPageSize(QPageSize(QPageSize.A4))
                except Exception:
                    pass
                doc.print_(printer)
            except Exception as e:
                self.statusBar().showMessage(f"PDF 导出失败：{e}")
                return
        finally:
            self._hide_busy()

        if not os.path.exists(path) or os.path.getsize(path) == 0:
            self.statusBar().showMessage("PDF 导出失败：文件没有生成")
            return
        self.statusBar().showMessage(f"PDF 已保存：{path}")
        self._log("导出 PDF", os.path.basename(path))

    def toggle_theme(self):
        self._dark = not self._dark
        self.setStyleSheet(STYLE + DARK if self._dark else STYLE)
        # matplotlib 画布不吃 Qt 样式表：换主题时要单独重染。
        # 只重染当前页的画布——一次重绘十张图会卡 1-2 秒，切到别的页时再补。
        from ..core import plots as P
        from .widgets import PlotArea

        P.set_rc_theme(self._dark)
        cur = self.tabs.currentWidget()
        for area in (cur.findChildren(PlotArea) if cur is not None else []):
            if area.canvas is not None:
                P.restyle_figure(area.canvas.figure, self._dark)
                area.canvas.draw_idle()

    def _retheme_current_tab(self, *_):
        """切页签时把该页已有的图表补染成当前主题。"""
        from ..core import plots as P
        from .widgets import PlotArea

        cur = self.tabs.currentWidget()
        for area in (cur.findChildren(PlotArea) if cur is not None else []):
            if area.canvas is not None:
                P.restyle_figure(area.canvas.figure, self._dark)
                area.canvas.draw_idle()

    def closeEvent(self, event):
        # 后台方程搜索可能还在跑；先等它结束，避免 QThread 被销毁时崩溃
        try:
            self.modeler.shutdown()
        except Exception:
            pass
        super().closeEvent(event)

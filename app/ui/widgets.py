"""界面通用控件：列选择器、图表容器、卡片与若干排版小工具。"""
from __future__ import annotations

import numpy as np
from matplotlib.backends.backend_qtagg import FigureCanvasQTAgg
from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QFont
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QFileDialog,
    QFrame,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QMenu,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from ..core.io import KIND_NUMERIC, Dataset


class ColumnCombo(QComboBox):
    """按列类型过滤的下拉选择器。"""

    def __init__(self, kinds: tuple[str, ...] | None = None, parent: QWidget | None = None):
        super().__init__(parent)
        self.kinds = kinds
        self.setMinimumWidth(150)

    def _candidate_names(self, ds: Dataset) -> list[str]:
        if self.kinds is None:
            return ds.names
        return [c for c in ds.names if ds.info(c).kind in self.kinds]

    def load(self, ds: Dataset | None, prefer: str | None = None):
        self._fill(None if ds is None else self._candidate_names(ds), prefer)

    def load_specific(self, ds: Dataset | None, names: list[str], prefer: str | None = None):
        """按显式列清单填充，用于"因变量"这类跨类型的候选集合。"""
        if ds is None:
            self._fill([], prefer)
            return
        self._fill([n for n in names if n in ds.names], prefer)

    def _fill(self, names: list[str] | None, prefer: str | None):
        self.blockSignals(True)
        self.clear()
        if names:
            texts = [str(n) for n in names]
            self.addItems(texts)
            if prefer and str(prefer) in texts:
                self.setCurrentText(str(prefer))
        self.blockSignals(False)


class MultiColumnList(QWidget):
    """可勾选的多列选择器（用于自变量组合）。"""

    changed = Signal()

    def __init__(self, kinds: tuple[str, ...] = (KIND_NUMERIC,), parent: QWidget | None = None):
        super().__init__(parent)
        self.kinds = kinds
        self._list = ColumnList()
        self._list.changed.connect(self.changed)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.addWidget(self._list)

    def load(self, ds: Dataset | None, exclude: str | None = None):
        """装入候选变量；标识列与疑似泄漏列（如客户id、贝叶斯后验概率）不进入。"""
        self._list.clear()
        if ds is None:
            return
        bad = set(ds.suspect_cols)
        for c in ds.names:
            if ds.info(c).kind in self.kinds and c != exclude and c not in bad:
                self._list.add_item(str(c))

    def selected(self) -> list[str]:
        return self._list.selected()

    def set_all(self, on: bool):
        self._list.set_all(on)

    def set_checked(self, names: list[str]):
        """只勾选给定列，其余取消勾选。"""
        self._list.set_checked(names)


class RowCheckBox(QCheckBox):
    """整行可点的复选框：默认 QCheckBox 只有小方框和文字区域响应，右侧空白点击无效。"""

    def hitButton(self, pos) -> bool:
        return self.rect().contains(pos)


class ColumnList(QWidget):
    """带复选框的列清单。

    用真正的 QCheckBox 而不是 QListWidget 的勾选项：QListWidget 只有点中小方框
    才切换状态，点文字没反应，用户会以为"点不了"；QCheckBox 点整行标签都能勾选。
    """

    changed = Signal()

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self._checks: list[QCheckBox] = []
        self._area = QScrollArea()
        self._area.setWidgetResizable(True)
        self._area.setFrameShape(QFrame.NoFrame)
        host = QWidget()
        self._box = QVBoxLayout(host)
        self._box.setContentsMargins(2, 2, 2, 2)
        self._box.setSpacing(6)
        self._box.addStretch(1)
        self._area.setWidget(host)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.addWidget(self._area)

    def clear(self):
        for check in self._checks:
            self._box.removeWidget(check)
            check.deleteLater()
        self._checks = []

    def add_item(self, text: str, checked: bool = False):
        check = RowCheckBox(text)
        check.setChecked(checked)
        check.setToolTip(text)
        check.setCursor(Qt.PointingHandCursor)
        check.toggled.connect(lambda _checked=False: self.changed.emit())
        self._checks.append(check)
        # 末尾有一个 stretch，插在它前面，避免复选行被拉高
        self._box.insertWidget(self._box.count() - 1, check)

    def selected(self) -> list[str]:
        return [check.text() for check in self._checks if check.isChecked()]

    def set_all(self, on: bool):
        for check in self._checks:
            check.setChecked(on)

    def set_checked(self, names: list[str]):
        wanted = set(names)
        for check in self._checks:
            check.setChecked(check.text() in wanted)

    def checkboxes(self) -> list[QCheckBox]:
        """给自检脚本用：暴露当前复选框，便于模拟点击。"""
        return list(self._checks)


class PlotArea(QWidget):
    """承载一张可替换的 Figure，并支持滚轮缩放 / 拖动平移 / 双击复位 / 右键保存。

    没有采用 matplotlib 的整条导航工具栏：模型页一屏放两张图时，工具栏会挤占
    本就紧张的绘图高度；这里把交互做成"直接在图上操作"，不占布局空间。
    """

    def __init__(self, placeholder: str = "请选择数据与参数后生成图表", parent: QWidget | None = None):
        super().__init__(parent)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        self.hint = QLabel(placeholder)
        self.hint.setAlignment(Qt.AlignCenter)
        self.hint.setProperty("role", "hint")
        lay.addWidget(self.hint)
        self.canvas: FigureCanvasQTAgg | None = None
        self._home: list[tuple[tuple, tuple]] = []
        self._pan: tuple | None = None

    # ---------- 生命周期 ----------
    def show_figure(self, fig) -> None:
        self.clear()
        self.hint.hide()
        self.canvas = FigureCanvasQTAgg(fig)
        self.canvas.setParent(self)
        self.canvas.setToolTip("滚轮缩放 · 按住左键拖动平移 · 双击复位 · 右键保存图片")
        self.layout().addWidget(self.canvas)
        self._home = [(ax.get_xlim(), ax.get_ylim()) for ax in fig.axes]
        c = self.canvas
        c.mpl_connect("scroll_event", self._on_scroll)
        c.mpl_connect("button_press_event", self._on_press)
        c.mpl_connect("motion_notify_event", self._on_motion)
        c.mpl_connect("button_release_event", self._on_release)
        c.mpl_connect("button_press_event", self._on_double)
        c.setContextMenuPolicy(Qt.CustomContextMenu)
        c.customContextMenuRequested.connect(self._context_menu)
        c.draw_idle()

    def clear(self) -> None:
        """撤掉当前图并重新显示占位提示（换数据集或换参数时避免旧图误导）。"""
        self._pan = None
        self._home = []
        if self.canvas is not None:
            self.layout().removeWidget(self.canvas)
            self.canvas.setParent(None)
            self.canvas = None
        self.hint.show()

    def current_figure(self):
        return self.canvas.figure if self.canvas else None

    # ---------- 交互 ----------
    def _on_scroll(self, event) -> None:
        ax = event.inaxes
        if ax is None or event.xdata is None or event.ydata is None:
            return
        factor = 1.25 if event.button == "down" else 0.8
        x0, x1 = ax.get_xlim()
        ax.set_xlim(event.xdata - (event.xdata - x0) * factor, event.xdata + (x1 - event.xdata) * factor)
        if ax.get_yscale() == "log":
            y0, y1 = ax.get_ylim()
            if y0 > 0 and y1 > 0 and event.ydata > 0:
                lo, hi, y = np.log10(y0), np.log10(y1), np.log10(event.ydata)
                ax.set_ylim(10 ** (y - (y - lo) * factor), 10 ** (y + (hi - y) * factor))
        else:
            y0, y1 = ax.get_ylim()
            ax.set_ylim(event.ydata - (event.ydata - y0) * factor, event.ydata + (y1 - event.ydata) * factor)
        self.canvas.draw_idle()

    def _on_press(self, event) -> None:
        if event.dblclick:
            return
        if event.button == 1 and event.inaxes is not None and event.xdata is not None:
            ax = event.inaxes
            self._pan = (ax, event.xdata, event.ydata, ax.get_xlim(), ax.get_ylim())
            self.canvas.setCursor(Qt.ClosedHandCursor)

    def _on_motion(self, event) -> None:
        if self._pan is None or event.xdata is None or event.ydata is None:
            return
        ax, x0, y0, xlim, ylim = self._pan
        dx, dy = event.xdata - x0, event.ydata - y0
        ax.set_xlim(xlim[0] - dx, xlim[1] - dx)
        ax.set_ylim(ylim[0] - dy, ylim[1] - dy)
        self.canvas.draw_idle()

    def _on_release(self, event) -> None:
        if self._pan is not None:
            self._pan = None
            self.canvas.unsetCursor()

    def _on_double(self, event) -> None:
        if event.dblclick:
            self.reset_view()

    def reset_view(self) -> None:
        if self.canvas is None or not self._home:
            return
        for ax, (xlim, ylim) in zip(self.canvas.figure.axes, self._home):
            ax.set_xlim(xlim)
            ax.set_ylim(ylim)
        self.canvas.draw_idle()

    def _context_menu(self, pos) -> None:
        if self.canvas is None:
            return
        menu = QMenu(self)
        act_save = menu.addAction("保存图片…")
        act_reset = menu.addAction("重置缩放")
        chosen = menu.exec(self.canvas.mapToGlobal(pos))
        if chosen is act_save:
            self._save_image()
        elif chosen is act_reset:
            self.reset_view()

    def _save_image(self) -> None:
        fig = self.current_figure()
        if fig is None:
            return
        path, _ = QFileDialog.getSaveFileName(self, "保存图片", "chart.png", "PNG 图片 (*.png)")
        if not path:
            return
        if not path.lower().endswith(".png"):
            path += ".png"
        fig.savefig(path, dpi=170)


class Card(QGroupBox):
    """白底圆角卡片，内部统一走竖直布局。"""

    def __init__(self, title: str, parent: QWidget | None = None):
        super().__init__(title, parent)
        self.setObjectName("Card")
        self._lay = QVBoxLayout(self)
        self._lay.setSpacing(8)

    def add(self, w):
        self._lay.addWidget(w)
        return w

    def add_row(self, *ws):
        row = QHBoxLayout()
        row.setSpacing(8)
        for w in ws:
            row.addWidget(w)
        self._lay.addLayout(row)
        return row

    def addLayout(self, layout):  # noqa: N802 - 与 QBoxLayout 命名保持一致
        self._lay.addLayout(layout)
        return layout


def HLabel(text: str, role: str = "muted") -> QLabel:
    """次要颜色的说明文字。"""
    lbl = QLabel(text)
    lbl.setProperty("role", role)
    lbl.setWordWrap(True)
    return lbl


def section(text: str) -> QLabel:
    """加粗小标题。"""
    lbl = QLabel(text)
    f = QFont()
    f.setBold(True)
    f.setPointSize(10)
    lbl.setFont(f)
    return lbl

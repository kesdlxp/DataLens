"""界面通用控件。"""
from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtGui import QFont
from PySide6.QtWidgets import (
    QComboBox,
    QFrame,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QVBoxLayout,
    QWidget,
)

from matplotlib.backends.backend_qtagg import FigureCanvasQTAgg

from ..core.io import KIND_LABEL, Dataset


class ColumnCombo(QComboBox):
    """按列类型过滤的下拉选择器。"""

    def __init__(self, kinds: tuple[str, ...] | None = None, parent: QWidget | None = None):
        super().__init__(parent)
        self.kinds = kinds
        self.setMinimumWidth(150)

    def load(self, ds: Dataset | None, prefer: str | None = None):
        self.blockSignals(True)
        self.clear()
        if ds is None:
            self.blockSignals(False)
            return
        cols = ds.df.columns if self.kinds is None else [c for c in ds.names if ds.info(c).kind in self.kinds]
        self.addItems([str(c) for c in cols])
        if prefer and prefer in [str(c) for c in cols]:
            self.setCurrentText(str(prefer))
        self.blockSignals(False)

    def load_specific(self, ds: Dataset | None, names: list[str], prefer: str | None = None):
        """按显式列清单填充，用于"因变量"这类跨类型的候选集合。"""
        self.blockSignals(True)
        self.clear()
        if ds is not None:
            self.addItems([str(n) for n in names if n in ds.names])
            if prefer and prefer in [str(n) for n in names]:
                self.setCurrentText(str(prefer))
        self.blockSignals(False)


class MultiColumnList(QWidget):
    """可勾选的多列选择器（用于自变量组合）。"""

    def __init__(self, kinds=("numeric",), parent: QWidget | None = None):
        super().__init__(parent)
        self.kinds = kinds
        self._list = ColumnList()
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


class ColumnList(QWidget):
    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        from PySide6.QtWidgets import QListWidget, QListWidgetItem

        self.items_widget = QListWidget()
        self.items_widget.setSelectionMode(QListWidget.NoSelection)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.addWidget(self.items_widget)

    def clear(self):
        self.items_widget.clear()

    def add_item(self, text: str, checked: bool = False):
        from PySide6.QtWidgets import QListWidgetItem

        it = QListWidgetItem(text)
        it.setFlags(it.flags() | Qt.ItemIsUserCheckable)
        it.setCheckState(Qt.Checked if checked else Qt.Unchecked)
        self.items_widget.addItem(it)

    def selected(self) -> list[str]:
        out = []
        for i in range(self.items_widget.count()):
            it = self.items_widget.item(i)
            if it.checkState() == Qt.Checked:
                out.append(it.text())
        return out

    def set_all(self, on: bool):
        for i in range(self.items_widget.count()):
            self.items_widget.item(i).setCheckState(Qt.Checked if on else Qt.Unchecked)


class PlotArea(QWidget):
    """承载一张可替换的 Figure。"""

    def __init__(self, placeholder: str = "请选择数据与参数后生成图表", parent: QWidget | None = None):
        super().__init__(parent)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        self.hint = QLabel(placeholder)
        self.hint.setAlignment(Qt.AlignCenter)
        self.hint.setProperty("role", "hint")
        lay.addWidget(self.hint)
        self.canvas: FigureCanvasQTAgg | None = None

    def show_figure(self, fig) -> None:
        if self.canvas is not None:
            self.layout().removeWidget(self.canvas)
            self.canvas.setParent(None)
            self.canvas = None
        self.hint.hide()
        self.canvas = FigureCanvasQTAgg(fig)
        self.canvas.setParent(self)
        self.layout().addWidget(self.canvas)
        self.canvas.draw_idle()

    def current_figure(self):
        return self.canvas.figure if self.canvas else None


class Card(QGroupBox):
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
    lbl = QLabel(text)
    lbl.setProperty("role", role)
    lbl.setWordWrap(True)
    return lbl


def section(text: str) -> QLabel:
    lbl = QLabel(text)
    f = QFont()
    f.setBold(True)
    f.setPointSize(10)
    lbl.setFont(f)
    return lbl


def hline() -> QFrame:
    ln = QFrame()
    ln.setFrameShape(QFrame.HLine)
    ln.setProperty("role", "line")
    return ln


def kind_badge(ds: Dataset, col: str) -> str:
    return KIND_LABEL.get(ds.info(col).kind, "?")

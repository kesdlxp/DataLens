"""全表编辑对话框：QTableView + 自定义模型，支持任意行修改与撤销/重做。"""
from __future__ import annotations

from PySide6.QtCore import QAbstractTableModel, QModelIndex, Qt, Signal
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QAbstractItemView,
    QDialog,
    QDialogButtonBox,
    QHBoxLayout,
    QPushButton,
    QTableView,
    QVBoxLayout,
)

from ..core import edit as edit_core
from ..core.io import Dataset
from .widgets import HLabel


class PandasTableModel(QAbstractTableModel):
    """直接读写 Dataset.df 的表格模型；只申请可见单元格，几万行也不卡。"""

    error = Signal(str)
    edited = Signal()

    def __init__(self, ds: Dataset, parent=None):
        super().__init__(parent)
        self.ds = ds
        self._df = ds.df
        self.undo_stack: list[tuple] = []
        self.redo_stack: list[tuple] = []
        self.edit_count = 0

    # ---------- 只读接口 ----------
    def rowCount(self, parent=QModelIndex()) -> int:
        return 0 if parent.isValid() else len(self._df)

    def columnCount(self, parent=QModelIndex()) -> int:
        return 0 if parent.isValid() else len(self._df.columns)

    def data(self, index, role=Qt.DisplayRole):
        if not index.isValid():
            return None
        if role in (Qt.DisplayRole, Qt.ToolTipRole, Qt.EditRole):
            value = self._df.iat[index.row(), index.column()]
            text = edit_core.format_cell(value, raw=True)
            if role == Qt.EditRole:
                return "" if text == "—" else text
            return text
        return None

    def headerData(self, section, orientation, role=Qt.DisplayRole):
        if role != Qt.DisplayRole:
            return None
        if orientation == Qt.Horizontal:
            return str(self._df.columns[section])
        return section + 1

    def flags(self, index):
        if not index.isValid():
            return Qt.NoItemFlags
        return Qt.ItemIsEnabled | Qt.ItemIsSelectable | Qt.ItemIsEditable

    # ---------- 写入与撤销 ----------
    def setData(self, index, value, role=Qt.EditRole) -> bool:
        if role != Qt.EditRole or not index.isValid():
            return False
        name = self._df.columns[index.column()]
        row_label = self._df.index[index.row()]
        old = self._df.at[row_label, name]
        try:
            _, new = edit_core.write_cell(self.ds, row_label, name, str(value))
        except (ValueError, TypeError) as e:
            self.error.emit(str(e))
            return False
        self.undo_stack.append((row_label, name, index.column(), old, new))
        self.redo_stack.clear()
        self.edit_count += 1
        self.dataChanged.emit(index, index)
        self.edited.emit()
        return True

    def undo(self) -> int:
        if not self.undo_stack:
            return 0
        row_label, name, col, old, new = self.undo_stack.pop()
        edit_core.restore_cell(self.ds, row_label, name, old)
        row = self._df.index.get_loc(row_label)
        if not isinstance(row, int):
            row = int(row)
        idx = self.index(row, col)
        self.dataChanged.emit(idx, idx)
        self.redo_stack.append((row_label, name, col, old, new))
        self.edited.emit()
        return 1

    def redo(self) -> int:
        if not self.redo_stack:
            return 0
        row_label, name, col, old, new = self.redo_stack.pop()
        edit_core.restore_cell(self.ds, row_label, name, new)
        row = self._df.index.get_loc(row_label)
        if not isinstance(row, int):
            row = int(row)
        idx = self.index(row, col)
        self.dataChanged.emit(idx, idx)
        self.undo_stack.append((row_label, name, col, old, new))
        self.edited.emit()
        return 1

    def undo_all(self) -> int:
        count = 0
        while self.undo_stack:
            count += self.undo()
        return count


class EditTableDialog(QDialog):
    """全表编辑入口；关闭后编辑已经写回 Dataset，由主窗口统一刷新。"""

    def __init__(self, ds: Dataset, parent=None):
        super().__init__(parent)
        self.ds = ds
        self.setWindowTitle("全表编辑")
        self.resize(1100, 720)
        root = QVBoxLayout(self)
        root.addWidget(HLabel(
            f"共 {len(ds.df):,} 行 × {ds.df.shape[1]} 列。双击单元格直接编辑，"
            "修改立即写回当前数据；Ctrl+Z 撤销、Ctrl+Shift+Z 重做。"
        ))

        bar = QHBoxLayout()
        self.undo_btn = QPushButton("撤销")
        self.redo_btn = QPushButton("重做")
        self.undo_all_btn = QPushButton("全部撤销")
        self.status = HLabel("")
        bar.addWidget(self.undo_btn)
        bar.addWidget(self.redo_btn)
        bar.addWidget(self.undo_all_btn)
        bar.addWidget(self.status, 1)
        root.addLayout(bar)

        self.model = PandasTableModel(ds, self)
        self.view = QTableView()
        self.view.setModel(self.model)
        self.view.setEditTriggers(
            QAbstractItemView.DoubleClicked | QAbstractItemView.EditKeyPressed
        )
        self.view.setSelectionBehavior(QAbstractItemView.SelectItems)
        self.view.horizontalHeader().setDefaultSectionSize(110)
        self.view.verticalHeader().setDefaultSectionSize(24)
        root.addWidget(self.view, 1)

        buttons = QDialogButtonBox(QDialogButtonBox.Close)
        buttons.button(QDialogButtonBox.Close).setText("关闭（编辑已保存）")
        buttons.clicked.connect(lambda _btn: self.accept())
        root.addWidget(buttons)

        undo_sc = QShortcut(QKeySequence.Undo, self)
        undo_sc.activated.connect(self._undo)
        redo_sc = QShortcut(QKeySequence.Redo, self)
        redo_sc.activated.connect(self._redo)
        self.undo_btn.clicked.connect(self._undo)
        self.redo_btn.clicked.connect(self._redo)
        self.undo_all_btn.clicked.connect(self._undo_all)
        self.model.error.connect(lambda msg: self.status.setText(f"<span style='color:#b91c1c'>{msg}</span>"))
        self.model.edited.connect(self._refresh_buttons)
        self._refresh_buttons()

    def _refresh_buttons(self):
        self.undo_btn.setEnabled(bool(self.model.undo_stack))
        self.redo_btn.setEnabled(bool(self.model.redo_stack))
        self.undo_all_btn.setEnabled(bool(self.model.undo_stack))

    def _undo(self):
        self.status.setText(f"已撤销 {self.model.undo()} 处修改" if self.model.undo_stack else "没有可撤销的修改")
        self._refresh_buttons()

    def _redo(self):
        self.status.setText(f"已重做 {self.model.redo()} 处修改" if self.model.redo_stack else "没有可重做的修改")
        self._refresh_buttons()

    def _undo_all(self):
        count = self.model.undo_all()
        self.status.setText(f"已撤销全部 {count} 处修改")
        self._refresh_buttons()

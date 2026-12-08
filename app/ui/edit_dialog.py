"""全表编辑对话框：QTableView + 自定义模型，支持任意行修改、增删行列与撤销/重做。"""
from __future__ import annotations

from copy import deepcopy

from PySide6.QtCore import QAbstractTableModel, QModelIndex, Qt, Signal
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QAbstractItemView,
    QDialog,
    QDialogButtonBox,
    QHBoxLayout,
    QInputDialog,
    QMessageBox,
    QPushButton,
    QTableView,
    QVBoxLayout,
)

from ..core import edit as edit_core
from ..core.io import (
    KIND_BOOLEAN,
    KIND_CATEGORY,
    KIND_DATETIME,
    KIND_IDENTIFIER,
    KIND_NUMERIC,
    KIND_TEXT,
    Dataset,
)
from .widgets import HLabel

TYPE_CHOICES = [
    ("数值", KIND_NUMERIC),
    ("类别", KIND_CATEGORY),
    ("时间", KIND_DATETIME),
    ("布尔", KIND_BOOLEAN),
    ("文本", KIND_TEXT),
    ("标识", KIND_IDENTIFIER),
]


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


class EditTableDialog(QDialog):
    """全表编辑入口；关闭后编辑已经写回 Dataset，由主窗口统一刷新。"""

    STRUCT_MAX = 10

    def __init__(self, ds: Dataset, parent=None):
        super().__init__(parent)
        self.ds = ds
        self.structure_stack: list[tuple] = []
        self.setWindowTitle("全表编辑")
        self.resize(1120, 720)
        root = QVBoxLayout(self)
        root.addWidget(HLabel(
            f"共 {len(ds.df):,} 行 × {ds.df.shape[1]} 列。双击单元格编辑，Ctrl+Z 撤销、Ctrl+Shift+Z 重做。"
            "添加/删除行列会清空当前单元格撤销记录，且不能重做结构修改。"
        ))

        bar = QHBoxLayout()
        self.add_row_btn = QPushButton("添加行")
        self.del_row_btn = QPushButton("删除行")
        self.add_col_btn = QPushButton("添加列")
        self.del_col_btn = QPushButton("删除列")
        self.undo_btn = QPushButton("撤销")
        self.redo_btn = QPushButton("重做")
        self.undo_all_btn = QPushButton("全部撤销")
        self.status = HLabel("")
        for button in (
            self.add_row_btn,
            self.del_row_btn,
            self.add_col_btn,
            self.del_col_btn,
        ):
            bar.addWidget(button)
        bar.addSpacing(12)
        for button in (self.undo_btn, self.redo_btn, self.undo_all_btn):
            bar.addWidget(button)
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
        self.add_row_btn.clicked.connect(self._add_row)
        self.del_row_btn.clicked.connect(self._delete_row)
        self.add_col_btn.clicked.connect(self._add_column)
        self.del_col_btn.clicked.connect(self._delete_column)
        self.undo_btn.clicked.connect(self._undo)
        self.redo_btn.clicked.connect(self._redo)
        self.undo_all_btn.clicked.connect(self._undo_all)
        self.model.error.connect(lambda msg: self.status.setText(f"<span style='color:#b91c1c'>{msg}</span>"))
        self.model.edited.connect(self._refresh_buttons)
        self._refresh_buttons()

    # ---------- 结构修改 ----------
    def _snapshot(self) -> tuple:
        return (
            self.ds.df.copy(deep=True),
            deepcopy(self.ds.columns),
            self.ds.index_col,
            self.ds.group_col,
        )

    def _apply_structure(self, action, success_text: str):
        snapshot = self._snapshot()
        try:
            result = action()
        except Exception as e:
            self.status.setText(f"<span style='color:#b91c1c'>{e}</span>")
            return None
        self.structure_stack.append(snapshot)
        if len(self.structure_stack) > self.STRUCT_MAX:
            self.structure_stack.pop(0)
        # 结构变了，之前的单元格撤销记录可能指向已删除的行/列，直接清空
        self.model.undo_stack.clear()
        self.model.redo_stack.clear()
        self.model._df = self.ds.df
        self.model.beginResetModel()
        self.model.endResetModel()
        self.status.setText(success_text)
        self._refresh_buttons()
        return result

    def _add_row(self):
        self._apply_structure(lambda: edit_core.add_row(self.ds), "已在末尾添加一行（全缺失，请填写）")
        if len(self.ds.df):
            self.view.selectRow(len(self.ds.df) - 1)
            self.view.scrollToBottom()

    def _delete_row(self):
        index = self.view.currentIndex()
        if not index.isValid():
            self.status.setText("请先选中要删除的行")
            return
        label = self.ds.df.index[index.row()]
        answer = QMessageBox.question(
            self, "删除行", f"确定删除第 {index.row() + 1} 行（索引 {label}）吗？",
            QMessageBox.Yes | QMessageBox.No, QMessageBox.No,
        )
        if answer != QMessageBox.Yes:
            return
        self._apply_structure(
            lambda: edit_core.delete_rows(self.ds, [label]),
            f"已删除行 {label}",
        )

    def _add_column(self):
        name, ok = QInputDialog.getText(self, "添加列", "新列名：")
        if not ok or not str(name).strip():
            return
        labels = [label for label, _ in TYPE_CHOICES]
        choice, ok = QInputDialog.getItem(self, "添加列", "列类型：", labels, 0, False)
        if not ok:
            return
        kind = dict(TYPE_CHOICES)[choice]
        self._apply_structure(
            lambda: edit_core.add_column(self.ds, name, kind),
            f"已添加列「{name}」（{choice}，全缺失）",
        )

    def _delete_column(self):
        index = self.view.currentIndex()
        if not index.isValid():
            self.status.setText("请先选中要删除的列")
            return
        name = self.ds.df.columns[index.column()]
        answer = QMessageBox.question(
            self, "删除列", f"确定删除列「{name}」吗？",
            QMessageBox.Yes | QMessageBox.No, QMessageBox.No,
        )
        if answer != QMessageBox.Yes:
            return
        self._apply_structure(
            lambda: edit_core.delete_columns(self.ds, [name]),
            f"已删除列「{name}」",
        )

    def _restore_snapshot(self, snapshot: tuple):
        df, columns, index_col, group_col = snapshot
        self.ds.df = df
        self.ds.columns = columns
        self.ds.index_col = index_col
        self.ds.group_col = group_col
        self.ds.touch()
        self.model._df = self.ds.df
        self.model.undo_stack.clear()
        self.model.redo_stack.clear()
        self.model.beginResetModel()
        self.model.endResetModel()

    # ---------- 撤销 / 重做 ----------
    def _refresh_buttons(self):
        can_undo = bool(self.model.undo_stack or self.structure_stack)
        self.undo_btn.setEnabled(can_undo)
        self.undo_all_btn.setEnabled(can_undo)
        self.redo_btn.setEnabled(bool(self.model.redo_stack))

    def _undo(self):
        if self.model.undo_stack:
            count = self.model.undo()
            self.status.setText(f"已撤销 {count} 处单元格修改")
        elif self.structure_stack:
            self._restore_snapshot(self.structure_stack.pop())
            self.status.setText("已撤销上一次增删行列")
        else:
            self.status.setText("没有可撤销的修改")
        self._refresh_buttons()

    def _redo(self):
        if self.model.redo_stack:
            count = self.model.redo()
            self.status.setText(f"已重做 {count} 处单元格修改")
        else:
            self.status.setText("没有可重做的修改（结构修改不可重做）")
        self._refresh_buttons()

    def _undo_all(self):
        count = 0
        while self.model.undo_stack:
            count += self.model.undo()
        while self.structure_stack:
            self._restore_snapshot(self.structure_stack.pop())
            count += 1
        self.status.setText(f"已撤销全部 {count} 处修改")
        self._refresh_buttons()

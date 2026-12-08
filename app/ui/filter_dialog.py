"""按条件筛选行的对话框：支持多条件 AND/OR。"""
from __future__ import annotations

from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from ..core import clean as clean_mod
from ..core.io import Dataset
from .widgets import HLabel, section


class FilterDialog(QDialog):
    """条件行：列 / 比较 / 值；多行之间按 AND 或 OR 组合。"""

    def __init__(self, ds: Dataset, parent=None):
        super().__init__(parent)
        self.ds = ds
        self.result_ds: Dataset | None = None
        self.rows: list[dict] = []
        self.setWindowTitle("按条件筛选行")
        self.resize(820, 560)
        root = QVBoxLayout(self)

        root.addWidget(HLabel(
            f"当前 {len(ds.df):,} 行 × {ds.df.shape[1]} 列。"
            "筛选会生成一份新数据，原始数据保持不变；文本/类别列支持等于、不等于、包含。"
        ))

        top = QHBoxLayout()
        top.addWidget(QLabel("多个条件之间"))
        self.how = QComboBox()
        self.how.addItem("全部满足（AND）", "and")
        self.how.addItem("任一满足（OR）", "or")
        top.addWidget(self.how)
        top.addStretch(1)
        root.addLayout(top)

        root.addWidget(section("条件"))
        host = QWidget()
        self.rows_layout = QVBoxLayout(host)
        self.rows_layout.setContentsMargins(0, 0, 0, 0)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setWidget(host)
        root.addWidget(scroll, 1)

        add_btn = QPushButton("+ 添加条件")
        add_btn.clicked.connect(lambda: self._add_row())
        root.addWidget(add_btn)

        self.preview = HLabel("")
        root.addWidget(self.preview)

        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.button(QDialogButtonBox.Ok).setText("应用筛选")
        buttons.accepted.connect(self._apply)
        buttons.rejected.connect(self.reject)
        root.addWidget(buttons)

        self.how.currentIndexChanged.connect(self._sync)
        self._add_row()

    def _add_row(self, column: str | None = None):
        row = QWidget()
        lay = QHBoxLayout(row)
        lay.setContentsMargins(0, 0, 0, 0)
        col = QComboBox()
        for c in self.ds.columns:
            col.addItem(c.name, c.name)
        if column:
            idx = col.findData(column)
            if idx >= 0:
                col.setCurrentIndex(idx)
        op = QComboBox()
        for label, key in clean_mod.FILTER_OPS.items():
            op.addItem(label, key)
        value = QLineEdit()
        value.setPlaceholderText("条件值，例如 100 或 线上")
        remove = QPushButton("删除")
        remove.setFixedWidth(64)
        lay.addWidget(col, 2)
        lay.addWidget(op, 1)
        lay.addWidget(value, 3)
        lay.addWidget(remove)

        rec = {"row": row, "col": col, "op": op, "val": value}
        remove.clicked.connect(lambda: self._remove_row(rec))
        col.currentIndexChanged.connect(self._sync)
        op.currentIndexChanged.connect(self._sync)
        value.textChanged.connect(self._sync)
        self.rows.append(rec)
        self.rows_layout.addWidget(row)
        self._sync()

    def _remove_row(self, rec):
        if len(self.rows) <= 1:
            return
        self.rows.remove(rec)
        self.rows_layout.removeWidget(rec["row"])
        rec["row"].deleteLater()
        self._sync()

    def _conditions(self) -> list[clean_mod.FilterCondition]:
        return [
            clean_mod.FilterCondition(r["col"].currentData(), r["op"].currentData(), r["val"].text())
            for r in self.rows
        ]

    def _build(self) -> Dataset:
        return clean_mod.filter_dataset(self.ds, self._conditions(), self.how.currentData())

    def _sync(self):
        try:
            filtered = self._build()
        except Exception as e:
            self.preview.setText(f"<span style='color:#b91c1c'>{e}</span>")
            return
        self.preview.setText(
            f"筛选后预计 <b>{len(filtered.df):,}</b> 行 × {filtered.df.shape[1]} 列"
            f"（原 {len(self.ds.df):,} 行）。"
        )

    def _apply(self):
        try:
            self.result_ds = self._build()
        except Exception as e:
            self.preview.setText(f"<span style='color:#b91c1c'>{e}</span>")
            return
        self.accept()

"""数据清洗对话框：缺失值清单 + 删列 / 删行 / 填补三步选项。"""
from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QAbstractItemView,
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QDoubleSpinBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QTableWidget,
    QVBoxLayout,
)

from ..core import clean as clean_mod
from ..core.io import Dataset
from .tabs import fill_table
from .widgets import Card, HLabel, section


class CleanDialog(QDialog):
    """把 CleanOptions 做成可点选的对话框；`result_ds` 是应用后的新数据集。"""

    def __init__(self, ds: Dataset, parent=None):
        super().__init__(parent)
        self.ds = ds
        self.result_ds: Dataset | None = None
        self.setWindowTitle("数据清洗")
        self.resize(780, 700)
        root = QVBoxLayout(self)

        missing = clean_mod.missing_table(ds)
        self.info = HLabel(
            f"当前 {len(ds.df):,} 行 × {ds.df.shape[1]} 列；{len(missing)} 列存在缺失。"
            "清洗会生成一份新数据，原始数据保持不变。"
        )
        root.addWidget(self.info)

        root.addWidget(section("缺失值清单"))
        self.missing_table = QTableWidget()
        self.missing_table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.missing_table.verticalHeader().hide()
        self.missing_table.setMaximumHeight(220)
        fill_table(self.missing_table, missing)
        root.addWidget(self.missing_table)

        card = Card("处理方式")
        row1 = QHBoxLayout()
        self.num_fill = QComboBox()
        for key, label in clean_mod.NUMERIC_FILLS.items():
            self.num_fill.addItem(label, key)
        self.cat_fill = QComboBox()
        for key, label in clean_mod.CATEGORY_FILLS.items():
            self.cat_fill.addItem(label, key)
        self.unknown = QLineEdit("未知")
        self.unknown.setMaximumWidth(120)
        row1.addWidget(QLabel("数值列缺失"))
        row1.addWidget(self.num_fill)
        row1.addWidget(QLabel("类别列缺失"))
        row1.addWidget(self.cat_fill)
        row1.addWidget(self.unknown)
        row1.addStretch(1)
        card.addLayout(row1)

        row2 = QHBoxLayout()
        self.drop_cols = QCheckBox("删除缺失率超过")
        self.drop_pct = QDoubleSpinBox()
        self.drop_pct.setRange(0, 100)
        self.drop_pct.setValue(80)
        self.drop_pct.setSuffix(" %")
        row2.addWidget(self.drop_cols)
        row2.addWidget(self.drop_pct)
        row2.addWidget(QLabel("的列"))
        row2.addStretch(1)
        card.addLayout(row2)

        self.drop_rows = QCheckBox("删除在下列列中含缺失的行（默认全选，可取消）")
        card.add(self.drop_rows)
        self.row_cols = QListWidget()
        self.row_cols.setSelectionMode(QAbstractItemView.NoSelection)
        self.row_cols.setMaximumHeight(120)
        for name in (missing["列名"].tolist() if not missing.empty else []):
            item = QListWidgetItem(str(name))
            item.setFlags(item.flags() | Qt.ItemIsUserCheckable)
            item.setCheckState(Qt.Checked)
            self.row_cols.addItem(item)
        card.add(self.row_cols)
        root.addWidget(card)

        self.preview = HLabel("")
        root.addWidget(self.preview)
        root.addStretch(1)

        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.button(QDialogButtonBox.Ok).setText("应用清洗")
        buttons.accepted.connect(self._apply)
        buttons.rejected.connect(self.reject)
        root.addWidget(buttons)

        self.num_fill.currentIndexChanged.connect(self._sync)
        self.cat_fill.currentIndexChanged.connect(self._sync)
        self.unknown.textChanged.connect(self._sync)
        self.drop_cols.toggled.connect(self._sync)
        self.drop_pct.valueChanged.connect(self._sync)
        self.drop_rows.toggled.connect(self._sync)
        self.row_cols.itemChanged.connect(self._sync)
        self._sync()

    # ---------- 选项与预览 ----------
    def _options(self) -> clean_mod.CleanOptions:
        rows = []
        if self.drop_rows.isChecked():
            for i in range(self.row_cols.count()):
                item = self.row_cols.item(i)
                if item.checkState() == Qt.Checked:
                    rows.append(item.text())
        return clean_mod.CleanOptions(
            numeric_fill=self.num_fill.currentData(),
            category_fill=self.cat_fill.currentData(),
            drop_columns_over=self.drop_pct.value() if self.drop_cols.isChecked() else None,
            drop_rows_in=rows,
            unknown_label=self.unknown.text().strip() or "未知",
        )

    def _sync(self):
        self.unknown.setEnabled(self.cat_fill.currentData() == "unknown")
        self.drop_pct.setEnabled(self.drop_cols.isChecked())
        self.row_cols.setEnabled(self.drop_rows.isChecked())
        try:
            cleaned = clean_mod.clean_dataset(self.ds, self._options())
        except Exception as e:
            self.preview.setText(f"<span style='color:#b91c1c'>无法应用：{e}</span>")
            return
        notes = cleaned.warnings[-3:] if cleaned.warnings else []
        self.preview.setText(
            f"应用后预计 <b>{len(cleaned.df):,}</b> 行 × <b>{cleaned.df.shape[1]}</b> 列。"
            + ("<br>" + "<br>".join("· " + n for n in notes) if notes else "")
        )

    def _build(self) -> Dataset:
        return clean_mod.clean_dataset(self.ds, self._options())

    def _apply(self):
        try:
            self.result_ds = self._build()
        except Exception as e:
            self.preview.setText(f"<span style='color:#b91c1c'>无法应用：{e}</span>")
            return
        self.accept()

"""四个功能页：数据总览 / 单变量观察 / 对比分析 / 回归建模。"""
from __future__ import annotations

import numpy as np
import pandas as pd
from PySide6.QtCore import QThread, Qt, Signal
from PySide6.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QButtonGroup,
    QComboBox,
    QDoubleSpinBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QProgressBar,
    QPushButton,
    QRadioButton,
    QSlider,
    QSpinBox,
    QSplitter,
    QTableWidget,
    QTableWidgetItem,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from ..core import edit as edit_core
from ..core import io as dsio
from ..core import models as mdl
from ..core import plots as plt_
from ..core import stats as st
from ..core.io import KIND_BOOLEAN, KIND_CATEGORY, KIND_DATETIME, KIND_NUMERIC
from .validate import has_data, need
from .widgets import Card, ColumnCombo, HLabel, MultiColumnList, PlotArea, section


def _cell_text(value, raw: bool = False) -> str:
    """表格单元格显示文本；预览/全表编辑共用同一套格式化规则。"""
    return edit_core.format_cell(value, raw=raw)


def fill_table(table: QTableWidget, df: pd.DataFrame | None, raw: bool = False):
    """把 DataFrame 填进表格：数值右对齐、列宽封顶 240px，空表则清空。"""
    table.clearContents()
    if df is None or df.empty:
        table.setRowCount(0)
        table.setColumnCount(0)
        return
    table.setColumnCount(len(df.columns))
    table.setRowCount(len(df))
    table.setHorizontalHeaderLabels([str(c) for c in df.columns])
    header = table.horizontalHeader()
    header.setVisible(True)
    header.setSectionResizeMode(QHeaderView.Interactive)
    table.verticalHeader().setDefaultSectionSize(26)
    values = df.to_numpy()
    for i in range(len(df)):
        for j, v in enumerate(values[i]):
            txt = _cell_text(v, raw)
            item = QTableWidgetItem(txt)
            item.setToolTip(txt)
            if j == 0 or isinstance(v, (int, float, np.integer, np.floating)):
                item.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
            table.setItem(i, j, item)
    table.resizeColumnsToContents()
    for j in range(len(df.columns)):
        table.setColumnWidth(j, min(table.columnWidth(j), 240))


class SearchWorker(QThread):
    """在后台线程里跑方程搜索 + 逐步回归，结果通过信号回到界面线程。"""

    done = Signal(object)
    failed = Signal(str)
    stage = Signal(str)

    def __init__(self, ds, y_col: str, x_cols: list[str], min_r2: float, top: int, token: int, parent=None):
        super().__init__(parent)
        self.ds = ds
        self.y_col = y_col
        self.x_cols = list(x_cols)
        self.min_r2 = min_r2
        self.top = top
        self.token = token

    def run(self):
        try:
            self.stage.emit("剔除与标签等价的列…")
            keep, clones = mdl.drop_target_clones(self.ds, self.y_col, self.x_cols)
            self.stage.emit("搜索候选方程…")
            results = mdl.search_equations(
                self.ds, self.y_col, self.x_cols, min_r2=self.min_r2, top=self.top
            )
            self.stage.emit("逐步回归…")
            steps = mdl.forward_selection(self.ds, self.y_col, keep, max_vars=min(5, len(keep)))
            self.done.emit((self.y_col, self.x_cols, keep, clones, results, steps, self.token))
        except Exception as e:  # 后台异常必须回到界面，否则用户只看到进度条消失
            self.failed.emit(f"{type(e).__name__}: {e}")


class BaseTab(QWidget):
    explain = Signal(str)
    changed = Signal()
    busy = Signal(str)
    ready = Signal()

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.ds: dsio.Dataset | None = None

    def set_dataset(self, ds: dsio.Dataset):
        self.ds = ds
        self.on_dataset()

    def on_dataset(self):
        """数据切换后的刷新钩子，子类按需覆写。"""

    def note(self, text: str):
        self.explain.emit(text)

    def begin_busy(self, text: str):
        """通知主窗口显示"正在生图"进度条；同步绘图前先让进度条画出来。"""
        self.busy.emit(text)
        QApplication.processEvents()

    def end_busy(self):
        self.ready.emit()


# ================= 1. 数据总览 =================
class OverviewTab(BaseTab):
    def __init__(self, parent=None):
        super().__init__(parent)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(16, 14, 16, 14)
        lay.setSpacing(12)

        self.info_label = HLabel("尚未加载数据。点击左上角「打开数据」选择 CSV / Excel 文件。")
        lay.addWidget(self.info_label)

        self.tabs = QTabWidget()
        self.table = QTableWidget()
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.verticalHeader().hide()
        dict_page = QWidget()
        dl = QVBoxLayout(dict_page)
        dl.setContentsMargins(0, 0, 0, 0)
        dl.addWidget(self.table)
        self.tabs.addTab(dict_page, "数据字典")

        self.preview_table = QTableWidget()
        self.preview_table.setEditTriggers(
            QAbstractItemView.DoubleClicked | QAbstractItemView.EditKeyPressed
        )
        self.preview_table.verticalHeader().hide()
        self._filling_preview = False
        self._preview_index: list = []
        self.preview_table.itemChanged.connect(self._on_preview_edit)
        prev_page = QWidget()
        pv = QVBoxLayout(prev_page)
        pv.setContentsMargins(0, 0, 0, 0)
        self.preview_hint = HLabel("加载数据后显示前 200 行原始记录")
        pv.addWidget(self.preview_hint)
        pv.addWidget(self.preview_table, 1)
        self.tabs.addTab(prev_page, "数据预览")
        lay.addWidget(self.tabs, 1)

        frow = QHBoxLayout()
        self.preview_btn = QPushButton("生成分布总览图")
        self.preview_plot = PlotArea("总览图将显示在这里")
        self.preview_btn.clicked.connect(self._preview)
        frow.addWidget(self.preview_btn)
        frow.addStretch(1)
        lay.addLayout(frow)
        lay.addWidget(self.preview_plot, 2)

    def on_dataset(self):
        self.info_label.setText(
            f"<b>{self.ds.shape_text}</b>　来源：{self.ds.source}<br>"
            f"数值列 {len(self.ds.numeric_cols)} 个；类别列 {len(self.ds.category_cols)} 个；"
            f"时间列 {len(self.ds.datetime_cols)} 个"
            + ("<br><span style='color:#b45309'>⚠ " + "；".join(self.ds.warnings) + "</span>" if self.ds.warnings else "")
        )
        fill_table(self.table, self.ds.summary_frame())
        head = self.ds.df.head(200)
        self._filling_preview = True
        try:
            fill_table(self.preview_table, head, raw=True)
            self._preview_index = list(head.index)
        finally:
            self._filling_preview = False
        self.preview_hint.setText(
            f"显示前 {len(head):,} 行 / 共 {len(self.ds.df):,} 行、{self.ds.df.shape[1]} 列；"
            "双击单元格可直接改值（只对前 200 行生效），其余数据请用导出/外部工具处理。"
        )
        self.tabs.setCurrentIndex(0)
        self.preview_plot.clear()
        self.note("数据字典由列类型自动推断得到，未假设任何列名。时间列用于趋势与时间段对比，类别列用于分组对比。")

    def _on_preview_edit(self, item):
        """预览表里改一个单元格 → 写回 Dataset，并更新该列的缺失/取值数。"""
        if self._filling_preview or self.ds is None:
            return
        row, col_idx = item.row(), item.column()
        header = self.preview_table.horizontalHeaderItem(col_idx)
        if header is None or row >= len(self._preview_index):
            return
        name = header.text()
        if name not in self.ds.df.columns:
            return
        index = self._preview_index[row]
        old = self.ds.df.at[index, name]
        try:
            _, value = edit_core.write_cell(self.ds, index, name, item.text())
        except (ValueError, TypeError) as e:
            self._filling_preview = True
            item.setText(_cell_text(old, raw=True))
            self._filling_preview = False
            self.explain.emit(f"<span style='color:#b91c1c'>无法修改：{e}</span>")
            return

        self._filling_preview = True
        item.setText(_cell_text(value, raw=True))
        self._filling_preview = False
        self.changed.emit()
        self.explain.emit(
            f"已修改第 {index + 1} 行「{name}」。只支持改预览里的前 200 行；"
            "其他页签的图/表需要重新生成才会用到新值。"
        )

    def _preview(self):
        if self.ds is None:
            return
        self.begin_busy("正在生成总览图…")
        try:
            kinds = {c: self.ds.info(c).kind for c in self.ds.names}
            self.preview_plot.show_figure(plt_.plot_overview(self.ds.df, kinds))
            self.explain.emit("右上为类别构成，右下为相关矩阵；相关矩阵是回归建模时挑选自变量的第一手线索。")
        finally:
            self.end_busy()


# ================= 2. 单变量观察 =================
class ObserverTab(BaseTab):
    def __init__(self, parent=None):
        super().__init__(parent)
        root = QVBoxLayout(self)
        root.setContentsMargins(16, 14, 16, 14)
        root.setSpacing(10)

        bar = QHBoxLayout()
        bar.addWidget(QLabel("变量"))
        self.col = ColumnCombo((KIND_NUMERIC,))
        bar.addWidget(self.col)
        bar.addWidget(QLabel("时间轴"))
        self.xcol = ColumnCombo((KIND_DATETIME, KIND_NUMERIC))
        bar.addWidget(self.xcol)
        # 面板数据（多实体堆在一张表里）必须能选实体，否则按行序连线会在实体之间来回跳
        bar.addWidget(QLabel("实体"))
        self.group = QComboBox()
        self.group.setToolTip("按哪一列区分实体（如股票代码）")
        bar.addWidget(self.group)
        self.entity = QComboBox()
        self.entity.setToolTip("只分析该实体的行；选「全部行」时趋势图可能因跨实体连线而失真")
        bar.addWidget(self.entity)
        self.run = QPushButton("绘制")
        bar.addWidget(self.run)
        bar.addStretch(1)
        root.addLayout(bar)

        inner = QHBoxLayout()
        left = QVBoxLayout()
        card = Card("异常值判据")
        self.method = QComboBox()
        self.method.addItems(list(st.OUTLIER_METHODS))
        card.add_row(QLabel("方法"), self.method)
        self.sens = QSlider(Qt.Horizontal)
        self.sens.setRange(50, 250)
        self.sens.setValue(100)
        self.sens_lbl = QLabel("1.00×")
        self.sens.valueChanged.connect(lambda v: self.sens_lbl.setText(f"{v/100:.2f}×"))
        card.add_row(QLabel("灵敏度"), self.sens, self.sens_lbl)
        win = QSpinBox()
        win.setRange(3, 90)
        win.setValue(7)
        win.setSuffix(" 点")
        self.win_spin = win
        card.add_row(QLabel("滑动窗口"), win)
        card.add(HLabel("3σ 依赖正态假设；IQR 与 MAD 更稳健；IsolationForest 能捕捉非阈值型离群。四种方法并列可切换，是为了在答辩时说清判据选择依据。"))
        left.addWidget(card)

        statcard = Card("统计摘要")
        self.stat_table = QTableWidget()
        self.stat_table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.stat_table.verticalHeader().hide()
        left.addWidget(statcard)
        statcard.add(self.stat_table)
        left.addStretch(1)

        right = QVBoxLayout()
        self.trend_plot = PlotArea("变化趋势图")
        self.dist_plot = PlotArea("分布 / 范围图")
        sp = QSplitter(Qt.Vertical)
        sp.addWidget(self.trend_plot)
        sp.addWidget(self.dist_plot)
        sp.setSizes([430, 360])
        right.addWidget(sp, 3)
        oc = Card("被判定为异常的记录")
        self.out_table = QTableWidget()
        self.out_table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        oc.add(self.out_table)
        right.addWidget(oc, 1)
        # 参数栏固定窄、图表区吃掉剩余宽度：图在右边且占大头
        left_widget = QWidget()
        left_widget.setLayout(left)
        left_widget.setMaximumWidth(340)
        inner.addWidget(left_widget, 1)
        inner.addLayout(right, 4)
        root.addLayout(inner, 1)

        self.run.clicked.connect(self.refresh)
        self.method.currentIndexChanged.connect(self.refresh)
        self.sens.sliderReleased.connect(self.refresh)
        self.group.currentIndexChanged.connect(self._on_group_changed)
        self.entity.currentIndexChanged.connect(self.refresh)

    def _on_group_changed(self):
        self._load_entity_values()
        self.refresh()

    def on_dataset(self):
        self.col.load(self.ds, prefer=(self.ds.numeric_cols[0] if self.ds.numeric_cols else None))
        self.xcol.load(self.ds, prefer=self.ds.index_col)
        self._load_entities()
        self._clear_view()

    def _load_entities(self):
        """实体下拉：分组列 + 该列的取值。默认选中分组列（若数据集来自多文件目录）。"""
        self.group.blockSignals(True)
        self.group.clear()
        self.group.addItem("不按实体筛选")
        for c in self.ds.category_cols[:30]:
            if self.ds.info(c).distinct <= 2000:
                self.group.addItem(c, c)
        if self.ds.group_col and self.ds.group_col in self.ds.names:
            idx = self.group.findData(self.ds.group_col)
            if idx >= 0:
                self.group.setCurrentIndex(idx)
        self.group.blockSignals(False)
        self._load_entity_values()

    def _load_entity_values(self):
        self.entity.blockSignals(True)
        self.entity.clear()
        gname = self.group.currentData()
        if not gname:
            self.entity.addItem("全部行")
            self.entity.setEnabled(False)
        else:
            self.entity.setEnabled(True)
            self.entity.addItem("全部行（面板数据，趋势图会跨实体连线）")
            for v in sorted(self.ds.df[gname].dropna().astype(str).unique())[:2000]:
                self.entity.addItem(v)
        self.entity.blockSignals(False)

    def _view(self) -> dsio.Dataset:
        """按实体筛选后的数据集视图：保留原索引与列元信息，只做行过滤。"""
        gname = self.group.currentData()
        val = self.entity.currentText() if gname else ""
        if not gname or not val or val.startswith("全部行"):
            return self.ds
        mask = self.ds.df[gname].astype(str) == val
        sub = self.ds.df.loc[mask]
        if sub.empty:
            return self.ds
        return dsio.Dataset(
            df=sub,
            columns=self.ds.columns,
            source=f"{self.ds.source}｜{gname}={val}",
            warnings=list(self.ds.warnings),
            index_col=self.ds.index_col,
            group_col=gname,
        )

    def _clear_view(self):
        """换数据集时清掉旧图与旧表，避免与当前数据对不上。"""
        fill_table(self.stat_table, None)
        fill_table(self.out_table, None)
        self.trend_plot.clear()
        self.dist_plot.clear()

    def refresh(self):
        if not has_data(self, self.ds, "变化·范围·异常分析"):
            return
        col = self.col.currentText()
        if not need(self, bool(col), "请先在「变量」下拉里选择要分析的数值列。"):
            self._clear_view()
            return
        view = self._view()
        QApplication.setOverrideCursor(Qt.WaitCursor)
        self.begin_busy("正在计算异常值并绘图…")
        QApplication.processEvents()
        try:
            s = pd.to_numeric(view.df[col], errors="coerce")
            if s.dropna().empty:
                self.trend_plot.clear()
                self.dist_plot.clear()
                fill_table(self.stat_table, None)
                fill_table(self.out_table, None)
                self.explain.emit(f"<b>{col}</b> 没有有效数值，无法做描述统计与异常判定。")
                return
            res = st.detect_outliers(view, col, self.method.currentText(), self.sens.value() / 100)
            desc = st.describe(view, col)
            xname = self.xcol.currentText()
            is_time = bool(xname) and view.info(xname).kind == KIND_DATETIME
            x = view.df[xname] if xname else pd.Series(np.arange(len(s)), index=view.df.index)
            discrete = st.is_discrete(view.df[col])

            # 分步执行并记录失败：以前任何一步抛异常都会静默中断，
            # 结果就是"图画了、表是空的、结论还是上一页的"，用户完全看不出出错。
            failures: list[str] = []

            def step(name, fn):
                try:
                    fn()
                except Exception as e:
                    failures.append(f"{name}：{type(e).__name__}: {e}")

            step("统计摘要", lambda: fill_table(
                self.stat_table, pd.DataFrame(list(desc.items()), columns=["指标", "数值"])))
            if discrete:
                step("取值频数图", lambda: self.trend_plot.show_figure(plt_.plot_value_counts(s, col, res.bounds)))
                step("按行序图", lambda: self.dist_plot.show_figure(
                    plt_.plot_discrete_sequence(x, s, col, is_time, res.mask)))
                extra = (
                    f"<br>该列只有 {int(s.dropna().nunique())} 种整数取值，"
                    "所以用「取值频数 + 按行序跳动」展示；连续趋势与 ±2σ 带对离散列没有意义，异常判据仅作参考。"
                )
            else:
                band = st.rolling(view, col, self.win_spin.value(), x=x)
                step("趋势图", lambda: self.trend_plot.show_figure(
                    plt_.plot_trend(band["x"], band, col, is_time, res.mask, "变化情况")))
                step("分布图", lambda: self.dist_plot.show_figure(plt_.plot_distribution(s, col, res.bounds, desc)))
                extra = "<br>提示：明显偏态时优先用 IQR/MAD，3σ 会误判。"
            step("异常记录表", lambda: fill_table(self.out_table, st.outlier_table(view, col, res)))

            scope = f"（实体 {self.entity.currentText()}，{view.df.shape[0]:,} 行）" if view is not self.ds else ""
            self.explain.emit(
                f"<b>{col}</b>{scope} 用「{self.method.currentText()}」判出 <b>{res.count}</b> 个异常点（占 {res.ratio:.1%}），"
                f"判据区间 [{res.bounds[0]:.4g}, {res.bounds[1]:.4g}]。{res.detail}<br>"
                f"极差 {desc.get('极差', float('nan')):.4g}，中间 50% 落在 IQR [{desc.get('Q1', 0):.4g}, {desc.get('Q3', 0):.4g}]，"
                f"偏度 {desc.get('偏度', 0):.2f}（{'右偏' if desc.get('偏度', 0) > 0.5 else '左偏' if desc.get('偏度', 0) < -0.5 else '近似对称'}）。"
                + extra
                + ("".join(f"<br><span style='color:#b45309'>⚠ 该步未完成：{f}</span>" for f in failures) or
                   f"<br><span style='color:#047857'>✓ 本页 {res.count} 个异常点已全部列在下方表格中</span>"
                   if res.count else "<br><span style='color:#047857'>✓ 当前判据下没有异常点，因此下方表格为空是正常的</span>")
            )
        finally:
            self.end_busy()
            QApplication.restoreOverrideCursor()


# ================= 3. 对比分析 =================
class ComparatorTab(BaseTab):
    MODES = [("按类别分组对比", "group"), ("多列同时对比", "columns"), ("时间段对比（环比/同比）", "period")]

    def __init__(self, parent=None):
        super().__init__(parent)
        root = QVBoxLayout(self)
        root.setContentsMargins(16, 14, 16, 14)
        root.setSpacing(10)

        bar = QHBoxLayout()
        radios = []
        for text, key in self.MODES:
            rb = QRadioButton(text)
            rb.setProperty("mode", key)
            if key == "group":
                rb.setChecked(True)
            radios.append(rb)
            bar.addWidget(rb)
        self.run = QPushButton("对比")
        bar.addStretch(1)
        bar.addWidget(self.run)
        root.addLayout(bar)
        self.mode_group = QButtonGroup(self)
        for rb in radios:
            self.mode_group.addButton(rb)
        self.mode_group.buttonClicked.connect(self._switch)

        # 参数区
        self.ycol = ColumnCombo((KIND_NUMERIC,))
        self.bycol = ColumnCombo((KIND_CATEGORY, KIND_BOOLEAN))
        self.kind = QComboBox()
        self.kind.addItems(["箱线图", "小提琴图", "均值±标准差"])
        self.colsel = MultiColumnList((KIND_NUMERIC,))
        self.colsel.setFixedWidth(180)
        self.colsel.setFixedHeight(64)
        self.timecol = ColumnCombo((KIND_DATETIME,))
        self.freq = QComboBox()
        self.freq.addItems(["D 按日", "W 按周", "M 按月", "Q 按季"])
        self.periodmode = QComboBox()
        self.periodmode.addItems(["环比", "同比"])
        self.norm = QComboBox()
        self.norm.addItems(["min-max", "z-score"])

        self.g_group = QWidget()
        gl = QHBoxLayout(self.g_group)
        gl.setContentsMargins(0, 0, 0, 0)
        gl.addWidget(QLabel("指标"))
        gl.addWidget(self.ycol)
        gl.addWidget(QLabel("分组依据"))
        gl.addWidget(self.bycol)
        gl.addWidget(QLabel("图型"))
        gl.addWidget(self.kind)
        gl.addStretch(1)

        self.c_group = QWidget()
        cl = QHBoxLayout(self.c_group)
        cl.setContentsMargins(0, 0, 0, 0)
        cl.addWidget(QLabel("数值列（勾选多项）"))
        cl.addWidget(self.colsel)
        cl.addWidget(QLabel("归一化"))
        cl.addWidget(self.norm)
        cl.addWidget(QLabel("横轴"))
        self.xcol2 = ColumnCombo((KIND_DATETIME, KIND_NUMERIC))
        cl.addWidget(self.xcol2)
        cl.addStretch(1)

        self.p_group = QWidget()
        pl = QHBoxLayout(self.p_group)
        pl.setContentsMargins(0, 0, 0, 0)
        pl.addWidget(QLabel("指标"))
        self.ycol2 = ColumnCombo((KIND_NUMERIC,))
        pl.addWidget(self.ycol2)
        pl.addWidget(QLabel("时间列"))
        pl.addWidget(self.timecol)
        pl.addWidget(QLabel("聚合"))
        pl.addWidget(self.freq)
        pl.addWidget(QLabel("口径"))
        pl.addWidget(self.periodmode)
        pl.addStretch(1)

        root.addWidget(self.g_group)
        root.addWidget(self.c_group)
        root.addWidget(self.p_group)

        split = QSplitter(Qt.Horizontal)
        self.plot = PlotArea("对比图")
        right = QWidget()
        rl = QVBoxLayout(right)
        rl.setContentsMargins(0, 0, 0, 0)
        self.table = QTableWidget()
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.verticalHeader().hide()
        rl.addWidget(section("对比结果"))
        rl.addWidget(self.table, 1)
        self.test_lbl = HLabel("显著性检验结果将显示在这里。")
        rl.addWidget(self.test_lbl)
        # 图统一放右侧且占大头，结果表在左
        split.addWidget(right)
        split.addWidget(self.plot)
        split.setSizes([340, 760])
        root.addWidget(split, 1)

        self.run.clicked.connect(self.refresh)
        self._switch()

    def _mode(self) -> str:
        b = self.mode_group.checkedButton()
        return b.property("mode") if b else "group"

    def _switch(self):
        m = self._mode()
        self.g_group.setVisible(m == "group")
        self.c_group.setVisible(m == "columns")
        self.p_group.setVisible(m == "period")
        # 切模式时顺手重算，否则界面显示的是上一种模式的旧结果
        if self.ds is not None:
            self.refresh()

    def on_dataset(self):
        first_num = self.ds.numeric_cols[0] if self.ds.numeric_cols else None
        first_cat = self.ds.category_cols[0] if self.ds.category_cols else None
        first_dt = self.ds.datetime_cols[0] if self.ds.datetime_cols else None
        for c in (self.ycol, self.ycol2, self.xcol2):
            c.load(self.ds, prefer=first_dt if c is self.xcol2 else first_num)
        self.bycol.load(self.ds, prefer=first_cat)
        self.timecol.load(self.ds, prefer=first_dt)
        self.colsel.load(self.ds)
        # 默认勾选前 4 个数值列，避免进来是空的
        self.colsel.set_checked(self.ds.numeric_cols[:4])
        fill_table(self.table, None)
        self.plot.clear()
        self.test_lbl.setText("选择参数后点「对比」生成结果。")

    def _invalidate_view(self):
        """输入不全而拒绝执行时，把上一次的结果清掉。

        留着过期图更危险：用户会以为它反映的是刚改过的设置。
        """
        self.plot.clear()
        fill_table(self.table, None)
        self.test_lbl.setText("当前设置不完整，未生成新结果。")

    def refresh(self):
        if not has_data(self, self.ds, "对比分析"):
            return
        m = self._mode()
        if m == "group":
            col, by = self.ycol.currentText(), self.bycol.currentText()
            if not need(self, bool(col) and bool(by),
                        "分组对比需要同时选择「指标」（数值列）和「分组依据」（类别列）。"
                        + ("" if self.ds.category_cols else " 当前数据没有可用作分组的类别列。")):
                self._invalidate_view()
                return
            kind = {"箱线图": "box", "小提琴图": "violin", "均值±标准差": "bar"}[self.kind.currentText()]
            self.begin_busy("正在生成分组对比图…")
            try:
                self.plot.show_figure(plt_.plot_group_compare(self.ds.df, col, by, kind))
            finally:
                self.end_busy()
            tbl = st.group_compare(self.ds, col, by)
            fill_table(self.table, tbl)
            t = st.group_test(self.ds, col, by)
            if t.get("method") == "—":
                self.test_lbl.setText(f"<b>{t.get('reason','')}</b>")
            else:
                eff = t.get("effect") or {}
                eff_val = float(eff.get("value", float("nan")))
                eff_txt = f"　{eff['label']}={eff_val:.3f}" if eff and np.isfinite(eff_val) else ""
                ph = t.get("posthoc") or []
                if ph:
                    sig = [x for x in ph if x["significant"]]
                    if sig:
                        detail = "；".join(f"{x['pair']}（p校正={x['p_adj']:.3g}）" for x in sig[:4])
                        ph_txt = f"<br>事后两两比较（{ph[0]['method']}）显著：{detail}"
                    else:
                        ph_txt = f"<br>事后两两比较（{ph[0]['method']}）：两两之间均无显著差异"
                else:
                    ph_txt = ""
                self.test_lbl.setText(
                    f"<b>{t['method']}</b>　统计量={t['statistic']:.3f}，<b>p={t['p_value']:.4g}</b>"
                    f"{'　→ 差异显著' if t['significant'] else '　→ 差异不显著'}{eff_txt}<br>"
                    f"（正态假设{'满足' if t['normal_assumption'] else '不满足，已改用非参数检验'}）<br>{t['conclusion']}"
                    + ph_txt
                )
        elif m == "columns":
            cols = self.colsel.selected()
            if not need(self, len(cols) >= 2,
                        "多列对比至少勾选两列，当前只勾选了 "
                        f"{len(cols)} 列。"):
                self._invalidate_view()
                return
            xname = self.xcol2.currentText()
            x = self.ds.df[xname] if xname else None
            is_time = bool(xname) and self.ds.info(xname).kind == KIND_DATETIME
            self.begin_busy("正在生成多列对比图…")
            try:
                self.plot.show_figure(plt_.plot_column_compare(self.ds.df, cols, x, is_time, self.norm.currentText()))
            finally:
                self.end_busy()
            fill_table(self.table, st.correlation(self.ds, cols))
            self.test_lbl.setText(
                f"勾选 {len(cols)} 列：上图保留原始量级，中图用 {self.norm.currentText()} 归一化后比较形态；"
                "下图相关矩阵中 |r|>0.7 的列对值得进入回归建模。"
            )
        else:
            col, tc = self.ycol2.currentText(), self.timecol.currentText()
            if not need(self, bool(col) and bool(tc),
                        "时间段对比需要选择一列时间列和一列数值指标。"
                        + ("" if self.ds.datetime_cols else " 当前数据没有识别出时间列，"
                           "可在左侧变量树右键该列改为「时间」类型。")):
                self._invalidate_view()
                return
            freq = self.freq.currentText().split()[0]
            mode = self.periodmode.currentText()
            pc = st.period_compare(self.ds, col, tc, freq, mode)
            self.begin_busy("正在生成时段对比图…")
            try:
                self.plot.show_figure(plt_.plot_period_compare(pc, col, mode))
            finally:
                self.end_busy()
            # 期间列必须保留并放在第一列，否则表里看不出每一行对应哪个月/季
            period_txt = pd.to_datetime(pc["period"]).dt.strftime("%Y-%m-%d")
            tbl = pc.assign(期间=period_txt).drop(columns=["period"])
            fill_table(self.table, tbl[["期间"] + [c for c in tbl.columns if c != "期间"]].head(60))
            up = int((pc["变化率"] > 0).sum())
            self.test_lbl.setText(
                f"按 {self.freq.currentText()} 聚合后共 {len(pc)} 期，{up} 期上升、{len(pc)-up} 期下降；"
                f"平均{mode}变化率 {pc['变化率'].mean()*100:.2f}%。"
            )


# ================= 4. 回归建模 =================
class ModelerTab(BaseTab):
    """回归建模页。`searched` 在每次搜索完成后发出，供主窗口写分析日志。"""

    searched = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        root = QVBoxLayout(self)
        root.setContentsMargins(16, 14, 16, 14)
        root.setSpacing(10)

        bar = QHBoxLayout()
        bar.addWidget(QLabel("因变量 y"))
        self.y = ColumnCombo((KIND_NUMERIC,))
        bar.addWidget(self.y)
        bar.addWidget(QLabel("自变量池（下方勾选，含类别列）"))
        bar.addWidget(QLabel("R² 门槛"))
        self.minr2 = QDoubleSpinBox()
        self.minr2.setRange(0, 0.99)
        self.minr2.setSingleStep(0.05)
        self.minr2.setValue(0.05)
        bar.addWidget(self.minr2)
        bar.addWidget(QLabel("方程上限"))
        self.top = QSpinBox()
        self.top.setRange(3, 20)
        self.top.setValue(8)
        bar.addWidget(self.top)
        self.go = QPushButton("生成关系方程")
        self.go.setObjectName("Primary")
        bar.addStretch(1)
        self.progress = QProgressBar()
        self.progress.setRange(0, 0)
        self.progress.setFixedWidth(150)
        self.progress.setTextVisible(True)
        self.progress.setFormat("搜索中…")
        self.progress.setVisible(False)
        bar.addWidget(self.progress)
        bar.addWidget(self.go)
        root.addLayout(bar)

        split = QSplitter(Qt.Horizontal)

        # 第一栏：自变量池
        pool = Card("自变量池（可含类别列）")
        self.vars = MultiColumnList((KIND_NUMERIC, KIND_CATEGORY, KIND_BOOLEAN))
        self.sel_count = HLabel("已选 0 / 0 个变量")
        pool.add(self.sel_count)
        pool.add(self.vars)
        self.vars.changed.connect(self._update_sel_count)
        prow = QHBoxLayout()
        b1 = QPushButton("全选")
        b2 = QPushButton("清空")
        b1.clicked.connect(lambda: self.vars.set_all(True))
        b2.clicked.connect(lambda: self.vars.set_all(False))
        prow.addWidget(b1)
        prow.addWidget(b2)
        prow.addStretch(1)
        pool.addLayout(prow)
        pool.add(HLabel("类别列会自动做独热编码进入方程，系数读作「相对参照组的差异」。点击整行即可勾选/取消；后台搜索期间变量池会暂时锁定。"))

        # 第二栏：方程清单 + 相关性 / 逐步选择
        mid = QSplitter(Qt.Vertical)
        self.eq_table = QTableWidget()
        self.eq_table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.eq_table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.eq_table.setSelectionMode(QAbstractItemView.SingleSelection)
        self.eq_table.verticalHeader().hide()
        mid.addWidget(self.eq_table)

        sub = QTabWidget()
        self.corr_table = QTableWidget()
        self.corr_table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.corr_table.verticalHeader().hide()
        self.step_table = QTableWidget()
        self.step_table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.step_table.verticalHeader().hide()
        step_wrap = QWidget()
        sw = QVBoxLayout(step_wrap)
        sw.setContentsMargins(0, 0, 0, 0)
        sw.addWidget(self.step_table)
        self.step_note = HLabel("逐步选择按 BIC 决定是否引入新自变量；BIC 比 R² 更惩罚复杂度，能挡掉伪相关。")
        sw.addWidget(self.step_note)
        sub.addTab(self.corr_table, "单变量相关性")
        sub.addTab(step_wrap, "逐步回归")
        mid.addWidget(sub)
        mid.setSizes([300, 240])

        # 第三栏：图形 + 参数表
        right = QWidget()
        rl = QVBoxLayout(right)
        rl.setContentsMargins(0, 0, 0, 0)
        vrow = QHBoxLayout()
        vrow.addWidget(QLabel("纵轴"))
        self.view = QComboBox()
        self.view.addItems(["聚焦主分布（推荐）", "包含全部离群点", "对数轴"])
        self.view.setToolTip("幂函数/指数这类模型主分布窄、尾部离群大，线性轴会把曲线压扁；"
                             "聚焦模式按 P1–P99 定范围，超出的点标在边界上。")
        vrow.addWidget(self.view)
        vrow.addStretch(1)
        rl.addLayout(vrow)
        self.fit_plot = PlotArea("选中方程后显示散点 + 拟合曲线 + 置信带")
        self.val_plot = PlotArea("模型验证：残差图与拟合优度")
        sp2 = QSplitter(Qt.Vertical)
        sp2.addWidget(self.fit_plot)
        sp2.addWidget(self.val_plot)
        sp2.setSizes([260, 400])
        rl.addWidget(sp2, 1)
        self.param_table = QTableWidget()
        self.param_table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.param_table.verticalHeader().hide()
        rl.addWidget(section("参数显著性"))
        rl.addWidget(self.param_table)

        split.addWidget(pool)
        split.addWidget(mid)
        split.addWidget(right)
        split.setSizes([200, 380, 660])
        root.addWidget(split, 1)

        self.go.clicked.connect(self._start_search)
        self.eq_table.currentCellChanged.connect(self._show_model)
        self.view.currentIndexChanged.connect(self._rerender_view)
        self.results: list[mdl.ModelResult] = []
        self._worker: SearchWorker | None = None
        self._search_token = 0
        self.y.currentIndexChanged.connect(self._on_target_changed)

    def on_dataset(self):
        self._search_token += 1
        self._set_busy(False)
        self._clear_results()
        targets = [c for c in self.ds.numeric_cols] + [c for c in self.ds.binary_cols if c not in self.ds.numeric_cols]
        first = targets[0] if targets else None
        self.y.load_specific(self.ds, targets, prefer=first)
        self.vars.load(self.ds, exclude=first)
        self._auto_check(first)

    def _update_sel_count(self):
        total = len(self.vars._list.checkboxes())
        self.sel_count.setText(f"已选 {len(self.vars.selected())} / {total} 个变量")

    def _auto_check(self, y: str | None):
        """默认勾选与因变量相关度最高的几个数值列；算不出来就取前 4 个数值列。"""
        if not has_data(self, self.ds, "回归建模"):
            return
        if not need(self, bool(y), "请先选择因变量 y。"):
            return
        numeric = [c for c in self.ds.numeric_cols if c != y and c in self.ds.model_pool]
        names: list[str] = []
        try:
            cr = mdl.correlations_for(self.ds, y, numeric)
            if not cr.empty:
                names = cr["自变量"].head(4).tolist()
        except Exception:
            names = []
        if not names:
            names = numeric[:4]
        self.vars.set_checked(names)

    def _precheck(self, names: list[str]):
        self.vars.set_checked(names)

    def _clear_results(self):
        """清空上一组方程、参数表与图，避免它们挂在新因变量/新数据集下面。"""
        self.results = []
        for table in (self.eq_table, self.corr_table, self.step_table, self.param_table):
            fill_table(table, None)
        self.fit_plot.clear()
        self.val_plot.clear()

    def _on_target_changed(self):
        self._search_token += 1
        self.vars.load(self.ds, exclude=self.y.currentText())
        self._auto_check(self.y.currentText())
        self._clear_results()
        if self.ds is not None:
            self.explain.emit("因变量已切换。勾选自变量后点「生成关系方程」。")

    def refresh(self):
        """同步搜索：自检脚本、记事本式调用走这里，保证调用返回时结果已就绪。"""
        if not has_data(self, self.ds, "回归建模"):
            return
        y = self.y.currentText()
        xs = self.vars.selected()
        if not need(self, bool(y), "请先选择因变量 y。"):
            return
        if not need(self, len(xs) > 0,
                    "自变量一个都没勾选，无法建模。请在左下「自变量池」勾选至少一列，"
                    "或点「全选」。"):
            self._clear_results()
            return
        self._search_token += 1
        self.explain.emit("正在搜索候选方程…（变量多时约需几秒）")
        QApplication.setOverrideCursor(Qt.WaitCursor)
        QApplication.processEvents()
        try:
            keep, clones = mdl.drop_target_clones(self.ds, y, xs)
            results = mdl.search_equations(self.ds, y, xs, min_r2=self.minr2.value(), top=self.top.value())
            steps = mdl.forward_selection(self.ds, y, keep, max_vars=min(5, len(keep)))
            self._render(y, xs, keep, clones, results, steps)
        finally:
            QApplication.restoreOverrideCursor()

    def _start_search(self):
        """按钮入口：方程搜索放到后台线程，界面不再整段卡住。"""
        if not has_data(self, self.ds, "回归建模"):
            return
        if self._worker is not None and self._worker.isRunning():
            self.explain.emit("上一个搜索仍在进行，请稍候…")
            return
        y = self.y.currentText()
        xs = self.vars.selected()
        if not need(self, bool(y), "请先选择因变量 y，再生成关系方程。"):
            return
        if not need(self, len(xs) > 0,
                    "没有勾选任何自变量，无法建模。请在「自变量池」勾选至少一列，或点「全选」。"):
            self._clear_results()
            return
        self._search_token += 1
        self._clear_results()
        self.explain.emit("正在后台搜索候选方程…")
        self._set_busy(True)
        worker = SearchWorker(self.ds, y, xs, self.minr2.value(), self.top.value(), self._search_token)
        worker.stage.connect(self._on_search_stage)
        worker.done.connect(self._on_search_done)
        worker.failed.connect(self._on_search_failed)
        worker.finished.connect(self._on_worker_finished)
        self._worker = worker
        worker.start()

    def _set_busy(self, busy: bool):
        self.progress.setVisible(busy)
        self.go.setEnabled(not busy)
        self.y.setEnabled(not busy)
        self.vars.setEnabled(not busy)
        self.minr2.setEnabled(not busy)
        self.top.setEnabled(not busy)

    def _on_search_stage(self, text: str):
        self.progress.setFormat(text)
        self.explain.emit(f"⏳ {text}")

    def _on_search_done(self, payload):
        y, xs, keep, clones, results, steps, token = payload
        if token != self._search_token:
            return  # 数据或参数已经变了，丢弃过期结果
        self._render(y, xs, keep, clones, results, steps)

    def _on_search_failed(self, message: str):
        self._clear_results()
        self.explain.emit(f"<span style='color:#b91c1c'>搜索失败：{message}</span>")

    def _on_worker_finished(self):
        self._set_busy(False)
        worker = self._worker
        self._worker = None
        if worker is not None:
            worker.deleteLater()

    def shutdown(self):
        """窗口关闭时等后台线程结束，避免 QThread destroyed while running。"""
        worker = self._worker
        if worker is not None and worker.isRunning():
            worker.wait(10000)

    def _render(self, y, xs, keep, clones, results, steps):
        cr = mdl.correlations_for(self.ds, y, keep)
        fill_table(self.corr_table, cr)

        self.results = results
        rows = []
        for m in results:
            row = {"关系方程": m.equation, "模型族": m.name}
            row.update(dict(m.headline_metrics()))
            rows.append(row)
        fill_table(self.eq_table, pd.DataFrame(rows))
        if results:
            self.eq_table.setCurrentCell(0, 0)

        if steps:
            st_tbl = pd.DataFrame(
                {
                    "步": i + 1,
                    "变量集": ", ".join(s["vars"]),
                    "R²": s["r2"],
                    "调整R²": s["adj_r2"],
                    "BIC": s["bic"],
                }
                for i, s in enumerate(steps)
            )
            fill_table(self.step_table, st_tbl)
            binary_target = mdl.binary_target(self.ds, self.y.currentText()) is not None
            self.step_note.setText(
                ("本表是<b>线性概率模型（OLS）</b>的 BIC 逐步选择，只用来看变量引入的先后顺序。"
                 "因变量是二分类，最终建模请用上方的 Logistic 方程——OLS 的预测值可能落在 [0,1] 之外，"
                 "且这里的 BIC 与 Logistic 的 AIC 口径不同，不能横向比较。")
                if binary_target else
                "逐步选择按 BIC 决定是否引入新自变量；BIC 比 R² 更惩罚复杂度，能挡掉伪相关。"
            )
        else:
            fill_table(self.step_table, pd.DataFrame())

        best = results[0] if results else None
        is_logit = bool(best and best.kind == "logit")
        metric_txt = ""
        if best:
            pairs = "　".join(f"{k}={v}" for k, v in best.headline_metrics()[:4])
            metric_txt = f"<br>最优：<b>{best.equation}</b>（{pairs}）"
        self.explain.emit(
            f"因变量 <b>{y}</b> 判定为{'<b>二分类</b>，改用 Logistic 回归（极大似然 + Newton-Raphson）' if is_logit else '连续变量，使用最小二乘'}。<br>"
            f"自变量 {len(xs)} 个：单变量按模型族枚举，二元组合在与因变量关联最强的 "
            f"{min(len(keep), mdl.MAX_PAIR_VARS)} 个变量内搜索（避免组合爆炸），输出 {len(results)} 个候选方程。"
            + metric_txt
            + (
                "<br><span style='color:#b45309'>⚠ 已自动剔除与因变量几乎等价的列（重复标签/派生列，进模型会得到假完美结果）："
                + "、".join(clones[:5]) + "</span>"
                if clones else ""
            )
            + ("<br>排序依据交叉验证 AUC 与伪 R²；AIC/BIC 用于在拟合度与复杂度之间取舍。" if is_logit else
               "<br>排序综合原始尺度 R²、交叉验证 R²、残差正态性与参数个数；对数/幂模型已做 smearing 校正，R² 可与线性模型直接比较。")
        )
        self.searched.emit(f"y={y}，{len(results)} 个方程" + (f"，最优：{best.equation}" if best else ""))

    def _show_model(self, row, *_):
        if not self.results or row < 0 or row >= len(self.results):
            return
        m = self.results[row]
        frame = self.ds.df[[m.target] + list(m.predictors)].dropna()
        x_col = next((c for c in m.predictors if self.ds.info(c).is_numeric), m.predictors[0])
        self._last_model = m
        clip_note = ""
        self.begin_busy("正在绘制模型图…")
        try:
            if m.kind == "logit" and m.curve is None:
                self.fit_plot.show_figure(plt_.plot_odds(m))
            else:
                fig = plt_.plot_fit(m, frame, x_col, m.target, view=self._view_key())
                clip_note = getattr(fig, "clipped_note", "")
                self.fit_plot.show_figure(fig)
            self.val_plot.show_figure(
                plt_.plot_logit_validation(m) if m.kind == "logit" else plt_.plot_validation(m)
            )
        finally:
            self.end_busy()
        params = m.equation_frame()
        if m.kind == "logit" and not params.empty:
            # OR 用未四舍五入的原始系数算，避免 exp(四舍五入后系数) 的偏差
            odds = {c.term: float(np.exp(c.value)) for c in m.coef}
            params = params.assign(**{"优势比 OR": params["项"].map(odds)})
            params = params[["项", "系数", "标准误", "t 值", "p 值", "显著性", "优势比 OR"]].rename(
                columns={"t 值": "z 值"}
            )
        fill_table(self.param_table, params)
        d = m.diagnostics
        warn = []
        if m.kind == "logit":
            auc, cv = m.metrics.get("auc", np.nan), m.metrics.get("cv_auc", np.nan)
            if np.isfinite(cv) and np.isfinite(auc) and auc - cv > 0.03:
                warn.append(f"训练 AUC 比交叉验证 AUC 高 {auc-cv:.3f}，存在过拟合")
            if m.metrics.get("positive_rate", 0.5) < 0.02:
                warn.append("正例极少，准确率没有意义，请看 AUC/KS")
            self.explain.emit(
                f"<b>{m.equation}</b><br>{m.note + '<br>' if m.note else ''}"
                f"验证：LR 检验 χ²={m.metrics.get('lr_stat', float('nan')):.1f}（p={d.get('lr_p', float('nan')):.3g}），"
                f"伪R²={m.metrics.get('pseudo_r2', float('nan')):.3f}，"
                f"训练 AUC={auc:.3f}，交叉验证 AUC={cv:.3f}，KS={m.metrics.get('ks', float('nan')):.3f}，"
                f"准确率={m.metrics.get('accuracy', float('nan')):.1%}，Brier={m.metrics.get('brier', float('nan')):.4f}"
                + ("<br><span style='color:#b45309'>⚠ " + "；".join(warn) + "</span>" if warn
                   else "<br><span style='color:#047857'>✓ 训练与交叉验证表现接近，未见明显过拟合</span>")
            )
            return
        if np.isfinite(d.get("shapiro_p", np.nan)) and d["shapiro_p"] < 0.05:
            warn.append("残差偏离正态（Shapiro p<0.05），置信带与 p 值需谨慎解读")
        if np.isfinite(d.get("bp_p", np.nan)) and d["bp_p"] < 0.05:
            warn.append("存在异方差（Breusch-Pagan p<0.05），建议用稳健标准误或换模型族")
        dw = d.get("durbin_watson", np.nan)
        if np.isfinite(dw) and (dw < 1.5 or dw > 2.5):
            warn.append(f"Durbin-Watson={dw:.2f} 偏离 2，残差可能自相关（数据有顺序效应）")
        vif = d.get("vif")
        if vif and any(v > 10 for v in vif.values()):
            warn.append("存在多重共线性（VIF>10）")
        self.explain.emit(
            f"<b>{m.equation}</b><br>{m.note + '<br>' if m.note else ''}"
            f"验证：原始尺度 R²={m.metrics.get('r2_level', m.metrics['r2']):.3f}，调整R²={m.metrics['adj_r2']:.3f}，"
            f"5 折交叉验证 R²={m.metrics['cv_r2']:.3f}，"
            f"RMSE={m.metrics.get('rmse_level', m.metrics['rmse']):.4g}，"
            f"残差正态 Shapiro p={d.get('shapiro_p', float('nan')):.3g}，DW={dw:.2f}"
            + (f"<br>{clip_note}" if clip_note else "")
            + ("<br><span style='color:#b45309'>⚠ " + "；".join(warn) + "</span>" if warn else "<br><span style='color:#047857'>✓ 各项诊断未见明显问题</span>")
        )

    VIEW_KEYS = {"聚焦主分布（推荐）": "focus", "包含全部离群点": "full", "对数轴": "log"}

    def _view_key(self) -> str:
        return self.VIEW_KEYS.get(self.view.currentText(), "focus")

    def _rerender_view(self):
        row = self.eq_table.currentRow()
        if row >= 0:
            self._show_model(row)

"""页签⑤：货币时间价值。

对应《金融工程软件与应用》课件各节的 my* R 函数作业，把公式做成可输入、
可出图、可查表的界面组件，并直接读取当前数据集的价格列。
"""
from __future__ import annotations

import numpy as np
import pandas as pd
from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QComboBox,
    QDoubleSpinBox,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QSpinBox,
    QSplitter,
    QTableWidget,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from ..core import plots as plt_
from ..core import tvm
from ..core.io import KIND_CATEGORY, KIND_NUMERIC
from .tabs import fill_table
from .validate import has_data, need, popup
from .widgets import Card, ColumnCombo, HLabel, PlotArea

FREQS = [("按月 12", 12.0), ("按季 4", 4.0), ("按半年 2", 2.0), ("按年 1", 1.0),
         ("每2年 1/2", 0.5), ("每3年 1/3", 1 / 3), ("每5年 1/5", 0.2), ("连续复利", np.inf)]
REPAY = ["等额本息", "等额本金", "按期付息到期还本", "到期一次还本付息"]


def _dspin(value=0.0, lo=-1e12, hi=1e12, step=0.01, suffix="", decimals=4) -> QDoubleSpinBox:
    s = QDoubleSpinBox()
    s.setRange(lo, hi)
    s.setDecimals(decimals)
    s.setSingleStep(step)
    s.setValue(value)
    if suffix:
        s.setSuffix(suffix)
    return s


def _table(parent=None) -> QTableWidget:
    t = QTableWidget()
    t.setEditTriggers(QAbstractItemView.NoEditTriggers)
    t.verticalHeader().hide()
    return t


class TvmTab(QWidget):
    explain = Signal(str)
    busy = Signal(str)
    ready = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.ds = None
        root = QVBoxLayout(self)
        root.setContentsMargins(14, 12, 14, 12)
        sub = QTabWidget()
        self.sub = sub
        sub.addTab(self._build_compound(), "① 单利·复利·连续复利·EAR")
        sub.addTab(self._build_loan(), "② 贷款与还款计划")
        sub.addTab(self._build_cashflow(), "③ 债券·NPV·IRR·久期凸度")
        sub.addTab(self._build_returns(), "④ 资产收益率（接数据集）")
        root.addWidget(sub)

    def note(self, text: str):
        self.explain.emit(text)

    def _begin_busy(self, text: str):
        self.busy.emit(text)
        QApplication.processEvents()

    def _end_busy(self):
        self.ready.emit()

    # ---------- ① 复利与 EAR ----------
    def _build_compound(self) -> QWidget:
        w = QWidget()
        lay = QHBoxLayout(w)
        card = Card("参数")
        self.c_pv = _dspin(100, step=100, decimals=2)
        self.c_r = _dspin(10, step=0.5, suffix=" %")
        self.c_t = _dspin(5, step=1, suffix=" 年")
        self.c_m = QComboBox()
        for label, v in FREQS:
            self.c_m.addItem(label, v)
        card.add_row(QLabel("现值 PV"), self.c_pv)
        card.add_row(QLabel("名义年利率 R"), self.c_r)
        card.add_row(QLabel("年数 T"), self.c_t)
        card.add_row(QLabel("计息频数 m"), self.c_m)
        run = QPushButton("计算并画频数表")
        run.setObjectName("Primary")
        run.clicked.connect(self._run_compound)
        card.add(run)

        box = QGroupBox("有效年利率 EAR 换算")
        form = QFormLayout(box)
        self.e_r = _dspin(5, step=0.5, suffix=" %")
        self.e_m = QComboBox()
        for label, v in FREQS:
            self.e_m.addItem(label, v)
        form.addRow("名义利率 r", self.e_r)
        form.addRow("复利频数 m", self.e_m)
        btn = QPushButton("求 EAR")
        btn.clicked.connect(self._run_ear)
        form.addRow("", btn)
        self.e_out = HLabel("课件练习：半年复利 5% → EAR = 5.0625%")
        form.addRow(self.e_out)

        box2 = QGroupBox("课件比较题：5 年定期 vs 1 年定存滚存")
        f2 = QFormLayout(box2)
        self.b_short = _dspin(2.03, step=0.01, suffix=" %")
        self.b_years = QSpinBox()
        self.b_years.setRange(2, 10)
        self.b_years.setValue(5)
        f2.addRow("1 年定期利率", self.b_short)
        f2.addRow("定期年限", self.b_years)
        b2 = QPushButton("求不低于滚存所需的利率")
        b2.clicked.connect(self._run_breakeven)
        f2.addRow("", b2)
        self.b_out = HLabel("")
        f2.addRow(self.b_out)

        left = QVBoxLayout()
        left.addWidget(card)
        left.addWidget(box)
        left.addWidget(box2)
        left.addStretch(1)
        lay.addLayout(left, 1)

        right = QVBoxLayout()
        self.c_plot = PlotArea("频数—终值收敛图")
        self.c_table = _table()
        sp = QSplitter(Qt.Vertical)
        sp.addWidget(self.c_plot)
        sp.addWidget(self.c_table)
        sp.setSizes([320, 260])
        right.addWidget(sp)
        lay.addLayout(right, 2)
        return w

    def _run_compound(self):
        pv, r, t = self.c_pv.value(), self.c_r.value() / 100, self.c_t.value()
        m = float(self.c_m.currentData())
        tbl = tvm.convergence_table(pv, r, t)
        fv = (tvm.cc_fv(pv, r, t) if np.isinf(m) else tvm.ci_fv(pv, r, t, m))
        cc = tvm.cc_fv(pv, r, t)
        fill_table(self.c_table, tbl.assign(**{"终值 FV": tbl["终值 FV"].round(4)}))
        self._begin_busy("正在生成复利频数图…")
        try:
            self.c_plot.show_figure(plt_.plot_tvm_convergence(tbl, cc))
        finally:
            self._end_busy()
        self.note(
            f"PV={pv:g}，R={r:.2%}，T={t:g}：按所选频数 m={self.c_m.currentText()} 得 FV=<b>{fv:.4f}</b>，"
            f"连续复利极限 FV=<b>{cc:.4f}</b>。<br>课件结论：同一名义利率下频数越大终值越高，"
            f"连续复利是「不厌其烦复利」的最大收益，也是所有频数的上界。"
        )

    def _run_ear(self):
        r = self.e_r.value() / 100
        m = float(self.e_m.currentData())
        val = tvm.ear(r, m)
        self.e_out.setText(f"EAR = <b>{val*100:.6f}%</b>（名义 {r:.4%}，m={self.e_m.currentText()}）")
        self.note(f"有效年利率把不同复利频数的工具放到同一把尺子上：R=(1+r/m)^m−1 = {val:.6f}。"
                  f"若 m→∞ 则 R=e^r−1={np.exp(r)-1:.6f}。")

    def _run_breakeven(self):
        rs = self.b_short.value() / 100
        T = self.b_years.value()
        need = tvm.break_even_term_rate(rs, T)
        self.b_out.setText(f"{T} 年定期利率需 ≥ <b>{need*100:.4f}%</b> 才不输给 {T} 年 1 年定存滚存")
        self.note(
            f"口径：(1+r_long·T)^(1/T) = (1+r_short) → r_long = [(1+{rs:.4%})^{T}−1]/{T} = {need:.6f}。"
            f"这正是课件「一切差异来自周期」的具体体现——单利与复利必须换算成同一 EAR 才能比较。"
        )

    # ---------- ② 贷款 ----------
    def _build_loan(self) -> QWidget:
        w = QWidget()
        lay = QHBoxLayout(w)
        card = Card("贷款参数")
        self.l_b = _dspin(1_000_000, step=10000, decimals=0)
        self.l_r = _dspin(4.9, step=0.1, suffix=" %")
        self.l_n = QSpinBox()
        self.l_n.setRange(1, 600)
        self.l_n.setValue(360)
        self.l_n.setSuffix(" 期(月)")
        self.l_mode = QComboBox()
        self.l_mode.addItems(REPAY)
        self.l_extra_k = QSpinBox()
        self.l_extra_k.setRange(0, 600)
        self.l_extra_k.setValue(0)
        self.l_extra_k.setSpecialValueText("不提前还款")
        self.l_extra_v = _dspin(200000, step=10000, decimals=0)
        self.l_repricing = QDoubleSpinBox()
        self.l_repricing.setRange(0, 30)
        self.l_repricing.setValue(0)
        self.l_repricing.setSuffix(" %")
        self.l_repricing.setSpecialValueText("不重定价")
        card.add_row(QLabel("本金 B"), self.l_b)
        card.add_row(QLabel("年利率 R"), self.l_r)
        card.add_row(QLabel("期数 n"), self.l_n)
        card.add_row(QLabel("还款方式"), self.l_mode)
        card.add_row(QLabel("第几期提前还款"), self.l_extra_k)
        card.add_row(QLabel("提前还款额"), self.l_extra_v)
        card.add_row(QLabel("第 2 年起重定价利率"), self.l_repricing)
        run = QPushButton("生成还款计划")
        run.setObjectName("Primary")
        run.clicked.connect(self._run_loan)
        card.add(run)
        card.add(HLabel("课件口径：提前还款冲减本金、月还款额不变（于是期数缩短）；"
                        "LPR 浮动利率在每个自然年首个交易日重定价。"))
        lay.addWidget(card, 1)
        self.l_mode.currentTextChanged.connect(self._sync_loan_inputs)
        self._sync_loan_inputs()

        right = QVBoxLayout()
        self.l_plot = PlotArea("还款计划图")
        self.l_table = _table()
        sp = QSplitter(Qt.Vertical)
        sp.addWidget(self.l_plot)
        sp.addWidget(self.l_table)
        sp.setSizes([340, 260])
        right.addWidget(sp)
        lay.addLayout(right, 2)
        return w

    def _sync_loan_inputs(self):
        """提前还款与重定价只对等额本息生效，其他方式置灰，避免"填了不生效"。"""
        annuity = self.l_mode.currentText() == "等额本息"
        for w in (self.l_extra_k, self.l_extra_v, self.l_repricing):
            w.setEnabled(annuity)

    def _invalidate(self, which: str) -> None:
        """拒绝执行时清掉对应面板的过期结果，避免旧图被当成新设置的结果。"""
        areas = {"loan": (self.l_plot, self.l_table),
                 "cf": (self.cf_plot1, self.cf_table),
                 "returns": (self.p_plot, self.p_table)}
        plot, table = areas.get(which, (None, None))
        if plot is not None:
            plot.clear()
            fill_table(table, None)

    def _run_loan(self):
        B = self.l_b.value()
        r = self.l_r.value() / 100
        n = self.l_n.value()
        mode = self.l_mode.currentText()
        if not need(self, B > 0, "贷款本金必须大于 0，当前填的是 " + f"{B:,.2f}。"):
            self._invalidate("loan")
            return
        if not need(self, n >= 2, "期数至少为 2 才能生成还款计划，当前填的是 " + f"{n}。"):
            self._invalidate("loan")
            return
        if not need(self, r > -1, "年利率不能低于 −100%，当前填的是 " + f"{r:.2%}。"):
            return
        kw = {}
        k = self.l_extra_k.value()
        if k > 0 and mode == "等额本息":
            kw["extra"] = {k: self.l_extra_v.value()}
        if self.l_repricing.value() > 0 and mode == "等额本息":
            kw["rate_by_year"] = {2: self.l_repricing.value() / 100}
        try:
            rep = tvm.loan_report(B, r, n, mode, **kw)
        except Exception as e:
            popup(self, "计算失败", f"{mode} 计划生成失败：{e}")
            return
        sc = rep["schedule"]
        fill_table(self.l_table, sc.round(2))
        self._begin_busy("正在生成还款计划图…")
        try:
            self.l_plot.show_figure(
                plt_.plot_loan_schedule(sc, f"{mode}：{B:,.0f} 元 / {r:.2%} / {n} 期")
            )
        finally:
            self._end_busy()
        extra = ""
        if "月供" in rep and rep["月供"]:
            extra = f"月供恒为 <b>{rep['月供']:,.2f}</b> 元，"
        if "首月月供" in rep:
            extra = f"首月 {rep['首月月供']:,.2f} 元递减到末月 {rep['末月月供']:,.2f} 元，"
        self.note(
            f"{mode}：总还款 {rep['总还款']:,.2f} 元，其中利息 <b>{rep['总利息']:,.2f}</b> 元；{extra}"
            f"实际期数 {len(sc)} 期。<br>判断题辨析：「前期都在给银行交利息所以不划算」不成立——"
            f"利息是按占用本金的多少与时间计的，前期本金占用大所以利息多，与是否划算无关；"
            f"真正要比的是同一贴现率下的现值。"
        )

    # ---------- ③ 现金流 / NPV / IRR / 久期 ----------
    def _build_cashflow(self) -> QWidget:
        w = QWidget()
        lay = QHBoxLayout(w)
        card = Card("现金流与贴现")
        self.cf_input = QLineEdit("-1000, 500, 500, 500")
        self.cf_rate = _dspin(10, step=0.5, suffix=" %")
        self.cf_m = QComboBox()
        for label, v in FREQS[:6]:
            self.cf_m.addItem(label, v)
        self.cf_m.setCurrentText("按年 1")
        self.cf_face = _dspin(1000, step=100, decimals=2)
        self.cf_coupon = _dspin(100, step=10, decimals=2)
        self.cf_years = QSpinBox()
        self.cf_years.setRange(1, 50)
        self.cf_years.setValue(5)
        self.cf_last_buyer = QComboBox()
        self.cf_last_buyer.addItems(["末期票息归买方", "末期票息归卖方"])
        run = QPushButton("NPV / IRR / 久期凸度")
        run.setObjectName("Primary")
        run.clicked.connect(self._run_cf)
        bond = QPushButton("按债券参数生成现金流")
        bond.clicked.connect(self._build_bond_cf)
        card.add_row(QLabel("现金流（逗号分隔）"), self.cf_input)
        card.add_row(QLabel("贴现率 R"), self.cf_rate)
        card.add_row(QLabel("每年计息次数 m"), self.cf_m)
        card.add(HLabel("口径：第 i 期发生在 i/m 年后，用期利率 R/m 贴现，即 Σ CF_i/(1+R/m)^i。"))
        card.add_row(QLabel("面值"), self.cf_face)
        card.add_row(QLabel("每期票息"), self.cf_coupon)
        card.add_row(QLabel("期限(年)"), self.cf_years)
        card.add_row(QLabel("转让时末期票息归属"), self.cf_last_buyer)
        card.add(run)
        card.add(bond)
        card.add(HLabel("现金流第 0 期是投资（通常为负），不参与贴现；"
                        "课件里 R 向量下标从 1 开始，本界面用标量贴现率，等价于逐期同利率。"))
        lay.addWidget(card, 1)

        right = QVBoxLayout()
        self.cf_plot1 = PlotArea("NPV—贴现率曲线")
        self.cf_plot2 = PlotArea("现金流现值与久期")
        sp = QSplitter(Qt.Vertical)
        sp.addWidget(self.cf_plot1)
        sp.addWidget(self.cf_plot2)
        sp.setSizes([280, 280])
        right.addWidget(sp, 1)
        self.cf_table = _table()
        right.addWidget(QLabel("现值权重表（久期计算基础）"))
        right.addWidget(self.cf_table, 1)
        lay.addLayout(right, 2)
        return w

    def _build_bond_cf(self):
        face = self.cf_face.value()
        pay = self.cf_coupon.value()
        n = self.cf_years.value()
        cfs = [0.0] + [pay] * (n - 1) + [pay + face]
        self.cf_input.setText(", ".join(f"{v:g}" for v in cfs))

    def _run_cf(self):
        try:
            cf = [float(x) for x in self.cf_input.text().replace("，", ",").split(",") if x.strip()]
        except ValueError:
            need(self, False, "现金流必须是逗号分隔的数字，例如：-1000, 500, 500, 500。")
            self._invalidate("cf")
            return
        if not need(self, len(cf) >= 2, "至少要两期现金流：第 0 期（投资，通常为负）加至少一期收益。"):
            self._invalidate("cf")
            return
        r = self.cf_rate.value() / 100
        m = float(self.cf_m.currentData())
        val = tvm.npv(cf, r, m)
        ir = tvm.irr(cf, m)
        all_ir = tvm.all_irrs(cf, m)
        tail = list(cf[1:])
        # 连续复利在久期/凸度公式里没有对应口径，按年计息（m=1）处理
        periods = m if np.isfinite(m) else 1.0
        weights = tvm.pv_weights(tail, r, periods)
        dur = tvm.macaulay_duration(tail, r, periods)
        mod = tvm.modified_duration(tail, r, periods)
        cvx = tvm.convexity(tail, r, periods)
        est = tvm.price_change_estimate(tail, r, 0.01, periods)
        fill_table(self.cf_table, weights.round(6))
        self._begin_busy("正在生成 NPV 与久期图…")
        try:
            self.cf_plot1.show_figure(plt_.plot_npv_curve(cf, -0.5, 1.5, ir))
            self.cf_plot2.show_figure(plt_.plot_duration_profile(weights, dur, mod))
        finally:
            self._end_busy()
        sc_count = tvm.sign_changes(cf)
        self.note(
            f"NPV@{r:.2%} = <b>{val:,.4f}</b>；IRR = "
            + (f"<b>{ir:.4%}</b>" if ir is not None else "<span style='color:#b45309'>无实根</span>")
            + (f"（数值求根得到 {len(all_ir)} 个：{', '.join(f'{x:.2%}' for x in all_ir)}）" if all_ir else "")
            + f"。<br>麦考利久期 <b>{dur:.4f}</b> 年，修正久期 {mod:.4f}，凸度 {cvx:.4f}；"
              f"利率 +1% 时按久期+凸度估计价格变动 {est['久期+凸度估计']:.4%}，精确重算 {est['精确变化']:.4%}，"
              f"误差 {est['估计误差']:.2e}——凸度项补掉了线性近似的偏差。"
              + (f"<br><span style='color:#b45309'>⚠ 现金流符号变化 {sc_count} 次，按笛卡尔符号法则最多有 {sc_count} 个 IRR；"
                 f"此时 IRR 判据失效（会出现「贴现率越高越划算」的反常区间），应回到 NPV 判据。</span>"
                 if sc_count >= 2 else "")
        )

    # ---------- ④ 资产收益率 ----------
    def _build_returns(self) -> QWidget:
        w = QWidget()
        lay = QHBoxLayout(w)
        card = Card("从当前数据集取价格列")
        self.p_col = ColumnCombo((KIND_NUMERIC,))
        self.p_group = ColumnCombo((KIND_CATEGORY,))
        self.p_entity = QComboBox()
        self.p_entity.setMinimumWidth(140)
        self.p_entity.setEnabled(False)
        self.p_ppy = QSpinBox()
        self.p_ppy.setRange(1, 5000)
        self.p_ppy.setValue(252)
        self.p_ppy.setSuffix(" 期/年")
        card.add_row(QLabel("价格列"), self.p_col)
        card.add_row(QLabel("分组列（多实体时）"), self.p_group)
        card.add_row(QLabel("实体"), self.p_entity)
        card.add_row(QLabel("每年期数"), self.p_ppy)
        run = QPushButton("计算收益率")
        run.setObjectName("Primary")
        run.clicked.connect(self._run_returns)
        card.add(run)
        card.add(HLabel("课件页 139–152 的数据练习是中兴通讯月收盘价；这里直接用你加载的数据集价格列，"
                        "同一套公式对任何时间序列都成立。多只股票时先选分组列，再选具体实体，"
                        "否则会把不同实体的价格首尾相接算成一条假序列。"))
        lay.addWidget(card, 1)

        right = QVBoxLayout()
        self.p_plot = PlotArea("价格与收益率图")
        self.p_table = _table()
        sp = QSplitter(Qt.Vertical)
        sp.addWidget(self.p_plot)
        sp.addWidget(self.p_table)
        sp.setSizes([380, 240])
        right.addWidget(sp)
        lay.addLayout(right, 2)
        self.p_group.currentIndexChanged.connect(self._reload_entities)
        return w

    def set_dataset(self, ds):
        self.ds = ds
        first = ds.numeric_cols[0] if ds.numeric_cols else None
        self.p_col.load(ds, prefer=first)
        self.p_group.load(ds, prefer=ds.group_col)
        self._reload_entities()

    def _reload_entities(self):
        """分组列变化时刷新实体清单，避免"总是悄悄取第一只股票"。"""
        self.p_entity.clear()
        col = self.p_group.currentText() if self.ds is not None else ""
        if not col or col not in self.ds.df.columns:
            self.p_entity.setEnabled(False)
            return
        values = sorted({str(v) for v in self.ds.df[col].dropna().unique()})
        self.p_entity.addItems(values[:500])
        self.p_entity.setEnabled(bool(values))

    def _run_returns(self):
        if not has_data(self, self.ds, "资产收益率计算"):
            return
        col = self.p_col.currentText()
        if not need(self, bool(col), "请先选择一列价格（数值列）。"):
            return
        gname = self.p_group.currentText()
        entity = self.p_entity.currentText() if gname else ""
        df = self.ds.df
        if gname and entity:
            df = df[df[gname].astype(str) == entity]
        elif gname:
            need(self, False, f"分组列「{gname}」没有可用取值，无法按实体计算收益率。"
                              "可把分组改回「不分组」再试。")
            return
        # 收益率必须按时间顺序算；合并后的面板若不排序，滞后会跨行乱序
        if self.ds.index_col and self.ds.index_col in df.columns:
            df = df.sort_values(self.ds.index_col)
        # 收益率要对价格取对数，0 或负数（如涨跌幅、成交额）算不出有意义的对数收益
        prices = pd.to_numeric(df[col], errors="coerce").dropna()
        if prices.empty or (prices <= 0).any():
            self.p_plot.clear()
            fill_table(self.p_table, None)
            need(self, False, f"列「{col}」含有 0 或负数，不能当作价格取对数。"
                              "请换一列价格（如收盘价(元)），或先按条件筛选去掉非正值。")
            self._invalidate("returns")
            return
        ppy = float(self.p_ppy.value())
        rep = tvm.returns_report(df, col, periods_per_year=ppy)
        if not need(self, bool(rep), f"列「{col}」有效数值少于 3 个，算不出收益率。"):
            self._invalidate("returns")
            return
        scope = f"实体「{entity}」" if entity else "整表"
        self._begin_busy("正在生成收益率图…")
        try:
            self.p_plot.show_figure(plt_.plot_returns(rep["价格"], rep["简单收益率"], rep["对数收益率"]))
        finally:
            self._end_busy()
        tbl = pd.DataFrame({
            "指标": ["区间简单收益", "对数收益之和", "由对数还原的简单收益", "可加性误差",
                    "年化对数收益", "年化简单收益", "年化波动率"],
            "数值": [rep["多期简单收益"], rep["多期对数收益之和"], rep["由对数还原的简单收益"], rep["可加性误差"],
                     rep["年化"]["年化对数收益"], rep["年化"]["年化简单收益"], rep["年化"]["年化波动率"]],
        })
        fill_table(self.p_table, tbl.assign(数值=tbl["数值"].round(6)))
        self.note(
            f"价格列 <b>{col}</b>（{scope}，{len(rep['价格'])} 个点，按每年 {ppy:g} 期年化）："
            f"区间简单收益 {rep['多期简单收益']:.4%}，"
            f"对数收益之和 {rep['多期对数收益之和']:.6f}，还原回简单收益 {rep['由对数还原的简单收益']:.4%}，"
            f"两者误差 <b>{rep['可加性误差']:.2e}</b>。<br>"
            f"这就是课件里「对数收益率多期可相加」的实证：因为 e^r = FV/PV，逐期取对数后连乘变累加；"
            f"而简单收益率只能 Π(1+R)−1，把各期简单收益直接相加会得到错误结果。"
            f"年化对数收益 {rep['年化']['年化对数收益']:.4f}，年化波动 {rep['年化']['年化波动率']:.4f}。"
        )

"""页签⑤「货币时间价值」的界面自检。python3 tests/smoke_tvm_ui.py"""
from __future__ import annotations

import os
import sys

import _support  # noqa: F401,E402  Windows 控制台切 UTF-8，避免打印 ✓ 等符号时崩溃

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("MPLBACKEND", "agg")
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import traceback  # noqa: E402

from PySide6.QtWidgets import QApplication  # noqa: E402

from app.ui.shell import MainWindow  # noqa: E402

SHOTS = os.path.join(ROOT, "artifacts", "shots_tvm")
CREDIT = os.path.join(ROOT, "data", "samples", "信用卡数据集.csv")
ASHARE = os.path.join(ROOT, "data", "samples", "上证A股")
problems: list[str] = []


def hook(kind, value, tb):
    problems.append("未捕获异常：" + "".join(traceback.format_exception(kind, value, tb))[-260:])


sys.excepthook = hook


def main() -> int:
    os.makedirs(SHOTS, exist_ok=True)
    app = QApplication(sys.argv)
    win = MainWindow()
    win.resize(1500, 900)
    win.load_path(ASHARE)
    app.processEvents()
    t = win.tvm
    win.tabs.setCurrentIndex(4)

    # ① 复利与频数
    t.sub.setCurrentIndex(0)
    t.c_pv.setValue(100)
    t.c_r.setValue(10)
    t.c_t.setValue(5)
    t._run_compound()
    app.processEvents()
    if t.c_table.rowCount() != 8:
        problems.append(f"频数表行数 {t.c_table.rowCount()}，应为 8（7 种频数 + 连续复利）")
    win.grab().save(os.path.join(SHOTS, "01_compound.png"))

    t.e_r.setValue(5)
    t.e_m.setCurrentIndex(0)  # 按月
    t._run_ear()
    t.e_m.setCurrentIndex(2)  # 按半年
    t._run_ear()
    ear_text = t.e_out.text()
    if "5.0625" not in ear_text:
        problems.append(f"半年复利 5% 的 EAR 应为 5.0625%，界面显示：{ear_text}")
    t._run_breakeven()
    app.processEvents()
    if "%" not in t.b_out.text():
        problems.append("比较题未给出结果")

    # ② 贷款
    t.sub.setCurrentIndex(1)
    t.l_b.setValue(1_000_000)
    t.l_r.setValue(4.9)
    t.l_n.setValue(360)
    t.l_mode.setCurrentText("等额本息")
    t._run_loan()
    app.processEvents()
    if t.l_table.rowCount() != 360:
        problems.append(f"等额本息计划表 {t.l_table.rowCount()} 行，应为 360")
    win.grab().save(os.path.join(SHOTS, "02_loan_annuity.png"))
    t.l_extra_k.setValue(12)
    t._run_loan()
    app.processEvents()
    if t.l_table.rowCount() >= 360:
        problems.append("提前还款后期数应缩短")
    win.grab().save(os.path.join(SHOTS, "03_loan_prepay.png"))
    for mode in ["等额本金", "按期付息到期还本", "到期一次还本付息"]:
        t.l_mode.setCurrentText(mode)
        t._run_loan()
        app.processEvents()
        if t.l_table.rowCount() == 0:
            problems.append(f"{mode} 未生成计划表")

    # ③ NPV / IRR / 久期
    t.sub.setCurrentIndex(2)
    t.cf_input.setText("-1000, 500, 500, 500")
    t.cf_rate.setValue(10)
    t._run_cf()
    app.processEvents()
    if t.cf_table.rowCount() != 3:
        problems.append(f"现值权重表 {t.cf_table.rowCount()} 行，应为 3")
    text = win.explain_view.toPlainText()
    if "IRR" not in text:
        problems.append("说明面板未给出 IRR")
    win.grab().save(os.path.join(SHOTS, "04_npv_duration.png"))
    t._build_bond_cf()
    t._run_cf()
    app.processEvents()
    if t.cf_table.rowCount() != 5:
        problems.append(f"债券现金流权重表 {t.cf_table.rowCount()} 行，应为 5")
    win.grab().save(os.path.join(SHOTS, "05_bond.png"))
    # 多次变号 → 多个 IRR 的提示
    t.cf_input.setText("-100, 230, -132")
    t._run_cf()
    app.processEvents()
    if "符号变化" not in win.explain_view.toPlainText():
        problems.append("现金流多次变号时未提示 IRR 判据失效")

    # ④ 资产收益率（真实数据）
    t.sub.setCurrentIndex(3)
    t.p_col.setCurrentText("收盘价(元)")
    t.p_group.setCurrentText("数据来源")
    t._run_returns()
    app.processEvents()
    if t.p_table.rowCount() == 0:
        problems.append("收益率指标表为空")
    rep_text = win.explain_view.toPlainText()
    if "对数收益" not in rep_text:
        problems.append("未展示对数收益可加性检验")
    if t.p_entity.count() < 2:
        problems.append(f"分组后实体下拉框只有 {t.p_entity.count()} 个条目，应能切换个股")
    else:
        first = t.p_entity.currentText()
        t.p_entity.setCurrentIndex(1)
        t._run_returns()
        app.processEvents()
        if t.p_entity.currentText() == first:
            problems.append("实体切换未生效")
    # 「每年期数」必须真的参与年化，否则输入框形同虚设
    if t.p_entity.count() > 1:
        t.p_entity.setCurrentIndex(0)
    t.p_ppy.setValue(252)
    t._run_returns()
    app.processEvents()
    vol_252 = float(t.p_table.item(6, 1).text().replace(",", ""))
    t.p_ppy.setValue(12)
    t._run_returns()
    app.processEvents()
    vol_12 = float(t.p_table.item(6, 1).text().replace(",", ""))
    expected_ratio = (12 / 252) ** 0.5  # 年化波动 = 周期波动 × √(每年期数)
    if vol_252 <= 0 or abs(vol_12 / vol_252 - expected_ratio) > 0.01:
        problems.append(f"每年期数未生效：252 期年化波动 {vol_252}，12 期 {vol_12}")
    win.grab().save(os.path.join(SHOTS, "06_returns.png"))
    # 换一份没有分组列的数据，确保不会崩
    win.load_path(CREDIT)
    app.processEvents()
    t.sub.setCurrentIndex(3)
    t._run_returns()
    app.processEvents()
    if t.p_table.rowCount() == 0:
        print("  （提示：信用卡数据无时间维度，收益率表为空属预期）")

    win.export_charts()
    print("截图目录：", SHOTS)
    print("问题：", problems or "无")
    return 1 if problems else 0


if __name__ == "__main__":
    raise SystemExit(main())

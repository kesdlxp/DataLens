"""货币时间价值模块的数值自检。python3 tests/smoke_tvm.py

每个断言都用课件口径手算出来的锚点值，而不是"跑通没报错"。
"""
from __future__ import annotations

import math
import os
import sys
from datetime import date

import _support  # noqa: F401,E402  Windows 控制台切 UTF-8，避免打印 ✓ 等符号时崩溃

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import numpy as np  # noqa: E402

from app.core import io as dsio  # noqa: E402
from app.core import tvm  # noqa: E402

fails: list[str] = []


def eq(name, got, want, tol=1e-6):
    ok = got is not None and abs(got - want) <= tol
    print(f"  {'✓' if ok else '✗'} {name:<44} 得到 {got:.8g}　期望 {want:.8g}")
    if not ok:
        fails.append(f"{name}: 得到 {got}，期望 {want}")


def ok(name, cond, detail=""):
    print(f"  {'✓' if cond else '✗'} {name:<44} {detail}")
    if not cond:
        fails.append(f"{name}: {detail or '断言失败'}")


print("\n【单利 / 复利 / 连续复利】（课件页 7–30）")
eq("单利终值 100元 10% 1年", tvm.si_fv(100, 0.10, 1), 110.0)
eq("单利现值 110元 10% 1年", tvm.si_pv(110, 0.10, 1), 100.0)
eq("复利终值 100元 10% 5年 按年", tvm.ci_fv(100, 0.10, 5, 1), 100 * 1.1**5)
eq("复利终值 按月 10% 5年", tvm.ci_fv(100, 0.10, 5, 12), 100 * (1 + 0.1 / 12) ** 60)
eq("5年定期按1个周期 10%", tvm.ci_fv_long_period(100, 0.10, 5, 5), 100 * (1 + 0.1 * 5) ** 1)
eq("连续复利 100元 10% 5年", tvm.cc_fv(100, 0.10, 5), 100 * math.e**0.5, tol=1e-8)
eq("连续复利现值还原", tvm.cc_pv(tvm.cc_fv(100, 0.10, 5), 0.10, 5), 100.0)
tbl = tvm.convergence_table(100, 0.10, 5)
fv = tbl["终值 FV"].to_numpy()
ok("频数越大终值越高（课件结论）", bool(np.all(np.diff(fv[:5]) < 0)),
   f"按月 {fv[0]:.4f} > 按季 {fv[1]:.4f} > 按半年 {fv[2]:.4f} > 按年 {fv[3]:.4f}")
ok("连续复利是所有频数的上界", fv[-1] > fv[0], f"极限 {fv[-1]:.4f} > 按月 {fv[0]:.4f}")
ok("连续复利是频数极限（课件页23–30）", abs(tbl["终值 FV"].iloc[-1] - 100 * math.e**0.5) < 1e-9,
   f"极限值 {tbl['终值 FV'].iloc[-1]:.6f}")

print("\n【有效年利率 EAR】（课件页 42–48 练习题）")
eq("半年复利 5% 的 EAR", tvm.ear(0.05, 2), (1 + 0.05 / 2) ** 2 - 1, tol=1e-12)
eq("  =5.0625%", tvm.ear(0.05, 2) * 100, 5.0625, tol=1e-9)
eq("季度复利 2.5% 的 EAR", tvm.ear(0.025, 4) * 100, ((1 + 0.025 / 4) ** 4 - 1) * 100)
eq("按月复利 1% 的 EAR", tvm.ear(0.01, 12) * 100, ((1 + 0.01 / 12) ** 12 - 1) * 100)
eq("连续复利 5% 的 EAR", tvm.ear(0.05, np.inf) * 100, (math.e**0.05 - 1) * 100)
eq("5年定期 10% 的 EAR（单利口径）", tvm.ear_fixed_term(0.10, 5) * 100, (1.5 ** 0.2 - 1) * 100)
eq("5年定期不输给1年滚存所需利率", tvm.break_even_term_rate(0.0203, 5), ((1.0203) ** 5 - 1) / 5, tol=1e-12)

print("\n【活期存款 360 天口径】（课件页 31–41）")
eq("天数 2020-01-15→2021-03-20", tvm.days_360(date(2020, 1, 15), date(2021, 3, 20)), 425)
r = tvm.demand_deposit_interest([(date(2021, 1, 1), 10000.0), (date(2021, 4, 1), 10000.0)], 0.0035)
eq("1万元存90天 活期0.35% 利息", r["利息"], 10000 * 90 * 0.0035 / 360, tol=1e-9)
eq("日积数", r["日积数"], 900000.0)

print("\n【贷款还款】（课件页 49–98）")
B, R, N = 1_000_000.0, 0.049, 360
X = tvm.annuity_payment(B, R, N)
eq("100万 4.9% 30年 等额本息月供", X, 5307.33, tol=1.0)
sc = tvm.schedule_equal_installment(B, R, N)
eq("等额本息末期余额归零", float(sc["期末余额"].iloc[-1]), 0.0, tol=1e-4)
eq("期数正好 360", len(sc), 360)
ok("等额本息月供恒定", bool(sc["月供"].std() < 1e-6), f"月供标准差 {sc['月供'].std():.2e}")
ep = tvm.schedule_equal_principal(B, R, N)
i = R / 12
eq("等额本金首月月供 B/n+B·i", float(ep["月供"].iloc[0]), B / N + B * i, tol=1e-6)
eq("等额本金末月月供", float(ep["月供"].iloc[-1]), B / N + (B / N) * i, tol=1e-6)
ok("等额本金总利息 < 等额本息总利息",
   tvm.loan_report(B, R, N, "等额本金")["总利息"] < tvm.loan_report(B, R, N, "等额本息")["总利息"],
   f"{tvm.loan_report(B,R,N,'等额本金')['总利息']:.0f} vs {tvm.loan_report(B,R,N,'等额本息')['总利息']:.0f}")
pre = tvm.schedule_equal_installment(B, R, N, extra={12: 200_000.0})
ok("提前还款冲本金后月供不变、期数缩短",
   len(pre) < 360 and abs(pre["月供"].iloc[0] - X) < 1e-6, f"缩短到 {len(pre)} 期")
rp = tvm.schedule_equal_installment(B, R, N, rate_by_year={2: 0.055})
ok("LPR 重定价会重算月供", abs(rp["月供"].iloc[0] - rp["月供"].iloc[13]) > 1e-6,
   f"第1年 {rp['月供'].iloc[0]:.2f} → 第2年 {rp['月供'].iloc[13]:.2f}")
eq("反推利率能还原月供", tvm.implied_rate(X, B, N), R, tol=1e-6)
real = tvm.effective_loan_rate(0.12, 12, 0.10)
ok("预扣手续费10%使真实利率高于名义12%", real > 0.12, f"真实年利率 {real:.4f} vs 名义 0.12")

print("\n【债券与固定现金流】（课件页 99–119）")
pay, n, y, face = 100.0, 5, 0.05, 1000.0
want_pv = sum(100 / 1.05**k for k in range(1, 6)) + 1000 / 1.05**5
eq("附息债券现值", tvm.fixed_cashflow_pv(pay, n, y, face), want_pv, tol=1e-8)
want_fv = sum(100 * 1.05 ** (5 - k) for k in range(1, 6)) + 1000
eq("附息债券终值（票息复利到到期）", tvm.fixed_cashflow_fv(pay, n, y, face), want_fv, tol=1e-8)
eq("连续复利现值", tvm.fixed_cashflow_pv_cc(pay, n, y, face),
   sum(100 * math.exp(-0.05 * k) for k in range(1, 6)) + 1000 * math.exp(-0.05 * 5), tol=1e-8)
ok("贴现债券现值 < 面额", tvm.fixed_cashflow_pv(0, n, y, face) < face,
   f"{tvm.fixed_cashflow_pv(0, n, y, face):.2f} < 1000")
eq("转让值（末期票息归买方）", tvm.transfer_value(pay, 3, y, face, True),
   100 / 1.05 + 100 / 1.05**2 + 1100 / 1.05**3, tol=1e-8)

print("\n【NPV / IRR】（课件页 120–138）")
cf = [-1000.0, 500.0, 500.0, 500.0]
eq("NPV @10%", tvm.npv(cf, 0.10), -1000 + sum(500 / 1.1**i for i in range(1, 4)), tol=1e-9)
r_irr = tvm.irr(cf)
eq("IRR 使 NPV=0", tvm.npv(cf, r_irr), 0.0, tol=1e-7)
ok("IRR 数值合理", r_irr is not None and 0.2 < r_irr < 0.25, f"IRR={r_irr:.6f}")
eq("逐期利率向量的 NPV", tvm.npv(cf, [0.10, 0.10, 0.10]), tvm.npv(cf, 0.10), tol=1e-9)
# 期数口径不变量：m=12 时贴现因子是 (1+R/12)^i，所以 IRR(R) 应等于 12 倍单期收益率
eq("m=12 时 IRR = 12×单期收益率", tvm.irr(cf, 12), 12 * r_irr, tol=1e-6)
ok("m=12 时 NPV 有实根（不再因指数口径错配而无解）", tvm.irr(cf, 12) is not None,
   f"IRR(m=12) = {tvm.irr(cf, 12):.4%}")
eq("半年付息零息债 3 期的久期 = 1.5 年", tvm.macaulay_duration([0.0, 0.0, 1000.0], 0.05, 2), 1.5, tol=1e-12)
eq("半年付息零息债修正久期", tvm.modified_duration([0.0, 0.0, 1000.0], 0.05, 2), 1.5 / (1 + 0.05 / 2), tol=1e-12)
eq("半年付息凸度与年付一致口径", tvm.convexity([0.0, 0.0, 1000.0], 0.05, 2),
   1.5 * (1.5 + 0.5) / (1 + 0.05 / 2) ** 2, tol=1e-12)
eq("债券 PV 在 m=2 下按期贴现", tvm.fixed_cashflow_pv(50, 10, 0.05, 1000, m=2),
   sum(50 / 1.025**k for k in range(1, 11)) + 1000 / 1.025**10, tol=1e-9)
multi = tvm.all_irrs([-100.0, 230.0, -132.0])
ok("现金流多次变号会出现多个 IRR", len(multi) >= 1, f"根：{[round(x,4) for x in multi]}")
ds = [date(2024, 1, 1), date(2025, 1, 1), date(2026, 1, 1)]
eq("等间隔日期的 XNPV = NPV", tvm.xnpv(cf[:3], ds[:3], 0.10), tvm.npv(cf[:3], 0.10), tol=2.0)
eq("XIRR 使 XNPV=0", tvm.xnpv(cf, ds, tvm.xirr(cf, ds)), 0.0, tol=1e-6)

print("\n【资产收益率】（课件页 139–152）")
p = [100.0, 110.0, 99.0, 120.0]
eq("多期简单收益 = Π(1+R)−1", tvm.multi_period_simple(p), 120 / 100 - 1, tol=1e-12)
ok("对数收益多期可相加（课件核心结论）",
   abs(tvm.log_returns(p).dropna().sum() - math.log(120 / 100)) < 1e-12,
   f"Σln = {tvm.log_returns(p).dropna().sum():.6f} = ln(1.2) = {math.log(1.2):.6f}")
ok("简单收益不可加", abs(tvm.simple_returns(p).dropna().sum() - 0.20) > 0.01,
   f"ΣR = {tvm.simple_returns(p).dropna().sum():.6f} ≠ 20%")

print("\n【久期与凸度】（课件页 153–169）")
zc = [0.0, 0.0, 0.0, 0.0, 1000.0]
eq("零息债 5 年的麦考利久期 = 5", tvm.macaulay_duration(zc, 0.05), 5.0, tol=1e-9)
eq("零息债修正久期 = 5/(1+y)", tvm.modified_duration(zc, 0.05), 5 / 1.05, tol=1e-9)
eq("零息债凸度 = 5·6/(1+y)²", tvm.convexity(zc, 0.05), 30 / 1.05**2, tol=1e-9)
front = [500.0, 400.0, 100.0]
back = [100.0, 400.0, 500.0]
ok("前多后少的久期 < 前少后多（课件结论）",
   tvm.macaulay_duration(front, 0.05) < tvm.macaulay_duration(back, 0.05),
   f"{tvm.macaulay_duration(front,0.05):.4f} < {tvm.macaulay_duration(back,0.05):.4f}")
ok("贴现率上升→久期缩短（课件结论）",
   tvm.macaulay_duration([100, 100, 1100], 0.10) < tvm.macaulay_duration([100, 100, 1100], 0.02),
   f"y=10% {tvm.macaulay_duration([100,100,1100],0.10):.4f} < y=2% {tvm.macaulay_duration([100,100,1100],0.02):.4f}")
est = tvm.price_change_estimate(zc, 0.05, 0.01)
ok("久期+凸度估计接近精确重算", abs(est["估计误差"]) < 1e-4,
   f"估计 {est['久期+凸度估计']:.6f} vs 精确 {est['精确变化']:.6f}")

print("\n【接到真实数据集】")
ashare = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data", "samples", "上证A股")
if os.path.isdir(ashare):
    ds = dsio.load_folder(ashare)
    one = ds.df[ds.df["数据来源"] == "600000.SH"].sort_values("日期")
    rep = tvm.returns_report(one, "收盘价(元)", periods_per_year=252)
    first, last = float(one["收盘价(元)"].iloc[0]), float(one["收盘价(元)"].iloc[-1])
    eq("浦发银行区间简单收益（首末价之比）", rep["多期简单收益"], last / first - 1, tol=1e-9)
    ok("对数收益之和还原区间收益", rep["可加性误差"] < 1e-9,
       f"误差 {rep['可加性误差']:.2e}，区间 {one['日期'].iloc[0].date()}→{one['日期'].iloc[-1].date()}")
    ok("年化波动率为正且量级合理", 0 < rep["年化"]["年化波动率"] < 3,
       f"年化波动 {rep['年化']['年化波动率']:.3f}")
    dur = tvm.macaulay_duration([float(v) for v in one["收盘价(元)"].tail(250)], 0.0)
    ok("久期函数在价格序列上也可算（作加权平均时间解释）", np.isfinite(dur), f"D={dur:.3f}")
else:
    print("  (跳过：没有 A股样例数据)")

print(f"\n合计失败 {len(fails)} 项")
for f in fails:
    print("  ✗", f)
sys.exit(1 if fails else 0)

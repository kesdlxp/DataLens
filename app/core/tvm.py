"""货币时间价值内核。

对应《金融工程软件与应用》课件「货币时间价值」各节的 my* 系列 R 函数作业，
全部改写成 Python 实现，并保留课件的变量约定：

    PV 现值 | FV 终值 | R 年利率(小数) | T 年数 | r 周期利率 | t 周期数
    m 一年复利次数 | n 还款期数 | B 贷款本金

利率一律用小数（0.05 表示 5%），界面层负责百分数转换。
"""
from __future__ import annotations

from datetime import date
from typing import Iterable, Optional, Sequence

import numpy as np
import pandas as pd
from scipy.optimize import brentq


# ================= 一、终值与现值 =================
def si_fv(pv: float, r: float, t: float) -> float:
    """单利终值 FV = PV(1+RT)。"""
    return pv * (1 + r * t)


def si_pv(fv: float, r: float, t: float) -> float:
    """单利现值 PV = FV/(1+RT)。"""
    return fv / (1 + r * t)


def ci_fv(pv: float, r: float, t: float, m: float = 1) -> float:
    """复利终值。m = 一年计息次数（12 月 / 4 季 / 2 半年 / 1 年）。

    一年 m 个周期：FV = PV(1+R/m)^(T·m)
    """
    return pv * (1 + r / m) ** (t * m)


def ci_pv(fv: float, r: float, t: float, m: float = 1) -> float:
    return fv / (1 + r / m) ** (t * m)


def ci_fv_long_period(pv: float, r: float, t: float, x: float) -> float:
    """一个周期 X 年的写法：FV = PV(1+R·X)^(T/X)，如 5 年定期按 1 个周期计。"""
    return pv * (1 + r * x) ** (t / x)


def cc_fv(pv: float, r: float, t: float) -> float:
    """连续复利终值 FV = PV·e^{RT}，即复利频数 m→∞ 的极限。"""
    return pv * float(np.exp(r * t))


def cc_pv(fv: float, r: float, t: float) -> float:
    return fv * float(np.exp(-r * t))


def convergence_table(pv: float, r: float, t: float) -> pd.DataFrame:
    """课件"计息频数 12/4/2/1/½/⅓/⅕"那张表，并给出连续复利极限。"""
    freqs = [
        (12, "按月"), (4, "按季"), (2, "按半年"), (1, "按年"),
        (1 / 2, "每2年"), (1 / 3, "每3年"), (1 / 5, "每5年"),
    ]
    rows = [
        {
            "计息方式": label,
            "一年周期数 m": round(f, 4),
            "周期利率 r": round(r / f, 8) if f >= 1 else round(r * f, 8),
            "周期数 t": round(t * f, 4) if f >= 1 else round(t / f, 4),
            "终值 FV": ci_fv(pv, r, t, f),
        }
        for f, label in freqs
    ]
    rows.append({"计息方式": "连续复利（极限）", "一年周期数 m": np.inf, "周期利率 r": np.nan,
                 "周期数 t": np.nan, "终值 FV": cc_fv(pv, r, t)})
    return pd.DataFrame(rows)


# ================= 二、有效年利率 EAR =================
def ear(r_nominal: float, m: float) -> float:
    """每年复利 m 次的名义利率换算有效年利率：R = (1+r/m)^m − 1。"""
    if np.isinf(m):
        return float(np.exp(r_nominal) - 1)
    return (1 + r_nominal / m) ** m - 1


def ear_fixed_term(r_nominal: float, years: float) -> float:
    """m 年定期单利换算有效年利率：R = (1+r·m)^(1/m) − 1。"""
    return (1 + r_nominal * years) ** (1 / years) - 1


def break_even_term_rate(short_rate: float, term_years: float) -> float:
    """课件比较题：5 年定期利率至少多少才不输给"1 年定存滚 5 年"。

    令 (1+r_long·T)^(1/T) = (1+r_short)^1 解 r_long。
    """
    T = term_years
    return ((1 + short_rate) ** T - 1) / T


# ================= 三、活期存款（本课统一 360 天口径） =================
def days_360(d1: date, d2: date) -> int:
    """跨日天数 = 年差×360 + 月差×30 + 日差。"""
    return (d2.year - d1.year) * 360 + (d2.month - d1.month) * 30 + (d2.day - d1.day)


def demand_deposit_interest(events: Sequence[tuple], r_annual: float, settle_every_days: int = 0) -> dict:
    """活期利息 = 日积数 × 日利率，日利率 = 年利率 / 360。

    events: [(日期, 账户余额), ...] 按时间升序；余额取每段起始值。
    settle_every_days>0 时按该天数把利息滚入本金（银行每 3 个月结息 ≈ 90 天）。
    """
    if len(events) < 2:
        return {"日积数": 0.0, "利息": 0.0, "明细": pd.DataFrame()}
    daily = r_annual / 360
    rows = []
    principal = float(events[0][1])
    accured = 0.0
    acc_start = events[0][0]
    total_number = 0.0
    for i in range(1, len(events)):
        d0, _ = events[i - 1]
        d1, bal = events[i]
        days = days_360(d0, d1)
        total_number += principal * days
        accured += principal * days * daily
        rows.append({"起": d0, "止": d1, "天数(360口径)": days, "本段本金": principal,
                     "本段日积数": principal * days, "本段利息": principal * days * daily})
        if settle_every_days and days_360(acc_start, d1) >= settle_every_days:
            principal = bal + accured          # 结息：利息并入本金
            accured = 0.0
            acc_start = d1
        else:
            principal = float(bal)
    return {
        "日积数": total_number,
        "利息": float(sum(r["本段利息"] for r in rows)),
        "日利率": daily,
        "明细": pd.DataFrame(rows),
    }


# ================= 四、贷款与还款 =================
def schedule_bullet(B: float, r: float, years: float) -> pd.DataFrame:
    """到期一次还本付息（单利口径）。"""
    fv = si_fv(B, r, years)
    return pd.DataFrame([{"期次": int(years * 12), "期初余额": B, "月供": fv, "利息": fv - B,
                          "本金": B, "期末余额": 0.0}])


def schedule_interest_only(B: float, r: float, n: int) -> pd.DataFrame:
    """按期付息、到期还本。"""
    i = r / 12
    pay = B * i
    rows = []
    for k in range(1, n + 1):
        principal = B if k == n else 0.0
        rows.append({"期次": k, "期初余额": B, "月供": pay + principal, "利息": pay,
                     "本金": principal, "期末余额": B - principal})
    return pd.DataFrame(rows)


def schedule_equal_principal(B: float, r: float, n: int) -> pd.DataFrame:
    """等额本金：MP=B/n，第 t 月月还款额 = MP + (B − (t−1)MP)·R/12。"""
    i = r / 12
    mp = B / n
    rows = []
    for t in range(1, n + 1):
        ye = B - (t - 1) * mp
        interest = ye * i
        rows.append({"期次": t, "期初余额": ye, "月供": mp + interest, "利息": interest,
                     "本金": mp, "期末余额": ye - mp})
    return pd.DataFrame(rows)


def annuity_payment(B: float, r: float, n: int) -> float:
    """等额本息月供 X：由"第 n 月末欠款为 0"解出。"""
    i = r / 12
    if i == 0:
        return B / n
    return B * i * (1 + i) ** n / ((1 + i) ** n - 1)


def schedule_equal_installment(
    B: float,
    r: float,
    n: int,
    extra: Optional[dict[int, float]] = None,
    rate_by_year: Optional[dict[int, float]] = None,
) -> pd.DataFrame:
    """等额本息逐月递推 mi(k)=余额·月利率，mb(k)=X−mi(k)。

    extra: {期次: 额外还款额}，课件口径是"提前还款冲减本金、月还款额不变"，
    因此本金被冲减后同样本期数会提前还清。
    rate_by_year: {第几年: 年利率}，模拟 LPR 每年 1 月重定价（重算月供）。
    """
    i = (r if not rate_by_year else r) / 12
    X = annuity_payment(B, r, n)
    extra = extra or {}
    rows = []
    bal = B
    k = 0
    while bal > 1e-6 and k < n * 3:
        k += 1
        if rate_by_year:
            year = (k - 1) // 12 + 1
            if year in rate_by_year:
                i = rate_by_year[year] / 12
                X = annuity_payment(bal, rate_by_year[year], n - k + 1)  # 重定价：按剩余期数重算
        interest = bal * i
        principal = X - interest
        if principal >= bal:
            principal, X = bal, bal + interest
        ex = float(extra.get(k, 0.0))
        end = bal - principal - ex
        rows.append({"期次": k, "期初余额": bal, "月供": X + ex, "利息": interest,
                     "本金": principal + ex, "其中提前还款": ex, "期末余额": max(end, 0.0)})
        bal = end
    return pd.DataFrame(rows)


def loan_report(B: float, r: float, n: int, mode: str, **kw) -> dict:
    modes = {
        "到期一次还本付息": lambda: schedule_bullet(B, r, n / 12),
        "按期付息到期还本": lambda: schedule_interest_only(B, r, n),
        "等额本金": lambda: schedule_equal_principal(B, r, n),
        "等额本息": lambda: schedule_equal_installment(B, r, n, **kw),
    }
    if mode not in modes:
        raise ValueError(f"未知还款方式：{mode}")
    df = modes[mode]()
    total = float(df["月供"].sum())
    out = {"schedule": df, "总还款": total, "总利息": total - B, "月供": None}
    if mode == "等额本息":
        out["月供"] = float(df["月供"].iloc[0])
    if mode == "等额本金":
        out["首月月供"] = float(df["月供"].iloc[0])
        out["末月月供"] = float(df["月供"].iloc[-1])
    return out


def implied_rate(payment: float, B: float, n: int) -> float:
    """反推月利率再成年利率（课件的试错法，这里用二分）。"""
    f = lambda i: B * i * (1 + i) ** n / ((1 + i) ** n - 1) - payment if i > 0 else B / n - payment
    lo, hi = 1e-9, 0.2
    try:
        i = brentq(f, lo, hi, xtol=1e-12)
    except ValueError:
        return float("nan")
    return i * 12


def effective_loan_rate(stated_rate: float, months: int, prepaid_fee: float = 0.0) -> float:
    """砍头息/预扣手续费下的真实利率：实际到手本金被压缩。

    信用贷"预扣手续费 10%–20%、仍按全额计息"就是这一类。
    """
    B = 1.0
    received = B * (1 - prepaid_fee)
    X = annuity_payment(B, stated_rate, months)
    # 用等额本息反推：以 received 为本金、X 为月供的利率
    f = lambda i: received * i * (1 + i) ** months / ((1 + i) ** months - 1) - X
    try:
        i = brentq(f, 1e-9, 1.0, xtol=1e-12)
    except ValueError:
        return float("nan")
    return i * 12


# ================= 五、债券与固定现金流 =================
def fixed_cashflow_pv(pay: float, n: int, r: float, extra_pay: float = 0.0, m: float = 1) -> float:
    """现值 = 各期票息与面额的贴现和。n 为总期数，m 为每年计息次数（期利率 r/m）。"""
    return sum(pay / (1 + r / m) ** k for k in range(1, n + 1)) + extra_pay / (1 + r / m) ** n


def fixed_cashflow_fv(pay: float, n: int, r: float, extra_pay: float = 0.0, m: float = 1) -> float:
    """终值 = 各期票息按剩余期数复利到到期，再加本金。"""
    return sum(pay * (1 + r / m) ** (n - k) for k in range(1, n + 1)) + extra_pay


def fixed_cashflow_pv_cc(pay: float, n: int, r: float, extra_pay: float = 0.0) -> float:
    """连续复利口径：PV = Σ pay·e^(−Rk) + ExtraPay·e^(−Rn)。"""
    return sum(pay * np.exp(-r * k) for k in range(1, n + 1)) + extra_pay * np.exp(-r * n)


def transfer_value(pay: float, remaining: int, r: float, face: float, last_coupon_to_buyer: bool = True) -> float:
    """转让值 = 剩余各期现金流的现值；末期票息归谁需在合同中约定。

    归买方：末期收到 面额+票息；归卖方：末期只收回面额。
    """
    last = face + pay if last_coupon_to_buyer else face
    pv = sum(pay / (1 + r) ** k for k in range(1, remaining))
    return pv + last / (1 + r) ** remaining


# ================= 六、变化现金流：NPV 与 IRR =================
def npv(cf: Sequence[float], rate: float | Sequence[float], m: float = 1) -> float:
    """净现值。cf[0] 为第 0 期（通常是 −Invest），不参与贴现。

    约定：m = 每年计息次数，第 i 期发生在 i/m 年后，用期利率 rate/m 贴现，
    即 NPV = Σ CF_i/(1+rate/m)^i。rate 也可以是逐期利率向量
    （课件里 R 向量下标从 1 开始：第 1 期用 R[0]，第 2 期用 R[1]……）。
    """
    cf = list(map(float, cf))
    if np.isscalar(rate) or isinstance(rate, (int, float)):
        return sum(c / (1 + rate / m) ** i for i, c in enumerate(cf))
    R = list(map(float, rate))
    total = cf[0]
    for i in range(1, len(cf)):
        rr = R[i - 1] if i - 1 < len(R) else R[-1]
        total += cf[i] / (1 + rr / m) ** i
    return total


def irr(cf: Sequence[float], m: float = 1, lo: float = -0.999, hi: float = 10.0) -> Optional[float]:
    """内部收益率：使 NPV=0 的贴现率。先扫变号区间，再二分。"""
    f = lambda r: npv(cf, r, m)
    grid = np.linspace(lo, hi, 2000)
    vals = np.array([f(g) for g in grid])
    sign = np.sign(vals)
    roots = []
    for i in range(1, len(grid)):
        if sign[i] == 0:
            roots.append(float(grid[i]))
        elif sign[i - 1] * sign[i] < 0:
            try:
                roots.append(float(brentq(f, grid[i - 1], grid[i], xtol=1e-10)))
            except Exception:
                pass
    if not roots:
        return None
    # 多个 IRR（现金流多次变号）时返回最小的正根，并让调用方展示全部
    return float(sorted(r for r in roots if r > 0)[0]) if any(r > 0 for r in roots) else float(roots[0])


def sign_changes(cf: Sequence[float]) -> int:
    """现金流符号变化次数：按笛卡尔符号法则，它给出 IRR 个数的上限。"""
    vals = [float(c) for c in cf if abs(float(c)) > 1e-12]
    return sum(1 for a, b in zip(vals, vals[1:]) if a * b < 0)


def all_irrs(cf: Sequence[float], m: float = 1) -> list[float]:
    f = lambda r: npv(cf, r, m)
    grid = np.linspace(-0.999, 20.0, 4000)
    out = []
    for i in range(1, len(grid)):
        if f(grid[i - 1]) * f(grid[i]) < 0:
            try:
                out.append(float(brentq(f, grid[i - 1], grid[i], xtol=1e-10)))
            except Exception:
                pass
    return out


def xnpv(cf: Sequence[float], dates: Sequence[date], rate: float) -> float:
    """非等周期贴现：按实际天数/365 计算期数。"""
    d0 = dates[0]
    return sum(c / (1 + rate) ** ((d - d0).days / 365) for c, d in zip(cf, dates))


def xirr(cf: Sequence[float], dates: Sequence[date], lo: float = -0.999, hi: float = 10.0) -> Optional[float]:
    f = lambda r: xnpv(cf, dates, r)
    grid = np.linspace(lo, hi, 2000)
    for i in range(1, len(grid)):
        if f(grid[i - 1]) * f(grid[i]) < 0:
            try:
                return float(brentq(f, grid[i - 1], grid[i], xtol=1e-10))
            except Exception:
                pass
    return None


# ================= 七、资产收益率 =================
def simple_returns(prices: Iterable[float]) -> pd.Series:
    """单期简单收益率 R = p_t/p_{t−1} − 1。"""
    p = pd.Series(list(map(float, prices)))
    return p / p.shift(1) - 1


def log_returns(prices: Iterable[float]) -> pd.Series:
    """对数收益率 r = ln(p_t/p_{t−1})，由 e^r = FV/PV 变形而来。"""
    p = pd.Series(list(map(float, prices)))
    return np.log(p / p.shift(1))


def multi_period_simple(prices: Iterable[float]) -> float:
    """多期简单收益率 = Π(1+R_i) − 1。"""
    r = simple_returns(prices).dropna()
    return float((1 + r).prod() - 1)


def annualize(returns: pd.Series, periods_per_year: float = 252) -> dict:
    """年化收益与年化波动；对数收益可直接相加是这里能这么算的前提。"""
    r = returns.dropna()
    if r.empty:
        return {}
    n = len(r)
    total_log = float(r.sum())
    years = n / periods_per_year
    return {
        "累计对数收益": total_log,
        "累计简单收益": float(np.exp(total_log) - 1),
        "年化对数收益": total_log / years if years else float("nan"),
        "年化简单收益": float((1 + multi_period_simple_from_log(total_log)) ** (1 / years) - 1) if years else float("nan"),
        "周期波动率": float(r.std(ddof=1)),
        "年化波动率": float(r.std(ddof=1) * np.sqrt(periods_per_year)),
    }


def multi_period_simple_from_log(total_log: float) -> float:
    return float(np.exp(total_log) - 1)


# ================= 八、久期与凸度 =================
def pv_weights(cf: Sequence[float], y: float, k: float = 1) -> pd.DataFrame:
    """各期现金流现值与权重，久期/凸度计算的基础表。

    这里的 cf 全部视为"未来各期现金流"：第 1 项发生在 1/k 年后，用期利率 y/k 贴现，
    即 PV_i = CF_i/(1+y/k)^i。含初始投资（第 0 期）的现金流要先去掉 cf[0] 再传进来，
    因为久期只对未来还本付息的现金流有定义；npv 则相反，cf[0] 是第 0 期、不贴现。
    """
    cf = list(map(float, cf))
    pv = [c / (1 + y / k) ** i for i, c in enumerate(cf, start=1)]
    total = sum(pv)
    return pd.DataFrame({
        "期次": range(1, len(cf) + 1),
        "时间(年)": [i / k for i in range(1, len(cf) + 1)],
        "现金流": cf,
        "现值": pv,
        "现值占比": [p / total if total else 0 for p in pv],
    })


def macaulay_duration(cf: Sequence[float], y: float, k: float = 1) -> float:
    """麦考利久期 D = Σ [t·PV(CF_t)] / Σ PV(CF_t)，即回收成本的加权平均时间（年）。"""
    w = pv_weights(cf, y, k)
    total = w["现值"].sum()
    if total == 0:
        return float("nan")
    return float((w["时间(年)"] * w["现值"]).sum() / total)


def modified_duration(cf: Sequence[float], y: float, k: float = 1) -> float:
    """修正久期 = 麦考利久期 /(1+y/k)，衡量价格对利率的敏感性。"""
    return macaulay_duration(cf, y, k) / (1 + y / k)


def convexity(cf: Sequence[float], y: float, k: float = 1) -> float:
    """凸度 = Σ t(t+dt)·PV_t / (P·(1+y/k)²)，t 为年数、dt=1/k 为每期长度。"""
    cf = list(map(float, cf))
    pv = np.array([c / (1 + y / k) ** i for i, c in enumerate(cf, start=1)])
    price = float(pv.sum())
    if price == 0:
        return float("nan")
    dt = 1 / k
    tt = np.arange(1, len(cf) + 1) * dt
    return float(np.sum(tt * (tt + dt) * pv) / (price * (1 + y / k) ** 2))


def price_change_estimate(cf: Sequence[float], y: float, dy: float, k: float = 1) -> dict:
    """用久期与凸度估计利率变动后的价格变化，并与精确重算对比。"""
    w = pv_weights(cf, y, k)
    price = float(w["现值"].sum())
    D = modified_duration(cf, y, k)
    C = convexity(cf, y, k)
    approx = -D * dy + 0.5 * C * dy**2
    new_price = float(sum(c / (1 + (y + dy) / k) ** i for i, c in enumerate(cf, start=1)))
    exact = new_price / price - 1
    return {
        "当前价格": price,
        "修正久期": D,
        "凸度": C,
        "久期+凸度估计": approx,
        "精确变化": exact,
        "估计误差": approx - exact,
    }


# ================= 九、把数据集接进来 =================
def returns_report(source, price_col: str, periods_per_year: float = 252) -> dict:
    """对任意价格列同时给出简单与对数收益率，并现场验证"对数收益可加"。

    source 可以是 Dataset，也可以是普通 DataFrame。
    """
    df = getattr(source, "df", source)
    p = pd.to_numeric(df[price_col], errors="coerce").dropna()
    if len(p) < 3:
        return {}
    sr, lr = simple_returns(p), log_returns(p)
    total_log = float(lr.dropna().sum())
    total_simple = multi_period_simple(p)
    return {
        "价格": p,
        "简单收益率": sr,
        "对数收益率": lr,
        "多期简单收益": total_simple,
        "多期对数收益之和": total_log,
        "由对数还原的简单收益": float(np.exp(total_log) - 1),
        "可加性误差": abs((np.exp(total_log) - 1) - total_simple),
        "年化": annualize(lr, periods_per_year),
    }

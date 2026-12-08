"""单变量观察、区间对比所需的统计内核。"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd
from scipy import stats as sps

from .io import Dataset

OUTLIER_METHODS = {
    "3σ（正态假设）": "sigma3",
    "IQR（四分位距）": "iqr",
    "MAD（稳健，抗污染）": "mad",
    "IsolationForest（机器学习）": "iforest",
}


@dataclass
class OutlierResult:
    method_key: str
    mask: pd.Series
    bounds: tuple[float, float]
    count: int
    ratio: float
    detail: str


def clean(df: pd.DataFrame, col: str) -> pd.Series:
    return pd.to_numeric(df[col], errors="coerce").dropna()


def is_discrete(s: pd.Series, max_unique: int = 12) -> bool:
    """整数型且取值很少的列。这类列画"趋势 + ±2σ 带"、KDE 都会误导。"""
    v = s.dropna()
    if v.empty or not pd.api.types.is_numeric_dtype(v):
        return False
    if v.nunique() > max_unique:
        return False
    try:
        arr = v.to_numpy(float)
        return bool(np.allclose(arr, np.round(arr)))
    except (TypeError, ValueError):
        return False


def describe(ds: Dataset, col: str) -> dict:
    s = clean(ds.df, col)
    if s.empty:
        return {}
    q1, q3 = s.quantile(0.25), s.quantile(0.75)
    return {
        "样本数": int(s.size),
        "均值": float(s.mean()),
        "中位数": float(s.median()),
        "标准差": float(s.std(ddof=1)),
        "最小值": float(s.min()),
        "P5": float(s.quantile(0.05)),
        "Q1": float(q1),
        "Q3": float(q3),
        "P95": float(s.quantile(0.95)),
        "最大值": float(s.max()),
        "极差": float(s.max() - s.min()),
        "IQR": float(q3 - q1),
        "偏度": float(s.skew()),
        "峰度": float(s.kurtosis()),
        "变异系数": float(s.std(ddof=1) / abs(s.mean())) if s.mean() else float("nan"),
    }


def rolling(ds: Dataset, col: str, window: int = 7, x: pd.Series | None = None) -> pd.DataFrame:
    """滑动均值/标准差带，用于观察变化趋势。"""
    s = pd.to_numeric(ds.df[col], errors="coerce")
    out = pd.DataFrame({"x": x if x is not None else np.arange(len(s)), "y": s})
    out["mean"] = s.rolling(window, min_periods=1, center=True).mean()
    sd = s.rolling(window, min_periods=1, center=True).std()
    out["upper"] = out["mean"] + 2 * sd.fillna(0)
    out["lower"] = out["mean"] - 2 * sd.fillna(0)
    return out


def _mad_bounds(v: pd.Series, sensitivity: float) -> tuple[float, float, str]:
    """中位数 ± 3.5×1.4826·MAD（对污染不敏感）。MAD=0 时退回标准差。"""
    med = v.median()
    mad = (v - med).abs().median()
    scale = 1.4826 * mad if mad else v.std(ddof=1)
    lo, hi = med - 3.5 * sensitivity * scale, med + 3.5 * sensitivity * scale
    return lo, hi, f"中位数={med:.4g}, MAD={mad:.4g}, 判据 3.5×1.4826·MAD"


def detect_outliers(ds: Dataset, col: str, method_key: str, sensitivity: float = 1.0) -> OutlierResult:
    key = OUTLIER_METHODS.get(method_key, method_key)
    s = pd.to_numeric(ds.df[col], errors="coerce")
    v = s.dropna()
    if v.empty:
        return OutlierResult(key, pd.Series(False, index=ds.df.index), (np.nan, np.nan), 0, 0.0, "无有效数据")

    detail = ""
    if key == "iforest":
        try:
            from sklearn.ensemble import IsolationForest

            cont = min(0.5 * 0.05 * sensitivity + 0.001, 0.4)
            # 200 棵树在 3 万行上要约 4 秒；100 棵的结果差异很小，交互更跟手
            model = IsolationForest(contamination=cont, random_state=0, n_estimators=100)
            lab = model.fit_predict(v.to_frame(col))
            mask = pd.Series(False, index=ds.df.index)
            mask.loc[v.index[lab == -1]] = True
            hit = v[mask.loc[v.index]]
            n = int(mask.sum())
            return OutlierResult(key, mask, (float(hit.min()), float(hit.max())), n, n / max(len(v), 1),
                                 f"contamination={cont:.3f}")
        except Exception as e:  # pragma: no cover - 缺少 sklearn 或数据退化时
            key = "mad"
            detail = f"IsolationForest 不可用（{e}），回退到 MAD"

    if key == "sigma3":
        mu, sd = v.mean(), v.std(ddof=1)
        lo, hi = mu - 3 * sensitivity * sd, mu + 3 * sensitivity * sd
        detail = f"μ={mu:.4g}, σ={sd:.4g}, 判据 |x-μ|>3σ"
    elif key == "iqr":
        q1, q3 = v.quantile(0.25), v.quantile(0.75)
        iqr = q3 - q1
        lo, hi = q1 - 1.5 * sensitivity * iqr, q3 + 1.5 * sensitivity * iqr
        detail = f"Q1={q1:.4g}, Q3={q3:.4g}, 判据 1.5×IQR"
    elif key == "mad":
        lo, hi, mad_detail = _mad_bounds(v, sensitivity)
        detail = detail or mad_detail
    else:
        raise ValueError(f"未知的异常值方法：{method_key}")

    mask = (s < lo) | (s > hi)
    n = int(mask.sum())
    return OutlierResult(key, mask, (float(lo), float(hi)), n, n / max(len(v), 1), detail)


def outlier_table(ds: Dataset, col: str, res: OutlierResult, limit: int = 50) -> pd.DataFrame:
    idx = ds.df.index[res.mask]
    if len(idx) == 0:
        return pd.DataFrame()
    sub = ds.df.loc[idx[:limit]].copy()
    v = pd.to_numeric(ds.df[col], errors="coerce")
    sub["_偏离边界"] = np.where(v.loc[sub.index] > res.bounds[1], "高于上界", "低于下界")
    sub["_偏离幅度"] = (
        (v.loc[sub.index] - np.clip(v.loc[sub.index], *res.bounds)).abs()
        / (abs(res.bounds[1] - res.bounds[0]) or 1)
    )
    return sub


# ---------------- 对比分析 ----------------
def group_compare(ds: Dataset, col: str, by: str) -> pd.DataFrame:
    """按类别列分组：描述统计 + 正态/方差齐性提示。缺失的分组值不单独成组。"""
    sub = ds.df[ds.df[by].notna()]
    g = sub.groupby(sub[by].astype(str))[col]
    out = pd.DataFrame(
        {
            "组别": g.size().index,
            "样本数": g.size().values,
            "均值": g.mean().values,
            "中位数": g.median().values,
            "标准差": g.std().values,
            "最小": g.min().values,
            "最大": g.max().values,
        }
    )
    out["变异系数"] = out["标准差"] / out["均值"].abs()
    return out.dropna(subset=["均值"]).reset_index(drop=True)


def _run_group_test(data: list[np.ndarray], normal: bool) -> tuple[float, float, str]:
    """按组数与正态性假设选择检验方法，返回 (统计量, p 值, 方法名)。"""
    if len(data) == 2:
        if normal:
            stat, p = sps.ttest_ind(*data, equal_var=False)
            return float(stat), float(p), "Welch t 检验"
        stat, p = sps.mannwhitneyu(*data, alternative="two-sided")
        return float(stat), float(p), "Mann-Whitney U 检验"
    if normal:
        stat, p = sps.f_oneway(*data)
        return float(stat), float(p), "单因素 ANOVA"
    stat, p = sps.kruskal(*data)
    return float(stat), float(p), "Kruskal-Wallis 检验"


def _effect_size(groups: list[tuple[str, np.ndarray]]) -> dict:
    """效应量：两组给 Cohen's d（合并标准差），多组给 η²（组间方差占比）。"""
    data = [vals for _, vals in groups]
    if len(data) == 2:
        a, b = data
        na, nb = len(a), len(b)
        pooled_var = ((na - 1) * np.var(a, ddof=1) + (nb - 1) * np.var(b, ddof=1)) / max(na + nb - 2, 1)
        pooled = float(np.sqrt(max(pooled_var, 0.0)))
        d = float((np.mean(a) - np.mean(b)) / pooled) if pooled > 0 else float("nan")
        return {"label": "Cohen's d", "value": d}
    allv = np.concatenate(data) if data else np.array([])
    mu = float(np.mean(allv)) if len(allv) else float("nan")
    sst = float(((allv - mu) ** 2).sum()) if len(allv) else 0.0
    ssb = float(sum(len(v) * (np.mean(v) - mu) ** 2 for v in data))
    return {"label": "η²（组间方差占比）", "value": ssb / sst if sst > 0 else float("nan")}


def _posthoc(groups: list[tuple[str, np.ndarray]], names: list[str], normal: bool) -> list[dict]:
    """多组的事后两两比较：正态用 Tukey HSD，非正态用 Mann-Whitney + Bonferroni。"""
    if len(groups) < 3:
        return []
    data = [vals for _, vals in groups]
    out: list[dict] = []
    if normal:
        try:
            res = sps.tukey_hsd(*data)
            for i in range(len(data)):
                for j in range(i + 1, len(data)):
                    p = float(res.pvalue[i, j])
                    out.append({"pair": f"{names[i]} vs {names[j]}", "p": p, "p_adj": p,
                                "method": "Tukey HSD", "significant": p < 0.05})
            return out
        except Exception:  # 旧版 scipy 没有 tukey_hsd
            pass
    m = len(data) * (len(data) - 1) // 2
    for i in range(len(data)):
        for j in range(i + 1, len(data)):
            try:
                p = float(sps.mannwhitneyu(data[i], data[j], alternative="two-sided").pvalue)
            except Exception:
                p = float("nan")
            p_adj = min(p * m, 1.0) if np.isfinite(p) else p
            out.append({"pair": f"{names[i]} vs {names[j]}", "p": p, "p_adj": p_adj,
                        "method": f"Mann-Whitney（Bonferroni×{m}）",
                        "significant": bool(np.isfinite(p_adj) and p_adj < 0.05)})
    return out


def group_test(ds: Dataset, col: str, by: str) -> dict:
    """组间差异检验：两组用 t / Mann-Whitney，多组用 ANOVA / Kruskal。

    常量列或全相同取值会让检验统计量无定义（scipy 直接抛 ValueError），
    这里统一返回 method="—" 与原因，界面照常显示提示而不是让槽函数静默失败。
    """
    # 名称与数据一起保留，避免"剔掉不足两例的组"后名称与数据错位；缺失分组值不参与
    sub = ds.df[ds.df[by].notna()]
    pairs = [
        (str(name), pd.to_numeric(grp[col], errors="coerce").dropna().values)
        for name, grp in sub.groupby(sub[by].astype(str))
    ]
    groups = [(name, vals) for name, vals in pairs if len(vals) >= 2]
    if len(groups) < 2:
        return {"method": "—", "reason": "有效分组不足两组"}
    names = [name for name, _ in groups]
    data = [vals for _, vals in groups]

    try:
        normal = all(len(g) >= 8 and sps.shapiro(g[: min(len(g), 500)]).pvalue > 0.05 for g in data)
        stat, p, method = _run_group_test(data, normal)
    except ValueError as e:  # 组内取值全相同等退化情况
        return {"method": "—", "reason": f"数据退化，无法完成检验：{e}"}
    if not np.isfinite(p):
        return {"method": "—", "reason": "组内无方差，检验统计量无定义"}

    return {
        "method": method,
        "statistic": stat,
        "p_value": p,
        "significant": bool(p < 0.05),
        "normal_assumption": normal,
        "groups": {name: round(float(np.mean(g)), 4) for name, g in groups},
        "effect": _effect_size(groups),
        "posthoc": _posthoc(groups, names, normal),
        "conclusion": (
            f"p={p:.4g} < 0.05，可以认为 {' vs '.join(names) if len(names)==2 else ' 各组'} 在「{col}」上存在显著差异"
            if p < 0.05
            else f"p={p:.4g} ≥ 0.05，尚不能认为各组在「{col}」上存在显著差异"
        ),
    }


def _freq(alias: str) -> str:
    """pandas>=2.2 弃用了 M/Q/Y 等别名，这里统一转换。"""
    a = str(alias).strip().split()[0]
    return {"M": "ME", "Q": "QE", "Y": "YE", "A": "YE", "B": "BME"}.get(a, a)


# 同比要退回"一年前的同一期"，期数随聚合粒度变化：日 365、周 52、月 12、季 4、年 1
_YOY_LAG = {"D": 365, "W": 52, "M": 12, "Q": 4, "Y": 1}


def _compare_lag(mode: str, freq: str) -> int:
    if mode == "环比":
        return 1
    return _YOY_LAG.get(str(freq).strip().upper()[:1], 12)


def period_compare(ds: Dataset, col: str, time_col: str, freq: str = "M", mode: str = "环比") -> pd.DataFrame:
    """时间段对比：把序列按 freq 聚合后算环比/同比变化。"""
    t = pd.to_datetime(ds.df[time_col], errors="coerce")
    s = pd.to_numeric(ds.df[col], errors="coerce")
    tmp = pd.DataFrame({"__t": pd.DatetimeIndex(t), "__v": s.values})
    per = tmp.groupby(pd.Grouper(key="__t", freq=_freq(freq)))["__v"].mean()
    out = pd.DataFrame({"period": per.index, col: per.values})
    lag = _compare_lag(mode, freq)
    out["对比基期"] = per.shift(lag)
    out["变化量"] = per - per.shift(lag)
    out["变化率"] = (per / per.shift(lag) - 1).replace([np.inf, -np.inf], np.nan)
    return out


def correlation(ds: Dataset, cols: list[str], method: str = "pearson") -> pd.DataFrame:
    sub = ds.df[cols].apply(pd.to_numeric, errors="coerce")
    return sub.corr(method=method if method in ("pearson", "kendall", "spearman") else "pearson")


def normalize(series: pd.Series, how: str = "min-max") -> pd.Series:
    s = pd.to_numeric(series, errors="coerce")
    if how == "z-score":
        sd = s.std(ddof=1)
        return (s - s.mean()) / sd if sd else s * 0
    rng = s.max() - s.min()
    return (s - s.min()) / rng if rng else s * 0

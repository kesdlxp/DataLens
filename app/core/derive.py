"""时间序列派生变量：把价格水平变成收益率、差分与滞后项。

这一步是"时间序列方法"的入口：原始价格之间直接回归容易得到伪相关，
差分/滞后之后才满足平稳性假设，也才能讨论自相关与滞后效应。
"""
from __future__ import annotations

from typing import Optional

import numpy as np
import pandas as pd

from .io import Dataset, load_dataset_from_frame

OP_LABELS = {
    "pct": "收益率(%)",
    "logret": "对数收益率",
    "diff": "一阶差分",
    "lag1": "滞后1期",
    "lag5": "滞后5期",
    "lag20": "滞后20期",
    "ma20": "20期移动平均",
    "vol20": "20期波动率",
}


def _safe_logret(s: pd.Series) -> pd.Series:
    v = s.astype(float)
    return np.log(v / v.shift(1)) * 100


def derive(
    ds: Dataset,
    base_cols: list[str],
    ops: list[str],
    time_col: Optional[str] = None,
    group_col: Optional[str] = None,
) -> Dataset:
    """在原始列之后追加派生列，返回新的 Dataset（原数据不被修改）。"""
    time_col = time_col or ds.index_col
    if time_col is None:
        raise ValueError("派生时序变量需要一列时间，请先确认数据里有可识别的日期列")

    df = ds.df.copy()
    df["__t"] = pd.to_datetime(df[time_col], errors="coerce")
    parts = []
    for key, grp in df.groupby(df[group_col].astype(str) if group_col else [""], sort=False):
        g = grp.sort_values("__t")
        for c in base_cols:
            s = pd.to_numeric(g[c], errors="coerce")
            if "pct" in ops:
                g[f"{c}·收益率(%)"] = s.pct_change() * 100
            if "logret" in ops:
                g[f"{c}·对数收益率"] = _safe_logret(s)
            if "diff" in ops:
                g[f"{c}·一阶差分"] = s.diff()
            if "lag1" in ops:
                g[f"{c}·滞后1期"] = s.shift(1)
            if "lag5" in ops:
                g[f"{c}·滞后5期"] = s.shift(5)
            if "lag20" in ops:
                g[f"{c}·滞后20期"] = s.shift(20)
            if "ma20" in ops:
                g[f"{c}·20期均线"] = s.rolling(20, min_periods=5).mean()
            if "vol20" in ops:
                ret = s.pct_change() * 100
                g[f"{c}·20期波动率"] = ret.rolling(20, min_periods=5).std()
        parts.append(g)
    out = pd.concat(parts, ignore_index=True).sort_values(["__t"] + ([group_col] if group_col else [])).drop(columns="__t")
    new = load_dataset_from_frame(out, source=ds.source + "（含派生列）")
    new.index_col = ds.index_col
    new.group_col = ds.group_col
    n_new = out.shape[1] - ds.df.shape[1]
    new.warnings.append(f"新增 {n_new} 个派生列；差分与滞后会使每组前若干行变为空值")
    return new


def available_ops() -> list[str]:
    return list(OP_LABELS)

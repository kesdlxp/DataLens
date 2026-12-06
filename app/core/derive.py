"""时间序列派生变量：把价格水平变成收益率、差分与滞后项。

这一步是"时间序列方法"的入口：原始价格之间直接回归容易得到伪相关，
差分/滞后之后才满足平稳性假设，也才能讨论自相关与滞后效应。
"""
from __future__ import annotations

from typing import Callable, Optional

import numpy as np
import pandas as pd

from .io import Dataset, load_dataset_from_frame

# 界面下拉框的展示顺序与文案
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

# 每个派生方式 -> (新列名后缀, 逐列运算)；键顺序同时决定派生列的输出顺序
DERIVE_OPS: dict[str, tuple[str, Callable[[pd.Series], pd.Series]]] = {
    "pct": ("收益率(%)", lambda s: s.pct_change(fill_method=None) * 100),
    "logret": ("对数收益率", lambda s: np.log(s.astype(float) / s.astype(float).shift(1)) * 100),
    "diff": ("一阶差分", lambda s: s.diff()),
    "lag1": ("滞后1期", lambda s: s.shift(1)),
    "lag5": ("滞后5期", lambda s: s.shift(5)),
    "lag20": ("滞后20期", lambda s: s.shift(20)),
    "ma20": ("20期均线", lambda s: s.rolling(20, min_periods=5).mean()),
    "vol20": ("20期波动率", lambda s: (s.pct_change(fill_method=None) * 100).rolling(20, min_periods=5).std()),
}


def derive(
    ds: Dataset,
    base_cols: list[str],
    ops: list[str],
    time_col: Optional[str] = None,
    group_col: Optional[str] = None,
) -> Dataset:
    """在原始列之后追加派生列，返回新的 Dataset（原数据不被修改）。

    分组（如多只股票）时按实体分别排序后再算，滞后/差分不会跨实体串行。
    """
    time_col = time_col or ds.index_col
    if time_col is None:
        raise ValueError("派生时序变量需要一列时间，请先确认数据里有可识别的日期列")

    chosen = [op for op in DERIVE_OPS if op in set(ops)]
    if not chosen:
        return ds

    df = ds.df.copy()
    df["__t"] = pd.to_datetime(df[time_col], errors="coerce")
    group_key = df[group_col].astype(str) if group_col else pd.Series("__全体__", index=df.index)
    parts = []
    for _, grp in df.groupby(group_key, sort=False):
        g = grp.sort_values("__t").copy()
        for c in base_cols:
            s = pd.to_numeric(g[c], errors="coerce")
            for op in chosen:
                suffix, fn = DERIVE_OPS[op]
                g[f"{c}·{suffix}"] = fn(s)
        parts.append(g)
    out = (
        pd.concat(parts, ignore_index=True)
        .sort_values(["__t"] + ([group_col] if group_col else []))
        .drop(columns="__t")
    )
    new = load_dataset_from_frame(out, source=ds.source + "（含派生列）")
    new.index_col = ds.index_col
    new.group_col = ds.group_col
    n_new = out.shape[1] - ds.df.shape[1]
    new.warnings.append(f"新增 {n_new} 个派生列；差分与滞后会使每组前若干行变为空值")
    return new


def available_ops() -> list[str]:
    return list(OP_LABELS)

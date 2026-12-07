"""单元格编辑：类型解析、写回 Dataset、撤销用的原始值恢复。

预览表（前 200 行）和全表编辑对话框共用这一套规则，避免两边对"空值/日期/布尔"
的解释不一致。
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from .io import KIND_BOOLEAN, KIND_DATETIME, KIND_NUMERIC, Dataset

_MISSING = ("", "—", "NaN", "nan", "None", "NaT")
_TRUE = {"1", "true", "是", "yes", "y", "真"}
_FALSE = {"0", "false", "否", "no", "n", "假"}


def format_cell(value, raw: bool = True) -> str:
    """表格显示文本；raw=True 保留 6 位有效数字（原始数据编辑用）。"""
    if value is None:
        return "—"
    try:
        if pd.isna(value):
            return "—"
    except (TypeError, ValueError):
        pass
    if isinstance(value, (float, np.floating)):
        return f"{value:.6g}" if raw else f"{value:,.4g}"
    if isinstance(value, pd.Timestamp):
        return value.strftime("%Y-%m-%d")
    return str(value)


def parse_cell(ds: Dataset, name: str, text: str):
    """按列类型解析用户输入；空串按列类型变成缺失值。"""
    kind = ds.info(name).kind
    raw = str(text).strip()
    if raw in _MISSING:
        if kind == KIND_NUMERIC:
            return np.nan
        if kind == KIND_DATETIME:
            return pd.NaT
        return pd.NA
    if kind == KIND_NUMERIC:
        try:
            return float(raw)
        except ValueError as e:
            raise ValueError("该列是数值列，请输入数字或留空") from e
    if kind == KIND_DATETIME:
        value = pd.to_datetime(raw, errors="coerce")
        if pd.isna(value):
            raise ValueError("该列是时间列，请输入 2023-01-01 这类日期")
        return value
    if kind == KIND_BOOLEAN:
        low = raw.lower()
        if low in _TRUE:
            return True
        if low in _FALSE:
            return False
        raise ValueError("布尔列请输入 1/0 或 是/否")
    return raw


def _refresh_info(ds: Dataset, name: str) -> None:
    info = ds.info(name)
    s = ds.df[name]
    info.missing = int(s.isna().sum())
    info.missing_ratio = info.missing / max(len(ds.df), 1)
    info.distinct = int(s.nunique(dropna=True))


def write_cell(ds: Dataset, row_label, name: str, text: str):
    """把一段文本写入指定行/列，返回 (旧值, 新值)；解析失败抛 ValueError。"""
    value = parse_cell(ds, name, text)
    old = ds.df.at[row_label, name]
    ds.df.at[row_label, name] = value
    _refresh_info(ds, name)
    ds.touch()
    return old, value


def restore_cell(ds: Dataset, row_label, name: str, value) -> None:
    """撤销/重做时把原始值写回去（不做类型解析）。"""
    ds.df.at[row_label, name] = value
    _refresh_info(ds, name)
    ds.touch()

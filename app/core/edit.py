"""单元格编辑：类型解析、写回 Dataset、撤销用的原始值恢复。

预览表（前 200 行）和全表编辑对话框共用这一套规则，避免两边对"空值/日期/布尔"
的解释不一致。
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from .io import KIND_BOOLEAN, KIND_DATETIME, KIND_NUMERIC, ColumnInfo, Dataset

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
        # 整数值（样本数、金额、股本）不该显示成 2.9e+04；
        # 编辑态 raw=True 用不带千分位的写法，保证 parse_cell 能原样读回。
        if float(value).is_integer() and abs(value) >= 1000:
            return f"{int(value):,}" if not raw else f"{int(value)}"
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


def refresh_all_info(ds: Dataset) -> None:
    for info in ds.columns:
        _refresh_info(ds, info.name)


def _missing_value(kind: str):
    if kind == KIND_NUMERIC:
        return np.nan
    if kind == KIND_DATETIME:
        return pd.NaT
    return pd.NA


def add_row(ds: Dataset):
    """在末尾追加一行全缺失记录，返回新行的索引标签。"""
    index = ds.df.index
    if len(index) and pd.api.types.is_integer_dtype(index):
        label = int(index.max()) + 1
    else:
        label = len(index)
    while label in index:
        label += 1
    ds.df.loc[label] = {c.name: _missing_value(c.kind) for c in ds.columns}
    refresh_all_info(ds)
    ds.touch()
    return label


def delete_rows(ds: Dataset, labels) -> int:
    """按索引标签删除行；删空时抛 ValueError。"""
    wanted = [label for label in labels if label in ds.df.index]
    if not wanted:
        return 0
    ds.df.drop(index=wanted, inplace=True)
    if ds.df.empty:
        raise ValueError("删除后没有剩余数据行")
    refresh_all_info(ds)
    ds.touch()
    return len(wanted)


def add_column(ds: Dataset, name: str, kind: str) -> None:
    """在末尾新增一列（全缺失），由用户随后在表里填写。"""
    name = str(name).strip()
    if not name:
        raise ValueError("列名不能为空")
    if name in ds.df.columns:
        raise ValueError(f"列「{name}」已经存在")
    if kind == KIND_NUMERIC:
        series = pd.Series(np.nan, index=ds.df.index, dtype="float64")
    elif kind == KIND_DATETIME:
        series = pd.Series(pd.NaT, index=ds.df.index, dtype="datetime64[ns]")
    elif kind == KIND_BOOLEAN:
        series = pd.Series(pd.NA, index=ds.df.index, dtype="boolean")
    else:
        series = pd.Series(pd.NA, index=ds.df.index, dtype="object")
    ds.df[name] = series
    ds.columns.append(
        ColumnInfo(
            name=name,
            kind=kind,
            original_dtype=str(series.dtype),
            missing=len(ds.df),
            missing_ratio=1.0,
            distinct=0,
            description="手动新增",
        )
    )
    ds.touch()


def delete_columns(ds: Dataset, names) -> int:
    """删除指定列；不允许把列删光。"""
    wanted = [n for n in names if n in ds.df.columns]
    if not wanted:
        return 0
    if len(wanted) >= ds.df.shape[1]:
        raise ValueError("不能删除全部列")
    ds.df.drop(columns=wanted, inplace=True)
    ds.columns = [c for c in ds.columns if c.name not in wanted]
    if ds.index_col in wanted:
        ds.index_col = None
    if ds.group_col in wanted:
        ds.group_col = None
    ds.touch()
    return len(wanted)

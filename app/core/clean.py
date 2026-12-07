"""数据清洗：缺失值填补、按缺失率删列、按列删除含缺失的行。

界面里的「数据清洗」对话框只是这些选项的外壳；真正的处理放在这里，
方便用脚本直接测试，也保证"清洗后的 Dataset"和"从文件加载的 Dataset"走同一套类型推断。
"""
from __future__ import annotations

from dataclasses import dataclass, field

import pandas as pd

from .io import (
    KIND_BOOLEAN,
    KIND_CATEGORY,
    KIND_NUMERIC,
    KIND_TEXT,
    Dataset,
    load_dataset_from_frame,
)

NUMERIC_FILLS = {"none": "不填补", "mean": "均值", "median": "中位数", "zero": "填 0"}
CATEGORY_FILLS = {"none": "不填补", "mode": "众数", "unknown": "填固定文字"}


@dataclass
class CleanOptions:
    """清洗选项。百分比都用 0-100 的数值，和界面输入一致。"""

    numeric_fill: str = "none"          # none | mean | median | zero
    category_fill: str = "none"         # none | mode | unknown
    drop_columns_over: float | None = None  # 缺失率超过该百分比的列整列删除
    drop_rows_in: list[str] = field(default_factory=list)  # 在这些列上含缺失的行整行删除
    unknown_label: str = "未知"


def missing_table(ds: Dataset) -> pd.DataFrame:
    """缺失值清单，只列有缺失的列，按缺失率从高到低。"""
    rows = []
    total = max(len(ds.df), 1)
    for c in ds.columns:
        missing = int(ds.df[c.name].isna().sum())
        if missing == 0:
            continue
        rows.append(
            {
                "列名": c.name,
                "类型": c.kind,
                "缺失数": missing,
                "缺失率": f"{missing / total:.1%}",
            }
        )
    table = pd.DataFrame(rows, columns=["列名", "类型", "缺失数", "缺失率"])
    if table.empty:
        return table
    return table.sort_values("缺失数", ascending=False).reset_index(drop=True)


def clean_dataset(ds: Dataset, options: CleanOptions) -> Dataset:
    """按选项生成一份新的 Dataset；原 Dataset 不被修改。

    处理顺序：删高缺失列 → 删含缺失行 → 填补。删行放在填补前，
    这样"只统计真实缺失、不把填出来的值又删掉"的口径才一致。
    """
    df = ds.df.copy()
    total_rows = len(df)
    notes: list[str] = []

    if options.drop_columns_over is not None:
        threshold = float(options.drop_columns_over)
        ratios = df.isna().mean() * 100
        drop = [c for c in df.columns if ratios[c] > threshold]
        if drop:
            df = df.drop(columns=drop)
            shown = "、".join(map(str, drop[:6])) + ("…" if len(drop) > 6 else "")
            notes.append(f"删除缺失率 > {threshold:g}% 的列 {len(drop)} 个：{shown}")

    rows_cols = [c for c in options.drop_rows_in if c in df.columns]
    if rows_cols:
        before = len(df)
        df = df.dropna(subset=rows_cols)
        dropped = before - len(df)
        if dropped:
            notes.append(f"删除在所选 {len(rows_cols)} 列上含缺失的行 {dropped} 行")

    filled: dict[str, int] = {}
    for c in df.columns:
        if not df[c].isna().any():
            continue
        kind = ds.info(c).kind if c in ds.names else KIND_TEXT
        if kind == KIND_NUMERIC and options.numeric_fill != "none":
            col = pd.to_numeric(df[c], errors="coerce")
            if options.numeric_fill == "mean":
                value = float(col.mean())
            elif options.numeric_fill == "median":
                value = float(col.median())
            else:
                value = 0.0
            if pd.notna(value):
                filled[c] = int(col.isna().sum())
                df[c] = col.fillna(value)
        elif kind in (KIND_CATEGORY, KIND_BOOLEAN, KIND_TEXT) and options.category_fill != "none":
            if options.category_fill == "mode":
                counts = df[c].dropna()
                if counts.empty:
                    continue
                value = counts.mode().iat[0]
            else:
                value = options.unknown_label
            filled[c] = int(df[c].isna().sum())
            df[c] = df[c].fillna(value)

    if filled:
        shown = "、".join(map(str, list(filled)[:6])) + ("…" if len(filled) > 6 else "")
        notes.append(f"填补 {len(filled)} 列的缺失值：{shown}")

    if df.empty:
        if df.shape[1] == 0:
            raise ValueError("所有列都被删除了，请放宽缺失率阈值")
        raise ValueError("清洗后没有剩余数据行，请放宽删除条件")

    base_source = ds.source.replace("（已清洗）", "")
    new = load_dataset_from_frame(df, source=base_source + "（已清洗）")
    new.group_col = ds.group_col if ds.group_col in new.names else None
    new.index_col = ds.index_col if ds.index_col in new.names else None
    new.warnings = list(ds.warnings) + notes
    if not notes:
        new.warnings.append("未勾选任何清洗操作，数据保持不变")
    if len(df) != total_rows:
        new.warnings.append(f"行数 {total_rows:,} → {len(df):,}")
    return new

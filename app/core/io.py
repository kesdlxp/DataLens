"""数据接入层：格式嗅探、列类型自动推断、数据字典。

设计原则：不假设任何列名。所有下游模块只看 ColumnInfo.kind，
因此换成老师给的任何表格都不需要改分析代码。
"""
from __future__ import annotations

import glob
import os
from dataclasses import dataclass, field
from typing import Optional

import numpy as np
import pandas as pd

ENCODINGS = ["utf-8-sig", "utf-8", "gbk", "gb18030", "latin-1"]

KIND_NUMERIC = "numeric"
KIND_CATEGORY = "category"
KIND_DATETIME = "datetime"
KIND_BOOLEAN = "boolean"
KIND_TEXT = "text"
KIND_IDENTIFIER = "identifier"

KIND_LABEL = {
    KIND_NUMERIC: "数值",
    KIND_CATEGORY: "类别",
    KIND_DATETIME: "时间",
    KIND_BOOLEAN: "布尔",
    KIND_TEXT: "文本",
    KIND_IDENTIFIER: "标识",
}

# 名称里出现这些词的数值列，几乎一定是由标签派生出来的（如朴素贝叶斯后验概率、
# 模型预测值），进回归会造成标签泄漏，默认标红提示并排除出模型池。
LEAK_HINTS = ("naive_bayes", "predicted", "prediction", "predict_", "prob", "概率", "预测")


@dataclass
class ColumnInfo:
    name: str
    kind: str
    original_dtype: str
    missing: int
    missing_ratio: float
    distinct: int
    description: str = ""
    suspect: str = ""

    @property
    def is_numeric(self) -> bool:
        return self.kind == KIND_NUMERIC


@dataclass
class Dataset:
    """一份加载完成的数据 + 它的元信息。"""

    df: pd.DataFrame
    columns: list[ColumnInfo] = field(default_factory=list)
    source: str = ""
    warnings: list[str] = field(default_factory=list)
    index_col: Optional[str] = None
    group_col: Optional[str] = None

    # ---------- 便捷访问 ----------
    @property
    def names(self) -> list[str]:
        return list(self.df.columns)

    def info(self, name: str) -> ColumnInfo:
        for c in self.columns:
            if c.name == name:
                return c
        raise KeyError(name)

    def cols_of(self, *kinds: str) -> list[str]:
        return [c.name for c in self.columns if c.kind in kinds]

    @property
    def numeric_cols(self) -> list[str]:
        return self.cols_of(KIND_NUMERIC)

    @property
    def model_pool(self) -> list[str]:
        """可进回归的自变量：排除标识列与疑似泄漏列。"""
        return [c.name for c in self.columns if c.kind in (KIND_NUMERIC, KIND_CATEGORY, KIND_BOOLEAN) and not c.suspect]

    @property
    def suspect_cols(self) -> list[str]:
        return [c.name for c in self.columns if c.suspect]

    @property
    def binary_cols(self) -> list[str]:
        """只有两个取值的列，既可做分组变量也可做 Logistic 的因变量。"""
        return [c.name for c in self.columns if c.distinct == 2 and c.kind in (KIND_CATEGORY, KIND_BOOLEAN, KIND_NUMERIC)]

    @property
    def category_cols(self) -> list[str]:
        return self.cols_of(KIND_CATEGORY, KIND_BOOLEAN)

    @property
    def datetime_cols(self) -> list[str]:
        return self.cols_of(KIND_DATETIME)

    @property
    def shape_text(self) -> str:
        return f"{self.df.shape[0]:,} 行 × {self.df.shape[1]} 列"

    def summary_frame(self) -> pd.DataFrame:
        """给界面表格用的数据字典。"""
        rows = []
        for c in self.columns:
            s = self.df[c.name]
            if c.kind == KIND_NUMERIC:
                ns = pd.to_numeric(s, errors="coerce")
                rng = f"{_fmt(ns.min())} ~ {_fmt(ns.max())}"
                central = f"中位数 {_fmt(ns.median())}"
            elif c.kind == KIND_DATETIME:
                ts = pd.to_datetime(s, errors="coerce")
                rng = f"{_fmt(ts.min())} ~ {_fmt(ts.max())}"
                central = ""
            else:
                top = s.dropna()
                rng = f"{c.distinct} 个取值"
                central = f"众数 {top.mode().iat[0]}" if len(top) else ""
            rows.append(
                {
                    "列名": c.name,
                    "类型": KIND_LABEL[c.kind],
                    "原始类型": c.original_dtype,
                    "缺失": c.missing,
                    "缺失率": f"{c.missing_ratio:.1%}",
                    "取值数": c.distinct,
                    "范围": rng,
                    "集中趋势": central,
                    "备注": c.suspect,
                }
            )
        return pd.DataFrame(rows)


def _fmt(v) -> str:
    if v is None or (isinstance(v, float) and np.isnan(v)):
        return "—"
    if isinstance(v, (int, np.integer)):
        return f"{int(v):,}"
    if isinstance(v, (float, np.floating)):
        av = abs(v)
        if av >= 1e5 or (0 < av < 1e-3):
            return f"{v:.3g}"
        return f"{v:.4g}"
    return str(v)


def _classify(series: pd.Series) -> str:
    if series.empty:
        return KIND_TEXT
    if pd.api.types.is_bool_dtype(series):
        return KIND_BOOLEAN
    if pd.api.types.is_datetime64_any_dtype(series):
        return KIND_DATETIME
    if pd.api.types.is_numeric_dtype(series):
        # 数值但只有很少个离散取值 -> 当作类别更合适（如年份编码的等级）
        u = series.dropna().unique()
        n = max(len(series), 1)
        if len(u) == 0:
            return KIND_TEXT
        # 几乎每行都不同的数值列 = 主键/编号，进回归毫无意义（如"客户id"）
        if len(u) / n > 0.98 and series.dtype.kind in "iu" and abs(float(np.nanmean(u))) > 1e4:
            return KIND_IDENTIFIER
        if len(u) <= 6 and series.dtype.kind in "iu":
            return KIND_CATEGORY
        return KIND_NUMERIC
    if pd.api.types.is_object_dtype(series) or pd.api.types.is_string_dtype(series):
        ss = series.dropna().astype(str)
        if ss.empty:
            return KIND_TEXT
        if ss.nunique() / max(len(ss), 1) < 0.05 and ss.nunique() < 200:
            return KIND_CATEGORY
        parsed = pd.to_datetime(ss.head(400), errors="coerce")
        if parsed.notna().mean() > 0.85:
            return KIND_DATETIME
        nums = pd.to_numeric(ss.head(400), errors="coerce")
        if nums.notna().mean() > 0.9:
            return KIND_NUMERIC
        if ss.str.len().mean() < 40:
            return KIND_CATEGORY
        return KIND_TEXT
    return KIND_TEXT


def to_datetime_robust(series: pd.Series) -> pd.Series:
    """跨文件/跨来源的表格里日期格式经常混用（2003/4/28 与 2003-04-28），
    pandas 3 会按第一个元素的格式解析并把其余置为 NaT，所以这里显式走 mixed。"""
    s = series.astype(str) if series.dtype == object or str(series.dtype).startswith("string") else series
    for kw in ({"format": "mixed"}, {"dayfirst": False}, {}):
        try:
            out = pd.to_datetime(s, errors="coerce", **kw)
        except (TypeError, ValueError):
            continue
        if len(out) and out.notna().mean() > 0.9:
            return out
    return pd.to_datetime(s, errors="coerce", format="mixed")


def _read_table(path: str) -> pd.DataFrame:
    ext = os.path.splitext(path)[1].lower()
    if ext in (".xlsx", ".xlsm", ".xls"):
        try:
            return pd.read_excel(path)
        except ImportError as e:  # pragma: no cover
            raise RuntimeError(f"读取 Excel 需要 openpyxl/xlrd：{e}") from e
    if ext == ".json":
        return pd.read_json(path)
    last_err: Optional[Exception] = None
    for enc in ENCODINGS:
        try:
            return pd.read_csv(path, encoding=enc)
        except (UnicodeDecodeError, ValueError) as e:
            last_err = e
    raise RuntimeError(f"无法解析该文件：{last_err}")


def load_dataset(path: str) -> Dataset:
    """加载任意 CSV/Excel/JSON，返回带元信息的 Dataset。"""
    if not os.path.exists(path):
        raise FileNotFoundError(path)
    raw = _read_table(path)
    warnings: list[str] = []

    if raw.shape[0] == 0:
        raise ValueError("文件读到了但没有数据行")

    # 去掉全空列
    empty_cols = [c for c in raw.columns if raw[c].isna().all()]
    if empty_cols:
        raw = raw.drop(columns=empty_cols)
        warnings.append(f"已忽略全空列：{', '.join(map(str, empty_cols))}")

    # 统一列名为字符串
    raw.columns = [str(c).strip() for c in raw.columns]

    # 尝试把被读成字符串的数值/时间列转回原生类型
    columns: list[ColumnInfo] = []
    n_rows = max(len(raw), 1)
    for name in raw.columns:
        s = raw[name]
        kind = _classify(s)
        if kind == KIND_NUMERIC and not pd.api.types.is_numeric_dtype(s):
            s = pd.to_numeric(s, errors="coerce")
            raw[name] = s
        elif kind == KIND_DATETIME and not pd.api.types.is_datetime64_any_dtype(s):
            raw[name] = to_datetime_robust(s)
        elif kind in (KIND_CATEGORY, KIND_TEXT, KIND_IDENTIFIER):
            if kind == KIND_CATEGORY or (kind == KIND_IDENTIFIER and not pd.api.types.is_numeric_dtype(s)):
                raw[name] = s.astype(str).replace({"nan": pd.NA, "None": pd.NA})
            s = raw[name]
        missing = int(s.isna().sum())
        low = name.lower()
        suspect = "由标签派生的概率/预测列，进回归会造成标签泄漏" if any(h in low for h in LEAK_HINTS) else ""
        if kind == KIND_IDENTIFIER:
            suspect = suspect or "取值几乎逐行唯一，判定为编号/主键，不作为分析变量"
        columns.append(
            ColumnInfo(
                name=name,
                kind=kind,
                original_dtype=str(raw[name].dtype),
                missing=missing,
                missing_ratio=missing / n_rows,
                distinct=int(raw[name].nunique(dropna=True)),
                suspect=suspect,
            )
        )

    flagged = [c.name for c in columns if c.suspect]
    if flagged:
        warnings.append("已自动排除的列：" + "、".join(flagged[:6]) + ("…" if len(flagged) > 6 else ""))

    # 若恰好有一列时间且唯一递增，作为默认索引列
    dt_cols = [c.name for c in columns if c.kind == KIND_DATETIME]
    index_col = dt_cols[0] if len(dt_cols) == 1 else None

    return Dataset(
        df=raw,
        columns=columns,
        source=os.path.abspath(path),
        warnings=warnings,
        index_col=index_col,
    )


def load_folder(folder: str, pattern: str = "*.csv", group_col: str = "数据来源", max_files: int = 300) -> Dataset:
    """把同结构的多个文件（如按股票分文件的日线数据）合并成一个面板数据集。

    文件名（去掉扩展名）写进 group_col 列，作为分组对比与分组建模的键。
    文件数超过 max_files 时等间隔抽样，避免一次性把内存吃满。
    """
    files: list[str] = []
    for pat in ("*.csv", "*.CSV", "*.xlsx", "*.XLSX", "*.xls", "*.XLS"):
        files += glob.glob(os.path.join(folder, "**", pat), recursive=True)
    files = sorted(set(files))
    files = [f for f in files if os.path.isfile(f) and os.path.getsize(f) < 200 * 1024 * 1024]
    if not files:
        raise FileNotFoundError(f"目录里没有可读取的数据文件：{folder}")
    note_sample = ""
    if len(files) > max_files:
        step = int(np.ceil(len(files) / max_files))
        note_sample = f"共 {len(files)} 个文件，按每 {step} 个抽 1 个载入 {len(files[::step])} 个"
        files = files[::step]
    frames = []
    skipped = []
    for f in files:
        try:
            one = _read_table(f)
        except Exception:
            skipped.append(os.path.basename(f))
            continue
        one[group_col] = os.path.splitext(os.path.basename(f))[0]
        frames.append(one)
    if not frames:
        raise RuntimeError("所有文件都读取失败")
    big = pd.concat(frames, ignore_index=True, sort=False)
    if skipped:
        ds = load_dataset_from_frame(big, source=folder + f"（{len(frames)} 个文件）")
        ds.group_col = group_col
        ds.warnings.append(f"跳过无法读取的文件 {len(skipped)} 个")
        return ds
    ds = load_dataset_from_frame(big, source=folder + f"（{len(frames)} 个文件）")
    ds.group_col = group_col
    if note_sample:
        ds.warnings.append(note_sample)
    return ds


def load_dataset_from_frame(df: pd.DataFrame, source: str = "") -> Dataset:
    """对已经拿到的 DataFrame 走一遍与 load_dataset 相同的类型推断流程。"""
    tmp = source if source.endswith(".csv") else os.path.join(os.getcwd(), "_inline_.csv")
    holder = Dataset(df=df)
    # 复用列推断逻辑：把 DataFrame 包一层临时对象再逐列分类
    columns: list[ColumnInfo] = []
    df = df.copy()
    df.columns = [str(c).strip() for c in df.columns]
    # 合并多个文件时，字段数不一致会补出整列空值（如某文件行尾多一个逗号），一并丢掉
    empty_cols = [c for c in df.columns if df[c].isna().all()]
    if empty_cols:
        df = df.drop(columns=empty_cols)
    n_rows = max(len(df), 1)
    for name in df.columns:
        s = df[name]
        kind = _classify(s)
        if kind == KIND_NUMERIC and not pd.api.types.is_numeric_dtype(s):
            df[name] = pd.to_numeric(s, errors="coerce")
        elif kind == KIND_DATETIME and not pd.api.types.is_datetime64_any_dtype(s):
            df[name] = to_datetime_robust(s)
        elif kind in (KIND_CATEGORY, KIND_TEXT) or (kind == KIND_IDENTIFIER and not pd.api.types.is_numeric_dtype(s)):
            df[name] = df[name].astype(str).replace({"nan": pd.NA, "None": pd.NA})
        s = df[name]
        low = str(name).lower()
        suspect = "由标签派生的概率/预测列，进回归会造成标签泄漏" if any(h in low for h in LEAK_HINTS) else ""
        if kind == KIND_IDENTIFIER:
            suspect = suspect or "取值几乎逐行唯一，判定为编号/主键，不作为分析变量"
        columns.append(
            ColumnInfo(
                name=name,
                kind=kind,
                original_dtype=str(df[name].dtype),
                missing=int(s.isna().sum()),
                missing_ratio=int(s.isna().sum()) / n_rows,
                distinct=int(df[name].nunique(dropna=True)),
                suspect=suspect,
            )
        )
    dt_cols = [c.name for c in columns if c.kind == KIND_DATETIME]
    holder.df = df
    holder.columns = columns
    holder.source = source
    holder.index_col = dt_cols[0] if len(dt_cols) == 1 else None
    holder.warnings = holder.warnings or []
    flagged = [c.name for c in columns if c.suspect]
    if flagged:
        holder.warnings.append("已自动排除的列：" + "、".join(flagged[:6]))
    if empty_cols:
        holder.warnings.append(f"已忽略整列为空的列 {len(empty_cols)} 个：{', '.join(map(str, empty_cols[:4]))}")
    return holder


def make_demo_dataset(path: str, n: int = 720, seed: int = 20261204) -> pd.DataFrame:
    """生成一份结构上足够典型的演示数据（含时间/类别/多量级数值/污染点）。

    真实数据到手后这个函数就不再是主路径，只是开发和答辩时的备用样例。
    """
    rng = np.random.default_rng(seed)
    dates = pd.date_range("2023-01-01", periods=n, freq="D")
    t = np.arange(n)
    seasonal = 12 * np.sin(2 * np.pi * t / 365)
    promo = rng.choice([0, 1], n, p=[0.8, 0.2]).astype(float)
    temp = 16 + 12 * np.sin(2 * np.pi * (t - 100) / 365) + rng.normal(0, 2.5, n)
    price = 19.9 + 0.02 * seasonal + rng.normal(0, 0.5, n)
    # 销售额：趋势 + 季节 + 促销跳变 + 气温 + 价格弹性，再叠一层小噪声
    base = 180 + 0.06 * t + seasonal + 45 * promo + 2.5 * (temp - 16) - 12 * (price - 19.9)
    sales = np.maximum(base, 5) * (1 + rng.normal(0, 0.035, n))
    ads = np.maximum(3 + promo * rng.uniform(1.5, 4, n) + rng.normal(0, 0.8, n), 0.1)
    visitors = sales * rng.normal(0.9, 0.04, n) + ads * 40
    channels = rng.choice(["线上", "门店", "分销"], n, p=[0.5, 0.35, 0.15])
    regions = rng.choice(["华北", "华东", "华南"], n, p=[0.3, 0.45, 0.25])

    df = pd.DataFrame(
        {
            "日期": dates,
            "渠道": channels,
            "区域": regions,
            "销售额": np.round(sales, 2),
            "访客数": np.round(visitors, 0).astype(int),
            "广告投入": np.round(ads * 1000, 1),
            "客单价": np.round(price, 2),
            "气温": np.round(temp, 1),
            "促销": promo.astype(int),
        }
    )
    # 注入异常值与缺失
    bad = rng.choice(n, 9, replace=False)
    df.loc[bad, "销售额"] = df.loc[bad, "销售额"] * rng.uniform(2.5, 4.0, len(bad))
    miss = rng.choice(n, 25, replace=False)
    df.loc[miss, "客单价"] = np.nan
    os.makedirs(os.path.dirname(path), exist_ok=True)
    df.to_csv(path, index=False, encoding="utf-8-sig")
    return df

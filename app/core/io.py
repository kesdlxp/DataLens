"""数据接入层：格式嗅探、列类型自动推断、数据字典。

设计原则：不假设任何列名。所有下游模块只看 ColumnInfo.kind，
因此换成老师给的任何表格都不需要改分析代码。
"""
from __future__ import annotations

import glob
import os
import uuid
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

_TRUE_TOKENS = {"1", "true", "是", "yes", "y", "t", "真"}
_FALSE_TOKENS = {"0", "false", "否", "no", "n", "f", "假"}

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
    # 每次加载/派生都生成新 id，供模型结果缓存判断"是不是同一份数据"
    uid: str = field(default_factory=lambda: uuid.uuid4().hex)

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
                    "备注": "；".join(x for x in (c.suspect, c.description) if x),
                }
            )
        return pd.DataFrame(rows)

    def touch(self) -> None:
        """数据内容被就地修改后换一个 uid，让按"同一份数据"缓存的模型结果失效。"""
        self.uid = uuid.uuid4().hex

    def set_kind(self, name: str, kind: str) -> list[str]:
        """手动覆盖某列的分析类型，返回给界面显示的提示。

        只做类型转换与元信息更新，不增删行；转换后整列为空时抛 ValueError，
        让界面提示"这列转不了"而不是悄悄变成一列空值。
        """
        if kind not in KIND_LABEL:
            raise ValueError(f"未知的列类型：{kind}")
        info = self.info(name)
        if info.kind == kind:
            return []
        s = self.df[name]
        notes: list[str] = []

        if kind == KIND_NUMERIC:
            if pd.api.types.is_datetime64_any_dtype(s):
                raise ValueError("时间列不能直接改为数值；如需按时间建模，请先生成时序派生列")
            try:
                converted = pd.to_numeric(s, errors="coerce")
            except (TypeError, ValueError) as e:
                raise ValueError("这一列不能直接改为数值（时间列请先做派生或外部转换）") from e
            lost = int(converted.isna().sum() - s.isna().sum())
            if converted.notna().sum() == 0 and s.notna().sum() > 0:
                raise ValueError("这一列没有能转换成数值的内容")
            if lost > 0:
                notes.append(f"{lost} 个无法解析的值已置为缺失")
            self.df[name] = converted
        elif kind == KIND_DATETIME:
            converted = to_datetime_robust(s)
            lost = int(converted.isna().sum() - s.isna().sum())
            if converted.notna().sum() == 0 and s.notna().sum() > 0:
                raise ValueError("这一列没有能转换成日期的内容")
            if lost > 0:
                notes.append(f"{lost} 个无法解析的值已置为缺失")
            self.df[name] = converted
        elif kind == KIND_BOOLEAN:
            self.df[name] = _to_bool_series(s, notes)
        else:  # category / text / identifier 都按字符串处理
            self.df[name] = _as_clean_str(s)

        new = self.df[name]
        info.kind = kind
        info.missing = int(new.isna().sum())
        info.missing_ratio = info.missing / max(len(self.df), 1)
        info.distinct = int(new.nunique(dropna=True))
        info.original_dtype = str(new.dtype)
        info.description = f"手动设为{KIND_LABEL[kind]}"
        # 用户手动指定后不再按"编号/主键"自动排除，但标签泄漏的警告保留
        info.suspect = ""
        if any(h in name.lower() for h in LEAK_HINTS):
            info.suspect = "由标签派生的概率/预测列，进回归会造成标签泄漏"
        if self.index_col == name and kind != KIND_DATETIME:
            self.index_col = None
        if self.group_col == name and kind not in (KIND_CATEGORY, KIND_BOOLEAN, KIND_TEXT):
            self.group_col = None
        self.touch()
        notes.append(f"「{name}」已改为{KIND_LABEL[kind]}")
        return notes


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
        parsed = pd.to_datetime(ss.head(400), errors="coerce", format="mixed")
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


def _as_clean_str(s: pd.Series) -> pd.Series:
    """类别/文本列统一成可读字符串，并把字面量缺失标记还原成真正的缺失值。"""
    return s.astype(str).replace({"nan": pd.NA, "None": pd.NA, "<NA>": pd.NA})


def _to_bool_series(s: pd.Series, notes: list[str]) -> pd.Series:
    """把 1/0、是/否、true/false 等常见写法转成可空布尔列。"""
    if pd.api.types.is_bool_dtype(s):
        return s.astype("boolean")
    if pd.api.types.is_numeric_dtype(s):
        mapped = s.map(lambda v: True if v == 1 else False if v == 0 else pd.NA)
    else:
        text = s.astype(str).str.strip().str.lower()
        mapped = text.map(lambda v: True if v in _TRUE_TOKENS else False if v in _FALSE_TOKENS else pd.NA)
    unknown = int((mapped.isna() & s.notna()).sum())
    if mapped.notna().sum() == 0 and s.notna().sum() > 0:
        raise ValueError("这一列没有能识别的真假值（支持 1/0、是/否、true/false）")
    if unknown:
        notes.append(f"{unknown} 个无法识别的值已置为缺失")
    return mapped.astype("boolean")


def _infer_frame(df: pd.DataFrame) -> tuple[pd.DataFrame, list[ColumnInfo], list[str]]:
    """统一的列类型推断：规范化列名、丢弃全空列、还原数值/时间、标记可疑列。

    `load_dataset` 与 `load_dataset_from_frame` 共用这一个入口，保证"从文件读"
    和"从内存 DataFrame 来"两条路径产出的列元信息完全一致。
    """
    df = df.copy()
    df.columns = [str(c).strip() for c in df.columns]

    warnings: list[str] = []
    # 合并多个文件时，字段数不一致会补出整列空值（如某文件行尾多一个逗号），一并丢掉
    empty_cols = [c for c in df.columns if df[c].isna().all()]
    if empty_cols:
        df = df.drop(columns=empty_cols)
        warnings.append(f"已忽略全空列：{', '.join(map(str, empty_cols))}")

    columns: list[ColumnInfo] = []
    n_rows = max(len(df), 1)
    for name in df.columns:
        kind = _classify(df[name])
        if kind == KIND_NUMERIC and not pd.api.types.is_numeric_dtype(df[name]):
            df[name] = pd.to_numeric(df[name], errors="coerce")
        elif kind == KIND_DATETIME and not pd.api.types.is_datetime64_any_dtype(df[name]):
            df[name] = to_datetime_robust(df[name])
        elif kind in (KIND_CATEGORY, KIND_TEXT) or (
            kind == KIND_IDENTIFIER and not pd.api.types.is_numeric_dtype(df[name])
        ):
            df[name] = _as_clean_str(df[name])

        s = df[name]
        low = str(name).lower()
        suspect = "由标签派生的概率/预测列，进回归会造成标签泄漏" if any(h in low for h in LEAK_HINTS) else ""
        if kind == KIND_IDENTIFIER:
            suspect = suspect or "取值几乎逐行唯一，判定为编号/主键，不作为分析变量"
        missing = int(s.isna().sum())
        columns.append(
            ColumnInfo(
                name=str(name),
                kind=kind,
                original_dtype=str(s.dtype),
                missing=missing,
                missing_ratio=missing / n_rows,
                distinct=int(s.nunique(dropna=True)),
                suspect=suspect,
            )
        )

    flagged = [c.name for c in columns if c.suspect]
    if flagged:
        shown = "、".join(flagged[:6]) + ("…" if len(flagged) > 6 else "")
        warnings.append("已自动排除的列：" + shown)
    return df, columns, warnings


def _default_index_col(columns: list[ColumnInfo]) -> Optional[str]:
    """恰好只有一列时间时，默认把它当时间轴。"""
    dt_cols = [c.name for c in columns if c.kind == KIND_DATETIME]
    return dt_cols[0] if len(dt_cols) == 1 else None


def load_dataset(path: str) -> Dataset:
    """加载任意 CSV/Excel/JSON，返回带元信息的 Dataset。"""
    if not os.path.exists(path):
        raise FileNotFoundError(path)
    raw = _read_table(path)
    if raw.shape[0] == 0:
        raise ValueError("文件读到了但没有数据行")
    df, columns, warnings = _infer_frame(raw)
    return Dataset(
        df=df,
        columns=columns,
        source=os.path.abspath(path),
        warnings=warnings,
        index_col=_default_index_col(columns),
    )


DATA_FILE_PATTERNS = ("*.csv", "*.CSV", "*.xlsx", "*.XLSX", "*.xls", "*.XLS")
MAX_FILE_BYTES = 200 * 1024 * 1024


def _folder_files(folder: str, max_files: int) -> tuple[list[str], str]:
    """列出目录下可读的数据文件；超过上限时等间隔抽样，并返回一句提示。"""
    files: list[str] = []
    for pat in DATA_FILE_PATTERNS:
        files += glob.glob(os.path.join(folder, "**", pat), recursive=True)
    files = sorted({f for f in files if os.path.isfile(f) and os.path.getsize(f) < MAX_FILE_BYTES})
    if not files:
        raise FileNotFoundError(f"目录里没有可读取的数据文件：{folder}")
    if len(files) <= max_files:
        return files, ""
    step = int(np.ceil(len(files) / max_files))
    kept = files[::step]
    return kept, f"共 {len(files)} 个文件，按每 {step} 个抽 1 个载入 {len(kept)} 个"


def load_folder(folder: str, group_col: str = "数据来源", max_files: int = 300) -> Dataset:
    """把同结构的多个文件（如按股票分文件的日线数据）合并成一个面板数据集。

    文件名（去掉扩展名）写进 group_col 列，作为分组对比与分组建模的键。
    文件数超过 max_files 时等间隔抽样，避免一次性把内存吃满。
    """
    files, note_sample = _folder_files(folder, max_files)
    frames = []
    skipped: list[str] = []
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
    ds = load_dataset_from_frame(big, source=folder + f"（{len(frames)} 个文件）")
    ds.group_col = group_col
    if skipped:
        ds.warnings.append(f"跳过无法读取的文件 {len(skipped)} 个")
    if note_sample:
        ds.warnings.append(note_sample)
    return ds


def load_dataset_from_frame(df: pd.DataFrame, source: str = "") -> Dataset:
    """对已经拿到的 DataFrame 走一遍与 load_dataset 相同的类型推断流程。"""
    df, columns, warnings = _infer_frame(df)
    return Dataset(
        df=df,
        columns=columns,
        source=source,
        warnings=warnings,
        index_col=_default_index_col(columns),
    )


def demo_frame(n: int = 720, seed: int = 20261204) -> pd.DataFrame:
    """生成一份结构上足够典型的演示数据（含时间/类别/多量级数值/污染点）。

    纯函数，不落盘；真实数据到手后它只是开发和答辩时的备用样例。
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
    return df


def make_demo_dataset(path: str, n: int = 720, seed: int = 20261204) -> pd.DataFrame:
    """生成演示数据并写入 path（供「载入演示数据」与自检脚本使用）。"""
    df = demo_frame(n=n, seed=seed)
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    df.to_csv(path, index=False, encoding="utf-8-sig")
    return df

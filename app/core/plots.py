"""图表构建层：每个函数返回一个 matplotlib Figure，供界面嵌入或导出。"""
from __future__ import annotations

import os

os.environ.setdefault("QT_API", "PySide6")

import numpy as np
import pandas as pd
import matplotlib

matplotlib.use("qtagg")
from matplotlib.figure import Figure  # noqa: E402
from scipy import stats as sps  # noqa: E402

from . import stats as st  # noqa: E402
from . import tvm  # noqa: E402

# ---------- 统一视觉规范 ----------
INK = "#1f2937"
MUTED = "#6b7280"
GRID = "#e5e7eb"
PALETTE = ["#2563eb", "#f97316", "#059669", "#c026d3", "#dc2626", "#0891b2", "#65a30d", "#7c3aed"]
BG = "#ffffff"

matplotlib.rcParams.update(
    {
        "figure.facecolor": BG,
        "axes.facecolor": BG,
        "savefig.facecolor": BG,
        "axes.edgecolor": GRID,
        "axes.labelcolor": INK,
        "text.color": INK,
        "xtick.color": MUTED,
        "ytick.color": MUTED,
        "axes.grid": True,
        "grid.color": GRID,
        "grid.linewidth": 0.7,
        "axes.spines.top": False,
        "axes.spines.right": False,
        "font.size": 9.5,
        "axes.titlesize": 11.5,
        "axes.titleweight": "bold",
        "legend.frameon": False,
        "axes.unicode_minus": False,
    }
)
_zh = ["PingFang SC", "Heiti SC", "Microsoft YaHei", "SimHei", "Noto Sans CJK SC", "Arial"]
matplotlib.rcParams["font.sans-serif"] = _zh


def _fig(w=8.4, h=4.6, rows=1, cols=1, **kw) -> tuple[Figure, object]:
    f = Figure(figsize=(w, h), layout="constrained")
    axes = np.asarray(f.subplots(rows, cols, **kw), dtype=object)
    axes = np.squeeze(axes)
    if axes.ndim == 0:
        return f, axes.item()
    if axes.size == 1:
        return f, axes[0]
    return f, axes


def _title(ax, t, sub=None):
    """两行标题：副标题写进标题本身，布局系统会为它留位置，不会压到数据。"""
    if sub:
        ax.set_title(f"{t}\n{sub}", loc="left", pad=6, fontsize=10.2)
    else:
        ax.set_title(t, loc="left", pad=8)


def _tidy_dates(ax, n=6):
    """时间轴刻度太密时抽稀并旋转，避免标签互相压住。"""
    import matplotlib.dates as mdates

    ax.xaxis.set_major_locator(mdates.AutoDateLocator(minticks=3, maxticks=n))
    ax.xaxis.set_major_formatter(mdates.ConciseDateFormatter(ax.xaxis.get_major_locator()))
    for lbl in ax.get_xticklabels():
        lbl.set_fontsize(8.5)


def _corr_heatmap(ax, corr: pd.DataFrame, labels: list[str], rotation: float = 45, value_size: float = 7.5):
    """相关矩阵热力图：总览页与对比页共用，避免两份网格/配色代码走样。"""
    im = ax.imshow(corr.values, vmin=-1, vmax=1, cmap="RdBu_r")
    ax.set_xticks(range(len(labels)), labels, rotation=rotation, ha="right", fontsize=8)
    ax.set_yticks(range(len(labels)), labels, fontsize=8)
    ax.grid(False)
    for i in range(len(labels)):
        for j in range(len(labels)):
            v = corr.values[i, j]
            if np.isfinite(v):
                ax.text(j, i, f"{v:.2f}", ha="center", va="center", fontsize=value_size,
                        color="white" if abs(v) > 0.6 else INK)
    return im


# ================= 总览 =================
def plot_overview(df: pd.DataFrame, kinds: dict, max_small: int = 6) -> Figure:
    num = [c for c in df.columns if kinds.get(c) == "numeric"][:max_small]
    miss = {c: int(df[c].isna().sum()) for c in df.columns}
    f, axes = _fig(9.6, 6.4, 2, 2)
    (a1, a2), (a3, a4) = axes

    missing_cols = {k: v for k, v in miss.items() if v > 0}
    if missing_cols:
        a1.barh(list(missing_cols)[-12:], list(missing_cols.values())[-12:], color=PALETTE[0])
    else:
        a1.text(0.5, 0.5, "无缺失值", ha="center", va="center", transform=a1.transAxes, color=MUTED)
        a1.set_xticks([]), a1.set_yticks([])
    _title(a1, "缺失值分布", f"共 {len(missing_cols)} 列存在缺失")

    cats = [c for c in df.columns if kinds.get(c) in ("category", "boolean")]
    if cats:
        c = cats[0]
        vc = df[c].astype(str).value_counts().head(8)
        a2.pie(vc.values, labels=vc.index, autopct="%1.0f%%", colors=PALETTE, textprops={"fontsize": 9},
               wedgeprops={"width": 0.42, "edgecolor": "white"})
        a2.grid(False)
        _title(a2, f"类别构成：{c}")
    else:
        a2.axis("off")
        _title(a2, "无类别列")

    if num:
        im = _corr_heatmap(a3, df[num].corr(numeric_only=True), num, rotation=40)
        f.colorbar(im, ax=a3, fraction=0.046, pad=0.03)
        _title(a3, "数值列相关矩阵")
    else:
        a3.axis("off")

    if num:
        for i, c in enumerate(num[:4]):
            s = pd.to_numeric(df[c], errors="coerce").dropna()
            a4.plot(s.values, lw=1.1, color=PALETTE[i], label=c)
            a4.set_yscale("log") if s.min() > 0 else None
        a4.legend(fontsize=8, ncols=2)
        _title(a4, "数值列走势预览（按行序）")
    return f


# ================= 单变量观察 =================
def plot_trend(x: pd.Series, band: pd.DataFrame, col: str, is_time: bool, outliers: pd.Series | None,
               title: str = "变化情况") -> Figure:
    f, axes = _fig(9.2, 5.0, 2, 1, sharex=True, height_ratios=[2.2, 1])
    a1, a2 = axes[0], axes[1]
    xs = pd.to_datetime(x) if is_time else x
    a1.plot(xs, band["y"], color=MUTED, lw=0.9, alpha=0.85, label=col)
    a1.plot(xs, band["mean"], color=PALETTE[0], lw=2.0, label="滑动均值")
    a1.fill_between(xs, band["lower"], band["upper"], color=PALETTE[0], alpha=0.12, label="±2σ 带")
    if outliers is not None:
        ov = pd.to_numeric(band["y"], errors="coerce")
        mask = outliers.to_numpy(bool)
        a1.scatter(xs[mask], ov[mask], s=26, color=PALETTE[5], zorder=5, label="异常点")
    _title(a1, f"{title}：{col}")
    a1.legend(fontsize=8, ncols=4, loc="upper left", framealpha=0.92, edgecolor=GRID)

    dev = (pd.to_numeric(band["y"], errors="coerce") - band["mean"])
    a2.plot(xs, dev, color=PALETTE[2], lw=1.0)
    a2.axhline(0, color=GRID, lw=1)
    _title(a2, "相对滑动均值的偏离（看趋势拐点与异常）")
    if is_time:
        _tidy_dates(a1)
        _tidy_dates(a2)
    return f


def plot_distribution(s: pd.Series, col: str, bounds: tuple[float, float] | None, desc: dict) -> Figure:
    f, axes = _fig(9.2, 4.4, 1, 2, width_ratios=[2.2, 1])
    a1, a2 = axes[0], axes[1]
    v = s.dropna()
    a1.hist(v, bins=min(60, max(12, int(np.sqrt(len(v))))), color=PALETTE[0], alpha=0.75, density=True)
    try:
        # KDE 随样本量增长很快；超过 5000 点时抽样画形状，视觉上无差别
        sample = v if len(v) <= 5000 else v.sample(5000, random_state=0)
        sample.astype(float).plot.kde(ax=a1, color=PALETTE[1], lw=1.8, grid=False)
    except Exception:
        pass
    lo, hi = float(v.min()), float(v.max())
    pad = (hi - lo) * 0.04 or abs(hi) * 0.05 or 1.0
    # KDE 会在数据边界外继续外推，导致横轴出现 -5000 这种 GDP/价格根本不可能的取值。
    # 轴范围裁到实际数据区间；非负数据不下探到负数。
    x_lo = max(lo - pad, 0.0) if lo >= 0 else lo - pad
    x_hi = hi + pad
    a1.set_xlim(x_lo, x_hi)
    a2.set_ylim(x_lo, x_hi)
    bound_note = ""
    if bounds and np.isfinite(bounds[0]) and np.isfinite(bounds[1]):
        if bounds[0] < x_lo or bounds[1] > x_hi:
            bound_note = f"　判据边界 [{bounds[0]:.4g}, {bounds[1]:.4g}] 超出数据范围"
    if bounds and np.isfinite(bounds[0]):
        for b in (bounds[0], bounds[1]):
            if x_lo <= b <= x_hi:
                a1.axvline(b, color=PALETTE[5], ls="--", lw=1.2)
        a1.plot([], [], color=PALETTE[5], ls="--", lw=1.2, label="异常判据边界")
        a1.legend(fontsize=8)
    _title(a1, f"分布与范围：{col}",
           f"P5={desc.get('P5', float('nan')):.4g}  中位数={desc.get('中位数', float('nan')):.4g}  "
           f"P95={desc.get('P95', float('nan')):.4g}{bound_note}")

    bp = a2.boxplot(v, vert=True, patch_artist=True, widths=0.45,
                    flierprops={"marker": "o", "ms": 4, "mfc": PALETTE[5], "mec": PALETTE[5]})
    for b in bp["boxes"]:
        b.set(facecolor="#eff6ff", edgecolor=PALETTE[0])
    for m in bp["medians"]:
        m.set(color=PALETTE[1], lw=2)
    a2.set_xticks([])
    _title(a2, "箱线图")
    return f


def _cat_label(v) -> str:
    """类别刻度标签：数字保留数值格式，文本原样显示（截断防溢出）。"""
    if isinstance(v, (int, float, np.integer, np.floating)) and not isinstance(v, bool):
        return f"{v:g}"
    return str(v)[:14]


def _numeric_index(counts: pd.Series) -> np.ndarray | None:
    """类别取值能安全转成数值时返回数组，否则 None。

    文本类别（渠道/性别）没有数值顺序，异常判据边界对它没有意义，
    必须整段跳过，而不是 to_numpy(float) 直接抛错。
    """
    try:
        arr = counts.index.to_numpy(dtype=float)
    except (TypeError, ValueError):
        return None
    return arr if arr.size and np.isfinite(arr).all() else None


def plot_value_counts(s: pd.Series, col: str, bounds: tuple[float, float] | None = None) -> Figure:
    """离散列：按取值画频数条形图，数值型类别再叠加异常判据边界。"""
    counts = s.dropna().value_counts().sort_index()
    f, a = _fig(9.2, 3.8)
    if counts.empty:
        a.text(0.5, 0.5, "无有效数据", ha="center", va="center", transform=a.transAxes, color=MUTED)
        return f
    xs = np.arange(len(counts))
    vals = counts.to_numpy(float)
    idx_num = _numeric_index(counts)
    use_bounds = bounds is not None and np.isfinite(bounds[0]) and idx_num is not None
    bad = np.zeros(len(counts), dtype=bool)
    if use_bounds:
        bad = (idx_num < bounds[0]) | (idx_num > bounds[1])
    colors = [PALETTE[5] if flag else PALETTE[0] for flag in bad]
    a.bar(xs, vals, color=colors, alpha=0.85, width=0.72)
    for i, v in enumerate(vals):
        a.text(i, v, f"{int(v):,}", ha="center", va="bottom", fontsize=8, color=INK)
    a.set_xticks(xs, [_cat_label(v) for v in counts.index])
    a.set_ylabel("记录数")
    a.set_ylim(0, max(vals.max() * 1.15, 1) if len(vals) else 1)
    if use_bounds:
        for bound in bounds:
            pos = np.searchsorted(idx_num, float(bound)) - 0.5
            a.axvline(pos, color=PALETTE[5], ls="--", lw=1.2)
        n_out = int(vals[bad].sum()) if len(vals) else 0
        sub = f"{len(counts)} 种取值，共 {int(vals.sum()):,} 个非空；判据外 {n_out} 个（青色高亮，与页签②异常点同色）"
    elif bounds is not None and idx_num is None:
        sub = f"{len(counts)} 种文本取值，共 {int(vals.sum()):,} 个非空；文本类别无数值顺序，不叠加异常判据"
    else:
        sub = f"{len(counts)} 种取值，共 {int(vals.sum()):,} 个非空"
    _title(a, f"取值频数：{col}", sub)
    return f


def plot_discrete_sequence(x: pd.Series, s: pd.Series, col: str, is_time: bool,
                           outliers: pd.Series | None = None) -> Figure:
    """离散列：按行序/时间看取值如何跳动（加轻微抖动避免点重叠），右侧配箱线图。"""
    frame = pd.DataFrame({"x": x, "y": s}).dropna()
    f, axes = _fig(9.2, 4.2, 1, 2, width_ratios=[2.6, 1])
    a1, a2 = axes
    if frame.empty:
        a1.text(0.5, 0.5, "无有效数据", ha="center", va="center", transform=a1.transAxes, color=MUTED)
        a2.axis("off")
        return f
    xs = pd.to_datetime(frame["x"]) if is_time else frame["x"]
    ys = pd.to_numeric(frame["y"], errors="coerce")
    code_labels = None
    if ys.isna().all() and frame["y"].notna().any():
        # 文本类别：pd.to_numeric 会全变 NaN，画出来是一张只有抖动的空图。
        # 按取值编码成 1..k，并把刻度还原成原始文本。
        cats = sorted(pd.unique(frame["y"].dropna().astype(str)))
        mapping = {c: i + 1 for i, c in enumerate(cats)}
        ys = frame["y"].astype(str).map(mapping).astype(float)
        code_labels = {v: k for k, v in mapping.items()}
    jitter = pd.Series(((np.arange(len(frame)) % 5) - 2) * 0.06, index=frame.index)
    if outliers is not None:
        mask = outliers.reindex(frame.index).fillna(False).astype(bool)
    else:
        mask = pd.Series(False, index=frame.index)
    a1.scatter(xs[~mask], ys[~mask] + jitter[~mask], s=14, color=PALETTE[0], alpha=0.55,
               edgecolor="white", linewidth=0.3)
    if bool(mask.any()):
        a1.scatter(xs[mask], ys[mask] + jitter[mask], s=26, color=PALETTE[5], zorder=5, label="异常点")
        a1.legend(fontsize=8, loc="upper left")
    ticks = sorted(pd.unique(ys.dropna()))
    if ticks:
        a1.set_yticks(ticks)
        if code_labels:
            a1.set_yticklabels([code_labels[t] for t in ticks])
        a1.set_ylim(min(ticks) - 0.9, max(ticks) + 0.9)
    a1.set_ylabel(col)
    _title(a1, "按行序的取值（抖动显示）", "离散列没有连续趋势，看点在哪些取值上聚集与跳变")
    if is_time:
        _tidy_dates(a1)

    if code_labels:
        # 文本类别被编码成 1..k，中位数/四分位对编码没有意义，不画箱线图
        a2.axis("off")
        _title(a2, "箱线图不适用", "文本取值的编码大小是人为指定的，中位数等统计量无意义")
    else:
        bp = a2.boxplot(ys.dropna(), vert=True, patch_artist=True, widths=0.45,
                        flierprops={"marker": "o", "ms": 4, "mfc": PALETTE[5], "mec": PALETTE[5]})
        for box in bp["boxes"]:
            box.set(facecolor="#eff6ff", edgecolor=PALETTE[0])
        for median in bp["medians"]:
            median.set(color=PALETTE[1], lw=2)
        a2.set_xticks([])
        _title(a2, "箱线图")
    return f


def plot_range_profile(s: pd.Series, col: str) -> Figure:
    """范围与百分位剖面。"""
    v = s.dropna().astype(float)
    f, a = _fig(9.2, 3.4)
    ps = np.arange(1, 100)
    a.plot(ps, np.percentile(v, ps), color=PALETTE[0], lw=2)
    a.fill_between([0, 100], v.quantile(0.25), v.quantile(0.75), color=PALETTE[0], alpha=0.1, label="IQR 区间")
    a.axhline(v.median(), color=PALETTE[1], ls="--", lw=1.2, label="中位数")
    a.set_xlabel("百分位 (%)")
    a.set_ylabel(col)
    a.legend(fontsize=8.5)
    _title(a, f"百分位剖面：{col}", f"极差 {v.max()-v.min():.4g}，90% 的数据落在 {v.quantile(0.05):.4g} ~ {v.quantile(0.95):.4g}")
    return f


# ================= 对比分析 =================
def plot_group_compare(df: pd.DataFrame, col: str, by: str, kind: str = "box") -> Figure:
    df = df[df[by].notna()]
    groups = sorted(df[by].astype(str).unique())[:12]
    data = [pd.to_numeric(df.loc[df[by].astype(str) == g, col], errors="coerce").dropna().values for g in groups]
    f, a = _fig(9.2, 4.6)
    if kind == "violin":
        parts = a.violinplot(data, showmeans=True, widths=0.85)
        for i, pc in enumerate(parts["bodies"]):
            pc.set_facecolor(PALETTE[i % len(PALETTE)])
            pc.set_alpha(0.55)
        parts["cmeans"].set_color(INK)
    elif kind == "bar":
        means = [np.mean(d) if len(d) else np.nan for d in data]
        sds = [np.std(d, ddof=1) if len(d) > 1 else 0 for d in data]
        a.bar(groups, means, yerr=sds, capsize=4, color=PALETTE[: len(groups)], alpha=0.85)
    else:
        bp = a.boxplot(data, tick_labels=groups, patch_artist=True,
                       flierprops={"marker": "+", "ms": 6, "mew": 1, "mec": MUTED})
        for i, b in enumerate(bp["boxes"]):
            b.set(facecolor=PALETTE[i % len(PALETTE)] + "22", edgecolor=PALETTE[i % len(PALETTE)], lw=1.3)
        for m in bp["medians"]:
            m.set(color=INK, lw=1.8)
    a.set_ylabel(col)
    _title(a, f"分组对比：{col} × {by}", "箱体=四分位区间，须=1.5×IQR")
    return f


def plot_column_compare(df: pd.DataFrame, cols: list[str], x: pd.Series | None, is_time: bool, how: str) -> Figure:
    # 注意：热力图的坐标范围不能和折线图共享 x 轴，否则日期轴会被改写成 0..n
    f, axes = _fig(9.2, 6.6, 3, 1, height_ratios=[1.9, 1.9, 1.6])
    a1, a2, a3 = axes[0], axes[1], axes[2]
    xs = pd.to_datetime(x) if (is_time and x is not None) else (x if x is not None else np.arange(len(df)))
    for i, c in enumerate(cols[:8]):
        s = pd.to_numeric(df[c], errors="coerce")
        a1.plot(xs, s, lw=1.4, color=PALETTE[i % len(PALETTE)], label=c)
        a2.plot(xs, st.normalize(s, how), lw=1.4, color=PALETTE[i % len(PALETTE)], label=c)
    a1.legend(fontsize=8, ncols=min(len(cols), 4), loc="upper left", framealpha=0.92, edgecolor=GRID)
    _title(a1, "原始量级对比", "量级差异大时看不出结构")
    _title(a2, f"归一化后对比（{how}）", "把不同量纲放到同一尺度上比较形态")
    a2.legend(fontsize=8, ncols=min(len(cols), 4), loc="upper left", framealpha=0.92, edgecolor=GRID)
    if is_time:
        _tidy_dates(a1)
        _tidy_dates(a2)

    sub = df[cols].apply(pd.to_numeric, errors="coerce")
    _corr_heatmap(a3, sub.corr(), cols)
    _title(a3, "相关矩阵")
    return f


def plot_period_compare(pc: pd.DataFrame, col: str, mode: str) -> Figure:
    f, axes = _fig(9.2, 5.2, 2, 1, sharex=True, height_ratios=[1.6, 1])
    a1, a2 = axes[0], axes[1]
    p = pc["period"]
    a1.plot(p, pc[col], marker="o", ms=4, color=PALETTE[0], lw=1.6, label=f"{col} 均值")
    a1.plot(p, pc["对比基期"], ls="--", color=MUTED, lw=1.2, label=mode + "基期")
    _title(a1, f"时间聚合与{mode}")
    a1.legend(fontsize=8, framealpha=0.92, edgecolor=GRID)
    colors = [PALETTE[2] if (r or 0) >= 0 else PALETTE[5] for r in pc["变化率"].fillna(0)]
    # 日频数据可能上千个柱子，逐根绘制会慢到几秒；点数多时改用折线
    if len(pc) > 500:
        a2.plot(p, pc["变化率"] * 100, color=PALETTE[3], lw=1.0)
    else:
        a2.bar(p, pc["变化率"] * 100, color=colors, alpha=0.85)
    a2.axhline(0, color=INK, lw=0.8)
    a2.set_ylabel("变化率 (%)")
    _title(a2, f"{mode}变化率")
    _tidy_dates(a1)
    _tidy_dates(a2)
    return f


# ================= 回归建模 =================
def _robust_ylim(y: pd.Series, curve: pd.DataFrame | None) -> tuple[float, float]:
    """聚焦主分布的纵轴范围：用 P1/P99 而不是全极值，避免少数离群点把曲线压扁。"""
    v = pd.to_numeric(y, errors="coerce").dropna()
    lo, hi = float(v.quantile(0.01)), float(v.quantile(0.99))
    if curve is not None:
        lo = min(lo, float(curve["lo"].min()))
        hi = max(hi, float(curve["hi"].max()))
    pad = (hi - lo) * 0.06 or abs(hi) * 0.05 or 1.0
    return lo - pad, hi + pad


def plot_fit(model, scatter: pd.DataFrame, x_col: str, y_col: str, view: str = "focus") -> Figure:
    """拟合图。view: focus=聚焦主分布（默认）| full=含全部离群点 | log=对数纵轴。

    返回的 Figure 上带 clipped_note，说明有多少点被画到了边界。
    """
    f, axes = _fig(6.6, 6.6, 2, 1)
    a1, a2 = axes[0], axes[1]
    clipped_note = ""
    if model.curve is None:
        yv = pd.to_numeric(scatter[y_col], errors="coerce")
        fitv = model.residual["fitted"].to_numpy()
        a1.scatter(fitv, yv.to_numpy(), s=18, color=PALETTE[0], alpha=0.5, edgecolor="white", linewidth=0.4)
        lim = [min(np.nanmin(fitv), np.nanmin(yv)), max(np.nanmax(fitv), np.nanmax(yv))]
        a1.plot(lim, lim, color=PALETTE[1], lw=1.6, ls="--", label="理想 45° 线")
        a1.set_xlabel("模型拟合值")
        a1.set_ylabel(y_col)
        _title(a1, "实际值 vs 拟合值", model.equation[:52])
        a1.legend(fontsize=8)
    else:
        x = pd.to_numeric(scatter[x_col], errors="coerce")
        y = pd.to_numeric(scatter[y_col], errors="coerce")
        a1.scatter(x, y, s=18, color=MUTED, alpha=0.5, edgecolor="white", linewidth=0.4, label="样本点")
        a1.fill_between(model.curve["x"], model.curve["lo"], model.curve["hi"], color=PALETTE[0], alpha=0.15,
                        label="95% 置信带")
        a1.plot(model.curve["x"], model.curve["fit"], color=PALETTE[0], lw=2.2, label="拟合曲线")
        a1.set_xlabel(x_col)
        a1.set_ylabel(y_col + ("（对数轴）" if view == "log" else ""))
        _title(a1, f"{model.name}拟合", model.equation[:52])
        a1.legend(fontsize=8, loc="upper left", framealpha=0.92, edgecolor=GRID)
        if view == "log":
            if (pd.to_numeric(y, errors="coerce").dropna() > 0).all() and (model.curve["fit"] > 0).all():
                a1.set_yscale("log")
                clipped_note = "对数轴下幂函数近似直线，曲线与点带同处一套尺度"
            else:
                view = "focus"  # 有非正值不能取对数，退回聚焦
        if view == "focus":
            lo, hi = _robust_ylim(y, model.curve)
            out = (y < lo) | (y > hi)
            a1.set_ylim(lo, hi)
            if int(out.sum()):
                # 被裁掉的点用三角标在边界上，明确告诉用户"这里还有 N 个点"
                yy = np.where(y[out] > hi, hi, lo)
                a1.scatter(x[out], yy, marker="^" , s=42, color=PALETTE[5], zorder=6,
                           edgecolor="white", linewidth=0.6, label=f"超出显示范围 {int(out.sum())} 点")
                a1.legend(fontsize=8, loc="upper left", framealpha=0.92, edgecolor=GRID)
                clipped_note = f"另有 {int(out.sum())} 个极端点画在边界上（判据见页签②）"
        elif view == "full":
            a1.set_ylim(_robust_ylim(y, None)[0] * 0.9, float(pd.to_numeric(y, errors="coerce").max()) * 1.02)

    r = model.residual
    if r is not None:
        q = r["resid"].quantile([0.01, 0.99])
        a2.scatter(r["fitted"], r["resid"], s=16, color=PALETTE[3], alpha=0.55)
        a2.axhline(0, color=INK, lw=0.9)
        a2.axhspan(float(q.iloc[0]), float(q.iloc[1]), color=PALETTE[3], alpha=0.06)
        a2.set_xlabel("拟合值")
        a2.set_ylabel("残差")
        _title(a2, "残差 vs 拟合值", "随机散布在 0 附近 = 模型合理")
    fig_note = clipped_note
    f.clipped_note = fig_note          # 供界面写进说明面板
    return f


def plot_validation(model) -> Figure:
    f, axes = _fig(6.6, 6.6, 2, 1)
    a1, a2 = axes[0], axes[1]
    r = model.residual
    if r is not None:
        res = r["resid"].dropna().astype(float)
        (osm, osr), (slope, intercept, r_) = sps.probplot(res, dist="norm")
        a1.scatter(osm, osr, s=16, color=PALETTE[0], alpha=0.6)
        a1.plot(osm, slope * osm + intercept, color=PALETTE[1], lw=1.6)
        a1.set_xlabel("理论分位数")
        a1.set_ylabel("残差分位数")
        _title(a1, "残差 Q-Q 图", f"贴合直线=近似正态（Shapiro p={model.diagnostics.get('shapiro_p', float('nan')):.3g}）")

    m = model.metrics
    labels = ["R²", "调整 R²", "CV R²"]
    vals = [m.get("r2_level", m.get("r2", np.nan)), m.get("adj_r2", np.nan), m.get("cv_r2", np.nan)]
    a2.barh(labels, vals, color=[PALETTE[0], PALETTE[1], PALETTE[2]], alpha=0.85)
    a2.set_xlim(0, 1)
    for i, v in enumerate(vals):
        if np.isfinite(v):
            a2.text(min(v, 0.97), i, f" {v:.3f}", va="center", fontsize=9, color=INK)
    a2.set_xlabel("")
    _title(a2, "拟合优度与复杂度",
           f"RMSE={m.get('rmse_level', m.get('rmse', float('nan'))):.4g}　AIC={m.get('aic', float('nan')):.1f}　"
           f"BIC={m.get('bic', float('nan')):.1f}　参数={m.get('params', 0)}")
    return f


def plot_equation_rank(results: list) -> Figure:
    f, a = _fig(9.2, 0.42 * len(results) + 1.9)
    names, r2s, cvs = [], [], []
    for m in results[:12]:
        names.append(f"{m.equation[:64]}  [{','.join(m.predictors)}]")
        r2s.append(m.metrics.get("r2_level", m.metrics.get("r2", np.nan)))
        cvs.append(m.metrics.get("cv_r2", m.metrics.get("r2", np.nan)))
    y = np.arange(len(names))
    a.barh(y - 0.19, r2s, height=0.36, color=PALETTE[0], alpha=0.85, label="R²")
    a.barh(y + 0.19, cvs, height=0.36, color=PALETTE[2], alpha=0.85, label="交叉验证 R²")
    a.set_yticks(y, names, fontsize=7.6)
    a.invert_yaxis()
    a.set_xlim(0, 1)
    a.legend(fontsize=8.5)
    _title(a, "候选关系方程排序", "R² 高但交叉验证 R² 明显下降 = 过拟合，应降级选择")
    return f


def plot_logit_validation(model) -> Figure:
    """二分类模型验证：ROC 与混淆矩阵（两栏，避免在窄面板里挤成三行）。"""
    f, axes = _fig(7.6, 3.6, 1, 2, width_ratios=[1.3, 1])
    a1, a2 = axes[0], axes[1]
    m = model.metrics
    roc = model.roc
    if roc is not None:
        a1.plot(roc["fpr"], roc["tpr"], color=PALETTE[0], lw=2)
        a1.fill_between(roc["fpr"], roc["tpr"], color=PALETTE[0], alpha=0.12)
        a1.plot([0, 1], [0, 1], ls="--", color=MUTED, lw=1, label="随机猜测 AUC=0.5")
        ks = roc.loc[roc["ks"].idxmax()]
        a1.scatter([ks["fpr"]], [ks["tpr"]], color=PALETTE[5], zorder=5,
                   label=f"KS 点 ({ks['fpr']:.2f}, {ks['tpr']:.2f})")
        a1.set_xlabel("假正率 FPR")
        a1.set_ylabel("真正率 TPR")
        a1.legend(fontsize=7.5, loc="lower right", framealpha=0.92, edgecolor=GRID)
        _title(a1, "ROC 曲线",
               f"训练 AUC={m.get('auc', float('nan')):.3f}　CV AUC={m.get('cv_auc', float('nan')):.3f}　KS={m.get('ks', float('nan')):.3f}")

    conf = model.confusion
    if conf is not None:
        vals = conf.to_numpy(float)
        a2.imshow(vals, cmap="Blues")
        a2.set_xticks(range(conf.shape[1]), conf.columns, fontsize=8)
        a2.set_yticks(range(conf.shape[0]), conf.index, fontsize=8)
        a2.grid(False)
        total = vals.sum() or 1
        for i in range(vals.shape[0]):
            for j in range(vals.shape[1]):
                a2.text(j, i, f"{int(vals[i, j]):,}\n({vals[i, j]/total:.1%})", ha="center", va="center",
                        fontsize=8.5, color="white" if vals[i, j] > vals.max() * 0.6 else INK)
        _title(a2, "混淆矩阵（阈值 0.5）",
               f"准确率={m.get('accuracy', float('nan')):.1%}　Brier={m.get('brier', float('nan')):.4f}")
    return f


def plot_odds(model) -> Figure:
    """优势比森林图：多元 Logistic 的"拟合图"位置用它更 informative。"""
    rows = [c for c in model.coef if c.term != "截距"]
    # 面板高度有限，只展示 |z| 最大的 8 项，并把冗长的独热标签压缩到 18 字符
    rows = sorted(rows, key=lambda c: -abs(c.t))[:8]
    f, a = _fig(6.6, max(2.6, 0.42 * len(rows) + 1.2))
    if not rows:
        return f
    ys = np.arange(len(rows))
    ors = np.array([np.exp(c.value) for c in rows])
    los = np.array([np.exp(c.value - 1.96 * c.std_err) for c in rows])
    his = np.array([np.exp(c.value + 1.96 * c.std_err) for c in rows])
    for i, r in enumerate(rows):
        col = PALETTE[2] if r.p < 0.05 else MUTED
        a.plot([los[i], his[i]], [ys[i], ys[i]], color=col, lw=1.4, solid_capstyle="butt")
        a.plot([los[i], los[i]], [ys[i] - 0.12, ys[i] + 0.12], color=col, lw=1.2)
        a.plot([his[i], his[i]], [ys[i] - 0.12, ys[i] + 0.12], color=col, lw=1.2)
    a.scatter(ors, ys, c=[PALETTE[2] if r.p < 0.05 else MUTED for r in rows], s=34, zorder=5)
    a.axvline(1, color=PALETTE[5], ls="--", lw=1.2)
    a.set_yticks(ys, [short(r.term) for r in rows], fontsize=8)
    a.set_xscale("symlog", linthresh=0.01)
    a.invert_yaxis()
    a.set_xlabel("优势比 OR = exp(系数)（对数刻度）")
    _title(a, "优势比与 95% 置信区间", "绿色=参数显著(p<0.05)；区间跨过 1 即不显著")
    return f


def short(term: str, n: int = 20) -> str:
    """独热项标签太长，森林图里改成"取值｜列名"的紧凑写法。"""
    if "=" in term:
        col, lvl = term.split("=", 1)
        return f"{lvl[:12]}｜{col[:8]}"
    return term[:n]


# ================= 货币时间价值 =================
def plot_tvm_convergence(table, cc_value: float) -> Figure:
    f, a = _fig(6.8, 4.2)
    x = np.arange(len(table))
    labels = list(table["计息方式"])
    vals = table["终值 FV"].to_numpy()
    a.bar(x, vals, color=PALETTE[0], alpha=0.85)
    a.axhline(cc_value, color=PALETTE[5], ls="--", lw=1.4, label=f"连续复利极限 {cc_value:.2f}")
    for i, v in enumerate(vals):
        a.text(i, v, f"{v:.2f}", ha="center", va="bottom", fontsize=7.5, color=INK)
    a.set_xticks(x, labels, rotation=20, ha="right", fontsize=8)
    a.set_ylim(min(vals) * 0.98, max(cc_value, vals.max()) * 1.03)
    a.set_ylabel("终值 FV")
    a.legend(fontsize=8.5)
    _title(a, "复利频数 → 终值", "同一名义年利率下频数越大终值越高，极限即连续复利")
    return f


def plot_loan_schedule(schedule: pd.DataFrame, title: str) -> Figure:
    f, axes = _fig(7.4, 6.2, 2, 1, height_ratios=[1.4, 1])
    a1, a2 = axes[0], axes[1]
    k = schedule["期次"].to_numpy()
    a1.bar(k, schedule["本金"], color=PALETTE[0], alpha=0.85, label="偿还本金")
    a1.bar(k, schedule["利息"], bottom=schedule["本金"], color=PALETTE[1], alpha=0.85, label="偿还利息")
    a1.set_xlabel("期次")
    a1.set_ylabel("当期还款额")
    a1.legend(fontsize=8.5)
    _title(a1, title, "利息占比逐期下降 = 前期主要在付息")
    a2.plot(k, schedule["期末余额"], color=PALETTE[3], lw=1.8, label="剩余本金")
    a2.fill_between(k, schedule["期末余额"], alpha=0.12, color=PALETTE[3])
    a2.set_xlabel("期次")
    a2.set_ylabel("剩余本金")
    a2.legend(fontsize=8.5)
    _title(a2, "本金偿还轨迹")
    return f


def plot_npv_curve(cf, r_lo: float, r_hi: float, irr_value) -> Figure:
    rs = np.linspace(r_lo, r_hi, 300)
    vals = [tvm.npv(cf, float(r)) for r in rs]
    f, a = _fig(6.8, 4.4)
    a.plot(rs * 100, vals, color=PALETTE[0], lw=2)
    a.axhline(0, color=INK, lw=0.9)
    a.fill_between(rs * 100, vals, 0, where=np.array(vals) > 0, color=PALETTE[2], alpha=0.15, label="NPV>0 项目可接受")
    a.fill_between(rs * 100, vals, 0, where=np.array(vals) <= 0, color=PALETTE[5], alpha=0.15, label="NPV<0 项目应拒绝")
    if irr_value is not None:
        a.axvline(irr_value * 100, color=PALETTE[1], ls="--", lw=1.5)
        a.scatter([irr_value * 100], [0], color=PALETTE[1], zorder=6, s=45)
        a.annotate(f"IRR = {irr_value*100:.2f}%", (irr_value * 100, 0), textcoords="offset points",
                   xytext=(8, 12), fontsize=9, color=PALETTE[1], fontweight="bold")
    a.set_xlabel("贴现率 (%)")
    a.set_ylabel("净现值 NPV")
    a.legend(fontsize=8.5)
    _title(a, "NPV 随贴现率的变化", "NPV 曲线与横轴的交点就是内部收益率")
    return f


def plot_duration_profile(weights: pd.DataFrame, dur: float, mod: float) -> Figure:
    f, axes = _fig(7.0, 4.4, 1, 2, width_ratios=[1.6, 1])
    a1, a2 = axes[0], axes[1]
    x = weights["时间(年)"].to_numpy()
    a1.bar(x, weights["现金流"], color=PALETTE[0], alpha=0.55, label="现金流")
    a1.bar(x - 0.14, weights["现值"], width=0.28, color=PALETTE[2], alpha=0.9, label="现值")
    a1.plot(x, weights["现值占比"] * weights["现金流"].max(), "o-", color=PALETTE[1], lw=1.4, ms=5,
            label="现值占比（右轴形状）")
    a1.axvline(dur, color=PALETTE[5], ls="--", lw=1.5, label=f"麦考利久期 {dur:.3f} 年")
    a1.set_xlabel("期次（年）")
    a1.legend(fontsize=7.8)
    _title(a1, "现金流、现值与久期", "久期=以现值占比为权重的时间加权平均，即回收成本的平均时间")
    a2.bar(x, weights["时间(年)"] * weights["现值"], color=PALETTE[4], alpha=0.8)
    a2.set_xlabel("期次（年）")
    a2.set_ylabel("t × 现值")
    _title(a2, f"久期分子分解\n修正久期 = {mod:.3f}")
    return f


def plot_returns(price: pd.Series, simple: pd.Series, logret: pd.Series) -> Figure:
    f, axes = _fig(7.4, 6.4, 3, 1, height_ratios=[1.3, 1, 1])
    a1, a2, a3 = axes[0], axes[1], axes[2]
    x = np.arange(len(price))
    a1.plot(x, price.to_numpy(), color=PALETTE[0], lw=1.4)
    a1.set_ylabel("价格")
    _title(a1, "价格序列", f"区间 {price.iloc[0]:.2f} → {price.iloc[-1]:.2f}")
    a2.plot(x[1:], simple.dropna().to_numpy() * 100, color=PALETTE[1], lw=1.0, label="简单收益率 %")
    a2.plot(x[1:], logret.dropna().to_numpy() * 100, color=PALETTE[2], lw=1.0, alpha=0.85, label="对数收益率 %")
    a2.axhline(0, color=INK, lw=0.8)
    a2.legend(fontsize=8)
    _title(a2, "两把尺子：简单收益 vs 对数收益", "对数收益多期可直接相加，简单收益必须连乘 (1+R)")
    a3.plot(x[1:], np.cumsum(logret.dropna().to_numpy()) * 100, color=PALETTE[3], lw=1.6, label="累计对数收益 %")
    a3b = a3.twinx()
    a3b.plot(x, (price / price.iloc[0]).to_numpy(), color=MUTED, lw=1.0, alpha=0.7, label="价格/期初")
    a3b.grid(False)
    a3.legend(fontsize=8, loc="upper left")
    _title(a3, "累计对数收益与归一化价格", "两条曲线应完全重合——这就是可加性的实证检验")
    return f


LIGHT = dict(bg="#ffffff", fg=INK, grid=GRID, muted=MUTED)
DARKP = dict(bg="#1d2026", fg="#e5e7eb", grid="#343a44", muted="#9ca3af")


def set_rc_theme(dark: bool) -> None:
    """让之后新建的 Figure 直接用当前主题的配色（同时更新模块级颜色常量）。"""
    global INK, MUTED, GRID
    pal = DARKP if dark else LIGHT
    INK, MUTED, GRID = pal["fg"], pal["muted"], pal["grid"]
    matplotlib.rcParams.update(
        {
            "figure.facecolor": pal["bg"],
            "axes.facecolor": pal["bg"],
            "savefig.facecolor": pal["bg"],
            "axes.edgecolor": pal["grid"],
            "axes.labelcolor": pal["fg"],
            "text.color": pal["fg"],
            "xtick.color": pal["muted"],
            "ytick.color": pal["muted"],
            "grid.color": pal["grid"],
            "legend.labelcolor": pal["fg"],
        }
    )


def restyle_figure(fig, dark: bool) -> None:
    """把已画好的 Figure 换到另一套配色，避免深色界面里嵌着一块白板。

    只重染"跟着主题走"的元素；热力图里为对比度手动设过的白色文字保持原样。
    """
    pal = DARKP if dark else LIGHT
    fig.set_facecolor(pal["bg"])
    for ax in fig.axes:
        ax.set_facecolor(pal["bg"])
        ax.title.set_color(pal["fg"])
        ax.xaxis.label.set_color(pal["fg"])
        ax.yaxis.label.set_color(pal["fg"])
        for lbl in list(ax.get_xticklabels()) + list(ax.get_yticklabels()):
            lbl.set_color(pal["muted"])
        for spine in ax.spines.values():
            spine.set_color(pal["grid"])
        ax.tick_params(colors=pal["muted"])
        for line in list(ax.get_xgridlines()) + list(ax.get_ygridlines()):
            line.set_color(pal["grid"])
        for t in ax.texts:
            c = t.get_color()
            # 不能拿"当前主题常量"去比：切主题时常量已经变过了，要按两套已知色值判断
            if c in (LIGHT["fg"], DARKP["fg"]):
                t.set_color(pal["fg"])
            elif c in (LIGHT["muted"], DARKP["muted"]):
                t.set_color(pal["muted"])
        leg = ax.get_legend()
        if leg is not None:
            frame = leg.get_frame()
            frame.set_facecolor(pal["bg"])
            frame.set_edgecolor(pal["grid"])
            for txt in leg.get_texts():
                txt.set_color(pal["fg"])

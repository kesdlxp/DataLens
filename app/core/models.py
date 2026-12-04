"""回归建模内核：候选模型族、拟合、诊断、变量选择、关系方程输出。

全部模型都是"对参数线性"的形式（含经变量变换后线性的指数/幂/对数），
因此用最小二乘 + 解析协方差矩阵即可得到参数的 t 检验与置信带，
不需要额外的重型依赖。
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Callable, Optional

import numpy as np
import pandas as pd
from scipy import stats as sps

from .io import Dataset


# ---------------- 数据结构 ----------------
@dataclass
class CoefRow:
    term: str
    value: float
    std_err: float
    t: float
    p: float

    @property
    def significant(self) -> bool:
        return self.p < 0.05


@dataclass
class ModelResult:
    name: str
    family: str
    equation: str
    target: str
    predictors: list[str]
    coef: list[CoefRow]
    metrics: dict
    diagnostics: dict
    curve: Optional[pd.DataFrame] = None      # 单自变量时的拟合曲线 + 置信带
    residual: Optional[pd.DataFrame] = None    # 残差诊断点
    note: str = ""
    kind: str = "ols"                          # ols | logit
    roc: Optional[pd.DataFrame] = None         # 二分类：ROC 曲线
    confusion: Optional[pd.DataFrame] = None   # 二分类：混淆矩阵

    @property
    def score(self) -> float:
        return self.metrics.get("rank_score", self.metrics.get("cv_r2", self.metrics.get("r2", 0.0)))

    def headline_metrics(self) -> list[tuple[str, str]]:
        """按模型类型给出该展示的指标，界面直接渲染，避免把 AUC 和 R² 混在一列。"""
        m = self.metrics
        if self.kind == "logit":
            return [
                ("伪R²(McFadden)", f"{m.get('pseudo_r2', float('nan')):.3f}"),
                ("交叉验证AUC", f"{m.get('cv_auc', float('nan')):.3f}"),
                ("训练AUC", f"{m.get('auc', float('nan')):.3f}"),
                ("准确率", f"{m.get('accuracy', float('nan')):.1%}"),
                ("KS", f"{m.get('ks', float('nan')):.3f}"),
                ("Brier", f"{m.get('brier', float('nan')):.4f}"),
                ("参数数", str(m.get("params", 0))),
                ("AIC", f"{m.get('aic', float('nan')):.1f}"),
                ("BIC", f"{m.get('bic', float('nan')):.1f}"),
            ]
        return [
            ("R²(原始尺度)", f"{m.get('r2_level', m.get('r2', float('nan'))):.3f}"),
            ("调整R²", f"{m.get('adj_r2', float('nan')):.3f}"),
            ("交叉验证R²", f"{m.get('cv_r2', float('nan')):.3f}"),
            ("RMSE", f"{m.get('rmse_level', m.get('rmse', float('nan'))):.4g}"),
            ("参数数", str(m.get("params", 0))),
            ("AIC", f"{m.get('aic', float('nan')):.1f}"),
            ("BIC", f"{m.get('bic', float('nan')):.1f}"),
        ]

    def equation_frame(self) -> pd.DataFrame:
        return pd.DataFrame(
            [
                {
                    "项": c.term,
                    "系数": _sig(c.value),
                    "标准误": _sig(c.std_err),
                    "t 值": _sig(c.t),
                    "p 值": ("<1e-16" if c.p < 1e-16 else f"{c.p:.3g}"),
                    "显著性": "***" if c.p < 0.001 else "**" if c.p < 0.01 else "*" if c.p < 0.05 else "n.s.",
                }
                for c in self.coef
            ]
        )


def _sig(v, digits=4) -> float:
    if v is None or not np.isfinite(v):
        return float("nan")
    if v == 0:
        return 0.0
    return float(f"{v:.{digits}g}")


# ---------------- 模型族 ----------------
@dataclass
class Family:
    key: str
    label: str
    requires_positive_x: bool = False
    transform: Optional[Callable[[np.ndarray], np.ndarray]] = None  # -> 设计矩阵列（单自变量）
    template: str = ""

    def design_single(self, x: np.ndarray) -> np.ndarray:
        return self.transform(x)


SINGLE_FAMILIES: list[Family] = [
    Family("linear", "线性", template="y = {a:.4g} + {b:.4g}·x",
           transform=lambda x: np.column_stack([np.ones_like(x), x])),
    Family("poly2", "二次多项式", template="y = {a:.4g} + {b:.4g}·x + {c:.4g}·x²",
           transform=lambda x: np.column_stack([np.ones_like(x), x, x**2])),
    Family("poly3", "三次多项式", template="y = {a:.4g} + {b:.4g}·x + {c:.4g}·x² + {d:.4g}·x³",
           transform=lambda x: np.column_stack([np.ones_like(x), x, x**2, x**3])),
    Family("log", "对数", requires_positive_x=True, template="y = {a:.4g} + {b:.4g}·ln(x)",
           transform=lambda x: np.column_stack([np.ones_like(x), np.log(x)])),
    Family("sqrt", "平方根", requires_positive_x=True, template="y = {a:.4g} + {b:.4g}·√x",
           transform=lambda x: np.column_stack([np.ones_like(x), np.sqrt(x)])),
    Family("exp", "指数", requires_positive_x=True,
           template="y = {a:.4g}·exp({b:.4g}·x)",
           transform=lambda x: np.column_stack([np.ones_like(x), x])),
    Family("power", "幂函数", requires_positive_x=True, template="y = {a:.4g}·x^{b:.4g}",
           transform=lambda x: np.column_stack([np.ones_like(x), np.log(x)])),
]

FAMILY_BY_KEY = {f.key: f for f in SINGLE_FAMILIES}

LABELS = ["a", "b", "c", "d", "e", "f", "g"]


# ---------------- 拟合与诊断 ----------------
def _ols(X: np.ndarray, y: np.ndarray) -> dict:
    beta, *_ = np.linalg.lstsq(X, y, rcond=None)
    yhat = X @ beta
    resid = y - yhat
    n, k = X.shape
    dof = max(n - k, 1)
    sse = float(resid @ resid)
    sigma2 = sse / dof
    XtX_inv = np.linalg.pinv(X.T @ X)
    cov = sigma2 * XtX_inv
    se = np.sqrt(np.clip(np.diag(cov), 0, None))
    tvals = np.divide(beta, se, out=np.zeros_like(beta), where=se > 0)
    pvals = 2 * sps.t.sf(np.abs(tvals), dof)
    return dict(beta=beta, yhat=yhat, resid=resid, se=se, t=tvals, p=pvals, sigma2=sigma2, n=n, k=k, dof=dof)


def _metrics(fit: dict, y: np.ndarray) -> dict:
    beta, yhat, resid, n, k = fit["beta"], fit["yhat"], fit["resid"], fit["n"], fit["k"]
    sse = float(resid @ resid)
    mu = y.mean()
    sst = float(((y - mu) ** 2).sum())
    r2 = 1 - sse / sst if sst > 0 else float("nan")
    adj = 1 - (1 - r2) * (n - 1) / max(n - k, 1)
    rmse = float(np.sqrt(sse / n))
    mae = float(np.mean(np.abs(resid)))
    ll = -0.5 * n * (np.log(2 * np.pi * max(sse / n, 1e-300)) + 1)
    return {
        "n": n,
        "params": k,
        "r2": r2,
        "adj_r2": adj,
        "rmse": rmse,
        "mae": mae,
        "aic": 2 * k - 2 * ll,
        "bic": k * np.log(n) - 2 * ll,
        "cv_r2": float("nan"),
        "r2_level": r2,
        "rmse_level": rmse,
    }


def _diagnostics(fit: dict, y: np.ndarray, order_by_x: Optional[np.ndarray] = None) -> dict:
    resid, yhat, n = fit["resid"], fit["yhat"], fit["n"]
    d = {}
    r1, r2 = resid[:-1], resid[1:]
    denom = float(resid @ resid)
    d["durbin_watson"] = float(((r1 - r2) ** 2).sum() / denom) if denom else float("nan")
    try:
        d["shapiro_p"] = float(sps.shapiro(resid[: min(n, 500)]).pvalue)
    except Exception:
        d["shapiro_p"] = float("nan")
    d["jarque_bera_p"] = float(sps.jarque_bera(resid).pvalue)
    # 残差与拟合值的相关性 -> 越接近 0 说明无异方差趋势
    d["resid_fitted_corr"] = float(np.corrcoef(resid, yhat)[0, 1]) if np.std(yhat) > 0 else 0.0
    # Breusch-Pagan（简化版：resid² 对拟合值回归）
    X = np.column_stack([np.ones(n), yhat])
    z = resid**2
    bp = _ols(X, z)
    r2_bp = 1 - float(bp["resid"] @ bp["resid"]) / float(((z - z.mean()) ** 2).sum() or 1)
    d["bp_stat"] = float(n * r2_bp)
    d["bp_p"] = float(sps.chi2.sf(n * r2_bp, 1))
    if order_by_x is not None and len(order_by_x) == n:
        d["needs_sort_for_series"] = False
    return d


def _kfold_predict(transform: Callable[[np.ndarray], np.ndarray], X_raw: np.ndarray, y: np.ndarray, k: int = 5) -> Optional[np.ndarray]:
    """K 折交叉验证的样本外预测值（按原始尺度比较时用它算 R²）。"""
    n = len(y)
    if n < k * 4:
        return None
    idx = np.arange(n)
    rng = np.random.default_rng(0)
    rng.shuffle(idx)
    pred = np.full(n, np.nan)
    for f in np.array_split(idx, k):
        tr = np.setdiff1d(idx, f)
        try:
            beta, *_ = np.linalg.lstsq(transform(X_raw[tr]), y[tr], rcond=None)
            pred[f] = transform(X_raw[f]) @ beta
        except Exception:
            return None
    return pred


def _kfold_predict_matrix(X: np.ndarray, y: np.ndarray, k: int = 5) -> Optional[np.ndarray]:
    n = len(y)
    if n < k * 4 or X.shape[1] >= n // k:
        return None
    idx = np.arange(n)
    np.random.default_rng(0).shuffle(idx)
    pred = np.full(n, np.nan)
    for f in np.array_split(idx, k):
        tr = np.setdiff1d(idx, f)
        try:
            beta, *_ = np.linalg.lstsq(X[tr], y[tr], rcond=None)
            pred[f] = X[f] @ beta
        except Exception:
            return None
    return pred


def _kfold_r2(transform, X_raw: np.ndarray, y: np.ndarray, k: int = 5) -> float:
    pred = _kfold_predict(transform, X_raw, y, k)
    if pred is None:
        return float("nan")
    sst = float(((y - y.mean()) ** 2).sum())
    return 1 - float(((y - pred) ** 2).sum()) / sst if sst > 0 else float("nan")


def fit_single(ds: Dataset, y_col: str, x_col: str, family_key: str) -> Optional[ModelResult]:
    """单自变量、指定模型族的拟合。"""
    fam = FAMILY_BY_KEY[family_key]
    pair = ds.df[[y_col, x_col]].apply(pd.to_numeric, errors="coerce").dropna()
    if len(pair) < max(8, 3):
        return None
    x = pair[x_col].to_numpy(float)
    y = pair[y_col].to_numpy(float)
    if len(np.unique(x)) < 3:
        return None
    if fam.requires_positive_x and (x <= 0).any():
        return None

    log_space = family_key in ("exp", "power")
    if log_space and (y <= 0).any():
        return None  # 对数/幂模型要求 y 为正，涨跌幅这类有负值的列直接跳过
    yt = np.log(y) if log_space else y

    X = fam.design_single(x)
    fit = _ols(X, yt)
    m = _metrics(fit, yt)
    d = _diagnostics(fit, yt)

    # 对数模型的 R²/AIC 建立在 ln(y) 上，直接和线性模型比会虚高。
    # 这里额外给一套"原始尺度"指标用于跨模型族排序，并用 Duan smearing 校正回变换偏差。
    smear = float(np.mean(np.exp(fit["resid"]))) if log_space else 1.0
    yhat_level = np.exp(fit["yhat"]) * smear if log_space else fit["yhat"]
    resid_level = y - yhat_level
    sst = float(((y - y.mean()) ** 2).sum())
    m["r2_level"] = 1 - float(resid_level @ resid_level) / sst if sst > 0 else float("nan")
    m["rmse_level"] = float(np.sqrt(np.mean(resid_level**2)))
    pred_cv = _kfold_predict(fam.design_single, x, yt)
    if pred_cv is not None:
        pc = np.exp(pred_cv) * smear if log_space else pred_cv
        m["cv_r2"] = 1 - float(((y - pc) ** 2).sum()) / sst if sst > 0 else float("nan")
    else:
        m["cv_r2"] = float("nan")

    beta = fit["beta"]
    fmt = dict(a=beta[0], b=beta[1] if len(beta) > 1 else 0.0,
               c=beta[2] if len(beta) > 2 else 0.0, d=beta[3] if len(beta) > 3 else 0.0)
    if log_space:
        fmt["a"] = float(np.exp(beta[0]) * smear)
    eq = fam.template.format(**fmt).replace("y", y_col).replace("·x", f"·{x_col}").replace("·ln(x)", f"·ln({x_col})").replace("·√x", f"·√({x_col})").replace("·exp", f"·exp").replace("x²", f"{x_col}²").replace("x³", f"{x_col}³")
    if family_key == "exp":
        eq = f"{y_col} = {fmt['a']:.4g}·exp({beta[1]:.4g}·{x_col})"

    terms = _design_labels(fam, x_col)
    coefs = [CoefRow(t, beta[i], fit["se"][i], fit["t"][i], fit["p"][i]) for i, t in enumerate(terms)]

    # 拟合曲线 + 置信带
    gx = np.linspace(x.min(), x.max(), 200)
    gX = fam.design_single(gx)
    gy = gX @ beta
    dof = max(len(y) - len(beta), 1)
    s = np.sqrt(fit["sigma2"])
    lever = np.einsum("ij,jk,ik->i", gX, np.linalg.pinv(X.T @ X), gX)
    band = s * np.sqrt(lever) * sps.t.ppf(0.975, dof)
    curve = pd.DataFrame({"x": gx, "fit": np.exp(gy) * smear if log_space else gy,
                          "lo": np.exp(gy - band) * smear if log_space else gy - band,
                          "hi": np.exp(gy + band) * smear if log_space else gy + band})
    if log_space:
        resid_y = y - np.exp(fit["yhat"]) * smear
        yhat_y = np.exp(fit["yhat"]) * smear
    else:
        resid_y, yhat_y = fit["resid"], fit["yhat"]
    resid_df = pd.DataFrame({"fitted": yhat_y, "resid": resid_y, "x": x})
    resid_df["std_resid"] = resid_df["resid"] / (resid_df["resid"].std(ddof=1) or 1)

    note = "对 ln(y) 拟合，常数项已做 Duan smearing 校正（×{:.4f}）以还原 E[y|x]；故残差图在原始尺度".format(smear) if log_space else ""
    return ModelResult(
        name=f"{fam.label}",
        family=fam.key,
        equation=eq,
        target=y_col,
        predictors=[x_col],
        coef=coefs,
        metrics=m,
        diagnostics=d,
        curve=curve,
        residual=resid_df,
        note=note,
    )


def _design_labels(fam: Family, x_col: str) -> list[str]:
    return {
        "linear": ["截距", x_col],
        "poly2": ["截距", x_col, f"{x_col}²"],
        "poly3": ["截距", x_col, f"{x_col}²", f"{x_col}³"],
        "log": ["截距", f"ln({x_col})"],
        "sqrt": ["截距", f"√({x_col})"],
        "exp": ["截距(ln)", x_col],
        "power": ["截距(ln)", f"ln({x_col})"],
    }.get(fam.key, ["截距"] + [f"项{i}" for i in range(1, len(fam.design_single(np.ones(2))[0]))])


# ---------------- 多元回归与变量选择 ----------------
def build_design(df: pd.DataFrame, x_cols: list[str]) -> tuple[np.ndarray, list[str]]:
    """把任意类型的自变量编成设计矩阵。

    类别列做独热编码并去掉一个参照组，时间列转序数，这样"促销""渠道"
    这类离散因素也能进入回归方程，而不是只能比较数值列。
    """
    parts: list[np.ndarray] = [np.ones((len(df), 1))]
    labels: list[str] = ["截距"]
    for c in x_cols:
        s = df[c]
        if pd.api.types.is_numeric_dtype(s) or pd.api.types.is_bool_dtype(s):
            parts.append(pd.to_numeric(s, errors="coerce").to_numpy(float).reshape(-1, 1))
            labels.append(str(c))
        elif pd.api.types.is_datetime64_any_dtype(s):
            ordv = pd.to_datetime(s, errors="coerce").map(lambda t: t.toordinal() if pd.notna(t) else np.nan)
            parts.append(ordv.to_numpy(float).reshape(-1, 1))
            labels.append(f"{c}(序数)")
        else:
            ss = s.astype(str)
            cats = sorted(ss.dropna().unique())
            if len(cats) > 8:  # 高基数列不进回归
                return np.empty((len(df), 0)), []
            for cat in cats[1:]:
                parts.append((ss == cat).to_numpy(float).reshape(-1, 1))
                labels.append(f"{c}={cat}")
    X = np.column_stack(parts)
    return X, labels


def fit_multi(ds: Dataset, y_col: str, x_cols: list[str], add_squares: bool = False) -> Optional[ModelResult]:
    cols = [y_col] + list(x_cols)
    if not cols:
        return None
    keep = ds.df[cols].notna().all(axis=1)
    frame = ds.df.loc[keep, cols]
    yv = pd.to_numeric(frame[y_col], errors="coerce")
    frame = frame.loc[yv.notna()]
    if len(frame) < max(15, 3 * (len(x_cols) + 1)):
        return None
    y = pd.to_numeric(frame[y_col], errors="coerce").to_numpy(float)
    X, labels = build_design(frame, x_cols)
    if X.shape[1] == 0 or np.linalg.matrix_rank(X) < X.shape[1]:
        return None
    if add_squares:
        num = [c for c in x_cols if pd.api.types.is_numeric_dtype(frame[c])]
        if num:
            X = np.column_stack([X, frame[num].to_numpy(float) ** 2])
            labels = labels + [f"{c}²" for c in num]
    fit = _ols(X, y)
    m = _metrics(fit, y)
    d = _diagnostics(fit, y)
    pred = _kfold_predict_matrix(X, y)
    if pred is not None:
        sst = float(((y - y.mean()) ** 2).sum())
        m["cv_r2"] = 1 - float(((y - pred) ** 2).sum()) / sst if sst > 0 else float("nan")
    coefs = [CoefRow(l, fit["beta"][i], fit["se"][i], fit["t"][i], fit["p"][i]) for i, l in enumerate(labels)]
    eq = f"{y_col} = {fit['beta'][0]:.4g}" + "".join(
        f" {'+' if b >= 0 else '-'} {abs(b):.4g}·{l}" for b, l in zip(fit["beta"][1:], labels[1:])
    )
    vif = _vif(X[:, 1:])
    first_x = frame[x_cols[0]]
    resid_df = pd.DataFrame({"fitted": fit["yhat"], "resid": fit["resid"], "x": first_x.to_numpy()})
    resid_df["std_resid"] = resid_df["resid"] / (resid_df["resid"].std(ddof=1) or 1)
    return ModelResult(
        name=f"多元线性（{len(labels)-1} 项）",
        family="multi",
        equation=eq,
        target=y_col,
        predictors=x_cols,
        coef=coefs,
        metrics=m,
        diagnostics={**d, "vif": vif},
        residual=resid_df,
        note="类别自变量按独热编码进入，系数含义是相对参照组的差异" if any(
            not pd.api.types.is_numeric_dtype(frame[c]) for c in x_cols) else "",
    )


def _vif(Z: np.ndarray) -> dict:
    out = {}
    for j in range(Z.shape[1]):
        others = np.delete(Z, j, axis=1)
        if others.shape[1] == 0:
            out[j] = 1.0
            continue
        X = np.column_stack([np.ones(len(Z)), others])
        f = _ols(X, Z[:, j])
        r2 = f["resid"] @ f["resid"]
        t = ((Z[:, j] - Z[:, j].mean()) ** 2).sum()
        out[j] = float(1 / max(1 - (1 - r2 / t), 1e-6))
    return out


def forward_selection(ds: Dataset, y_col: str, candidates: list[str], max_vars: int = 5, criterion: str = "bic") -> list[dict]:
    """逐步前向选择，按 AIC/BIC 决定加入哪个自变量，返回每一步的表。"""
    keep = ds.df[[y_col] + candidates].notna().all(axis=1)
    frame = ds.df.loc[keep, [y_col] + candidates]
    y = pd.to_numeric(frame[y_col], errors="coerce").to_numpy(float)
    if len(frame) < 20 or len(candidates) < 2 or not np.isfinite(y).all():
        return []
    designs = {c: build_design(frame, [c]) for c in candidates}
    chosen: list[str] = []
    remaining = [c for c in candidates if designs[c][0].shape[1] > 1]
    steps = []
    while remaining and len(chosen) < max_vars:
        best = None
        for c in remaining:
            cols = chosen + [c]
            blocks = [build_design(frame, [cc])[0][:, 1:] for cc in cols]
            X = np.column_stack([np.ones(len(frame))] + blocks)
            if np.linalg.matrix_rank(X) < X.shape[1]:
                continue
            f = _ols(X, y)
            m = _metrics(f, y)
            crit = m[criterion if criterion in ("aic", "bic") else "bic"]
            if best is None or crit < best[0]:
                best = (crit, c, m)
        if best is None:
            break
        if steps and best[0] >= steps[-1]["criterion"]:
            break
        chosen.append(best[1])
        remaining.remove(best[1])
        steps.append({"vars": list(chosen), "criterion": float(best[0]), **best[2]})
    return steps


# ---------------- 二分类 Logistic 回归 ----------------
def binary_target(ds: Dataset, y_col: str) -> Optional[tuple[np.ndarray, str, str]]:
    """把二值列编码成 0/1，返回 (y, 正类标签, 说明)。"""
    s = ds.df[y_col].dropna()
    if s.empty or s.nunique() != 2:
        return None
    vals = sorted(s.unique(), key=lambda v: str(v))
    pos = str(vals[1])
    y = (ds.df[y_col].astype(str) == pos).astype(float).to_numpy()
    return y, pos, f"正类判定为「{pos}」，负类为「{vals[0]}」"


def _sigmoid(z: np.ndarray) -> np.ndarray:
    return 1.0 / (1.0 + np.exp(-np.clip(z, -35, 35)))


def _auc(y: np.ndarray, p: np.ndarray) -> float:
    order = np.argsort(p)
    ranks = np.empty(len(p), float)
    ranks[order] = np.arange(1, len(p) + 1)
    # 并列值取平均秩
    df = pd.DataFrame({"p": p, "r": ranks}).groupby("p")["r"].mean()
    ranks = df.reindex(p).to_numpy()
    n1, n0 = y.sum(), (1 - y).sum()
    if n1 == 0 or n0 == 0:
        return float("nan")
    return float((ranks[y == 1].sum() - n1 * (n1 + 1) / 2) / (n1 * n0))


def fit_logit(ds: Dataset, y_col: str, x_cols: list[str]) -> Optional[ModelResult]:
    y_all, pos, note = (lambda r: (r[0], r[1], r[2]) if r else (None, "", ""))(binary_target(ds, y_col))
    if y_all is None:
        return None
    frame = ds.df[[y_col] + list(x_cols)]
    keep = frame.notna().all(axis=1).to_numpy()
    y = y_all[keep]
    frame = frame.loc[keep]
    if len(y) < max(30, 5 * (len(x_cols) + 1)) or y.sum() < 5 or (1 - y).sum() < 5:
        return None
    X, labels = build_design(frame, x_cols)
    if X.shape[1] == 0 or np.linalg.matrix_rank(X) < X.shape[1]:
        return None

    beta = np.zeros(X.shape[1])
    lam = 1e-6
    ll = float("nan")
    for _ in range(60):  # Newton-Raphson / IRLS
        eta = X @ beta
        p = _sigmoid(eta)
        W = np.clip(p * (1 - p), 1e-9, None)
        grad = X.T @ (y - p) - lam * beta
        H = X.T @ (X * W[:, None]) + lam * np.eye(X.shape[1])
        try:
            step = np.linalg.solve(H, grad)
        except np.linalg.LinAlgError:
            return None
        beta = beta + step
        ll_new = float(np.sum(y * np.log(np.clip(p, 1e-12, 1)) + (1 - y) * np.log(np.clip(1 - p, 1e-12, 1))))
        if np.isfinite(ll) and abs(ll_new - ll) < 1e-8:
            ll = ll_new
            break
        ll = ll_new
        if not np.isfinite(beta).all():
            return None

    p = _sigmoid(X @ beta)
    n, k = X.shape
    se = np.sqrt(np.clip(np.diag(np.linalg.pinv(H)), 0, None))
    zvals = np.divide(beta, se, out=np.zeros_like(beta), where=se > 0)
    pvals = 2 * sps.norm.sf(np.abs(zvals))
    coefs = [CoefRow(l, beta[i], se[i], zvals[i], pvals[i]) for i, l in enumerate(labels)]

    # 空模型对数似然 -> McFadden 伪 R² 与 LR 检验
    rate = y.mean()
    ll0 = float(n * (rate * np.log(rate) + (1 - rate) * np.log(1 - rate)))
    pseudo_r2 = 1 - ll / ll0 if ll0 else float("nan")
    lr_stat = 2 * (ll - ll0)
    lr_p = float(sps.chi2.sf(lr_stat, k - 1))
    pred = (p >= 0.5).astype(float)
    tn, fn = float(((pred == 0) & (y == 0)).sum()), float(((pred == 0) & (y == 1)).sum())
    fp, tp = float(((pred == 1) & (y == 0)).sum()), float(((pred == 1) & (y == 1)).sum())

    # 交叉验证：AUC 与准确率
    cv_auc = cv_acc = float("nan")
    if n >= 5 * 20:
        idx = np.arange(n)
        np.random.default_rng(0).shuffle(idx)
        oof = np.full(n, np.nan)
        ok = True
        for f in np.array_split(idx, 5):
            tr = np.setdiff1d(idx, f)
            b = np.zeros(k)
            for _ in range(40):
                pp = _sigmoid(X[tr] @ b)
                Wf = np.clip(pp * (1 - pp), 1e-9, None)
                g = X[tr].T @ (y[tr] - pp) - lam * b
                Hf = X[tr].T @ (X[tr] * Wf[:, None]) + lam * np.eye(k)
                try:
                    b = b + np.linalg.solve(Hf, g)
                except np.linalg.LinAlgError:
                    ok = False
                    break
            if not ok:
                break
            oof[f] = _sigmoid(X[f] @ b)
        if ok:
            cv_auc = _auc(y, oof)
            cv_acc = float(((oof >= 0.5).astype(float) == y).mean())

    # ROC 曲线
    thr = np.linspace(0, 1, 101)
    rows = []
    for t in thr:
        q = (p >= t).astype(float)
        tpr = float(((q == 1) & (y == 1)).sum() / max(y.sum(), 1))
        fpr = float(((q == 1) & (y == 0)).sum() / max((1 - y).sum(), 1))
        rows.append({"fpr": fpr, "tpr": tpr, "threshold": t, "ks": abs(tpr - fpr)})
    roc = pd.DataFrame(rows)
    ks = float(roc["ks"].max())

    eq = f"ln[p/(1-p)] = {beta[0]:.4g}" + "".join(
        f" {'+' if b >= 0 else '-'} {abs(b):.4g}·{l}" for b, l in zip(beta[1:], labels[1:])
    )
    eq += f"    （p = P({y_col}={pos})）"
    conf = pd.DataFrame(
        [[tn, fp], [fn, tp]],
        columns=["预测：未流失", "预测：流失"],
        index=pd.Index(["实际：未流失", "实际：流失"], name="混淆矩阵"),
    )
    m = {
        "n": n, "params": k, "loglik": ll, "pseudo_r2": pseudo_r2, "r2": pseudo_r2,
        "r2_level": pseudo_r2, "adj_r2": 1 - (n - 1) / (n - k) * (1 - pseudo_r2),
        "auc": _auc(y, p), "cv_auc": cv_auc, "cv_r2": cv_auc,
        "accuracy": float((pred == y).mean()), "cv_accuracy": cv_acc,
        "brier": float(np.mean((p - y) ** 2)), "rmse": float(np.sqrt(np.mean((p - y) ** 2))),
        "rmse_level": float(np.sqrt(np.mean((p - y) ** 2))),
        "ks": ks, "aic": -2 * ll + 2 * k, "bic": -2 * ll + k * np.log(n),
        "lr_stat": lr_stat, "lr_p": lr_p, "positive_rate": float(rate),
    }
    m["rank_score"] = (cv_auc if np.isfinite(cv_auc) else m["auc"]) * 0.7 + pseudo_r2 * 0.3

    resid_df = pd.DataFrame({"fitted": p, "resid": y - p, "x": frame[x_cols[0]].to_numpy()})
    curve = None
    if len(x_cols) == 1 and pd.api.types.is_numeric_dtype(frame[x_cols[0]]):
        xv = frame[x_cols[0]].astype(float).to_numpy()
        gx = np.linspace(xv.min(), xv.max(), 120)
        gX = np.column_stack([np.ones_like(gx), gx])
        eta = gX @ beta
        se_eta = np.sqrt(np.maximum(np.einsum("ij,jk,ik->i", gX, np.linalg.pinv(H), gX), 0))
        curve = pd.DataFrame({"x": gx, "fit": _sigmoid(eta),
                              "lo": _sigmoid(eta - 1.96 * se_eta), "hi": _sigmoid(eta + 1.96 * se_eta)})
    return ModelResult(
        name=f"Logistic（{len(labels)-1} 项）",
        family="logit",
        equation=eq,
        target=y_col,
        predictors=list(x_cols),
        coef=coefs,
        metrics=m,
        diagnostics={"lr_p": lr_p, "positive_rate": rate, "vif": _vif(X[:, 1:]), "n_events": float(y.sum())},
        curve=curve,
        residual=resid_df,
        note=note + "；系数为对数发生比，优势比 OR=exp(系数)",
        kind="logit",
        roc=roc,
        confusion=conf,
    )


def drop_target_clones(ds: Dataset, y_col: str, x_cols: list[str]) -> tuple[list[str], list[str]]:
    """剔除"其实就是标签"的自变量。

    判定口径：按该列分组后，若每组内因变量几乎恒定（加权纯度≥98%），或连续列与
    因变量的相关系数≥0.99，说明它携带的是标签本身而不是原因，进模型会得到
    AUC=1 的假完美结果。
    """
    bt = binary_target(ds, y_col)
    yv = pd.Series(bt[0]) if bt else pd.to_numeric(ds.df[y_col], errors="coerce")
    if yv.isna().all():
        return list(x_cols), []
    binary_y = bt is not None
    frame = ds.df.assign(__y=yv)
    keep, dropped = [], []
    for c in x_cols:
        s = frame[c]
        if pd.api.types.is_numeric_dtype(s) and s.nunique() > 12:
            pair = pd.concat([s, frame["__y"]], axis=1).dropna()
            r = abs(np.corrcoef(pair.iloc[:, 0], pair.iloc[:, 1])[0, 1]) if len(pair) > 10 else 0.0
            (dropped if np.isfinite(r) and r >= 0.99 else keep).append(c)
            continue
        grp = frame.groupby(s.astype(str))["__y"]
        sizes = grp.size().to_numpy(float)
        means = grp.mean().to_numpy(float)
        if binary_y:
            # 二分类：分组纯度——每个取值只能落在某一类，说明它就是标签本身
            score = float((sizes * np.maximum(means, 1 - means)).sum() / max(sizes.sum(), 1))
        else:
            # 连续因变量：改用组间平方和占比（eta²），否则"纯度"对连续值没有意义
            y_all = frame["__y"].to_numpy(float)
            sst = float(((y_all - y_all.mean()) ** 2).sum())
            ssb = float((sizes * (means - y_all.mean()) ** 2).sum())
            score = ssb / sst if sst > 0 else 0.0
        if score >= 0.98:
            dropped.append(c)
        else:
            keep.append(c)
    return keep, dropped


def search_equations(ds: Dataset, y_col: str, x_cols: list[str], min_r2: float = 0.0, top: int = 8) -> list[ModelResult]:
    """核心功能：对指定因变量与自变量组合，跑遍候选族并按综合指标排序，产出关系方程。"""
    results: list[ModelResult] = []
    x_cols, _clones = drop_target_clones(ds, y_col, x_cols)
    pool = [c for c in x_cols][:10]

    if binary_target(ds, y_col) is not None:
        # 二分类因变量：以 Logistic 为主，线性概率模型只作对照
        for c in pool:
            r = fit_logit(ds, y_col, [c])
            if r:
                results.append(r)
        for i in range(len(pool)):
            for j in range(i + 1, len(pool)):
                r = fit_logit(ds, y_col, [pool[i], pool[j]])
                if r:
                    results.append(r)
        if len(pool) > 2:
            r = fit_logit(ds, y_col, pool)
            if r:
                results.append(r)
        for c in pool[:4]:
            r = fit_single(ds, y_col, c, "linear")
            if r:
                r.name = "线性概率对照"
                r.note = "线性概率模型可能给出 [0,1] 之外的预测值，仅作对照"
                r.metrics["rank_score"] = r.metrics["r2_level"] * 0.5
                results.append(r)
        results = [r for r in results if r.metrics.get("rank_score", 0) >= min_r2]
        results.sort(key=lambda r: r.metrics.get("rank_score", 0), reverse=True)
        return results[:top]

    for xc in x_cols:
        for fam in SINGLE_FAMILIES:
            r = fit_single(ds, y_col, xc, fam.key)
            if r is None:
                continue
            if not np.isfinite(r.metrics["r2_level"]) or r.metrics["r2_level"] < min_r2:
                continue
            results.append(r)

    # 组合项：两两自变量的多元线性（含类别列独热），以及全部自变量的整体模型
    pool = [c for c in x_cols][:10]
    for i in range(len(pool)):
        for j in range(i + 1, len(pool)):
            r = fit_multi(ds, y_col, [pool[i], pool[j]])
            if r and np.isfinite(r.metrics["r2_level"]) and r.metrics["r2_level"] >= min_r2:
                results.append(r)
    if len(pool) > 2:
        r = fit_multi(ds, y_col, pool)
        if r and np.isfinite(r.metrics["r2_level"]) and r.metrics["r2_level"] >= min_r2:
            results.append(r)

    for r in results:
        ok_resid = r.diagnostics.get("shapiro_p", 0) > 0.05
        # 用原始尺度 R² 排序，保证线性/对数/幂等不同尺度的模型可以公平比较
        base = r.metrics.get("r2_level", r.metrics["r2"])
        cv = r.metrics.get("cv_r2", base)
        r.metrics["rank_score"] = (
            base * 0.5
            + (cv if np.isfinite(cv) else base) * 0.3
            + (0.1 if ok_resid else 0.0)
            + (0.1 if r.metrics["params"] <= 2 else 0.0)
        )
    # 同一 (自变量集, 族) 只保留最优，然后排序
    results.sort(key=lambda r: r.metrics["rank_score"], reverse=True)
    seen: set[tuple] = set()
    unique = []
    for r in results:
        key = (tuple(r.predictors), r.family)
        if key in seen:
            continue
        seen.add(key)
        unique.append(r)
    return unique[:top]


def correlations_for(ds: Dataset, y_col: str, x_cols: list[str]) -> pd.DataFrame:
    rows = []
    y = pd.to_numeric(ds.df[y_col], errors="coerce")
    for c in x_cols:
        x = pd.to_numeric(ds.df[c], errors="coerce")
        mask = y.notna() & x.notna()
        if mask.sum() < 5 or x[mask].std() == 0:
            continue
        pear = sps.pearsonr(y[mask], x[mask])
        try:
            spear = sps.spearmanr(y[mask], x[mask])
        except Exception:
            spear = pear
        rows.append({
            "自变量": c,
            "Pearson r": _sig(float(pear.statistic)),
            "p 值": f"{pear.pvalue:.3g}",
            "Spearman ρ": _sig(float(spear.statistic)),
            "方向": "正相关" if pear.statistic > 0 else "负相关",
            "强度": _strength(abs(pear.statistic)),
        })
    return pd.DataFrame(rows).sort_values("Pearson r", key=lambda s: s.abs(), ascending=False).reset_index(drop=True)


def _strength(a: float) -> str:
    return "强" if a >= 0.7 else "中等" if a >= 0.4 else "弱" if a >= 0.2 else "极弱"

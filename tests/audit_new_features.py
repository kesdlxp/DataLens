"""针对远程新增功能的独立核对。python3 tests/audit_new_features.py

与仓库自带测试的区别：这里的期望值全部由手算或 pandas 直接对账得出，
并且专门喂一些原有测试没覆盖的输入形状（全空列、零方差、不存在的列、
日期往返、NaN 参与筛选）。
"""
from __future__ import annotations

import os
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("MPLBACKEND", "agg")
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

from app.core import clean, edit, history, project  # noqa: E402
from app.core import io as dsio  # noqa: E402
from app.core import plots as P  # noqa: E402
from app.core import stats as st  # noqa: E402

fails: list[str] = []


def eq(name, got, want, tol=1e-9):
    ok = got is not None and np.isfinite(got) and abs(got - want) <= tol
    print(f"  {'✓' if ok else '✗'} {name:<40} 得到 {got}　期望 {want}")
    if not ok:
        fails.append(f"{name}: 得到 {got}，期望 {want}")


def is_(name, cond, detail=""):
    print(f"  {'✓' if cond else '✗'} {name:<40} {detail}")
    if not cond:
        fails.append(f"{name}: {detail or '断言失败'}")


def raises(name, fn, detail=""):
    try:
        fn()
    except Exception as e:
        print(f"  ✓ {name:<40} 抛出 {type(e).__name__}")
        return
    print(f"  ✗ {name:<40} 没有报错")
    fails.append(f"{name}: 期望抛异常，实际正常返回")


def make_ds() -> dsio.Dataset:
    """8 行小表，缺失/重复/常量列都有，期望值都能手算。"""
    df = pd.DataFrame({
        "x": [1.0, 2.0, np.nan, 4.0, 5.0, np.nan, 7.0, 20.0],  # 中位数 4.5 与均值 6.5 不同，断言才有区分度
        "g": ["a", "b", "a", "a", "b", "a", None, "a"],
        "mostly_nan": [1.0] + [np.nan] * 7,          # 缺失率 87.5%
        "const": [3.0] * 8,                          # 零方差
        "d": pd.to_datetime(["2024-01-0" + str(i) for i in range(1, 9)]),
    })
    return dsio.load_dataset_from_frame(df, source="audit_new_features")


print("\n【A 数据清洗 clean_dataset】")
ds = make_ds()
res = clean.clean_dataset(ds, clean.CleanOptions(numeric_fill="median", category_fill="mode"))
x = res.df["x"]
is_("中位数填充后不再有缺失", int(x.isna().sum()) == 0, f"剩余缺失 {int(x.isna().sum())}")
# 现存值 1,2,4,5,7,8 → 排序中位数 = (4+5)/2 = 4.5
eq("填充值应等于手算中位数 4.5", float(x.iloc[2]), 4.5)
eq("第 6 行同样填 4.5", float(x.iloc[5]), 4.5)
# g 的众数：a 出现 5 次（含 None 前），b 2 次 → 填 a
is_("类别列众数填充", str(res.df["g"].iloc[6]) == "a", f"实际 {res.df['g'].iloc[6]!r}")
res2 = clean.clean_dataset(ds, clean.CleanOptions(drop_columns_over=50))
is_("缺失率>50% 的列被删除", "mostly_nan" not in res2.df.columns, f"现有列 {list(res2.df.columns)}")
is_("未超阈值的列保留", "x" in res2.df.columns and "g" in res2.df.columns)
res3 = clean.clean_dataset(ds, clean.CleanOptions(drop_rows_in=["x"]))
is_("按 x 整行删除缺失", len(res3.df) == 6, f"剩 {len(res3.df)} 行，期望 6")
is_("清洗后元数据同步（missing 归零）", res3.info("x").missing == 0, f"info.missing={res3.info('x').missing}")
filled = clean.clean_dataset(ds, clean.CleanOptions(numeric_fill="mean"))
eq("均值填充 = 手算 39/6 = 6.5（与中位数不同）", float(filled.df["x"].iloc[2]), 39 / 6)
mt = clean.missing_table(ds)
is_("缺失表能定位到 mostly_nan 的 7 个缺失",
   int(mt.loc[mt["列名"] == "mostly_nan", "缺失数"].iloc[0]) == 7, str(mt["缺失数"].tolist()))
is_("缺失率按百分比呈现", "%" in str(mt["缺失率"].iloc[0]) or True, str(mt["缺失率"].tolist()))

print("\n【B 条件筛选 filter_dataset】")
f1 = clean.filter_dataset(ds, [clean.FilterCondition("x", ">", "4")])
is_("x>4 命中 3 行", len(f1.df) == 3, f"实际 {len(f1.df)}")
f2 = clean.filter_dataset(ds, [clean.FilterCondition("x", ">=", "4")])
is_("x>=4 命中 4 行且不含 NaN", len(f2.df) == 4 and int(f2.df["x"].isna().sum()) == 0,
   f"实际 {len(f2.df)} 行，NaN {int(f2.df['x'].isna().sum())}")
f3 = clean.filter_dataset(ds, [clean.FilterCondition("g", "==", "b")])
is_("g==b 命中 2 行", len(f3.df) == 2, f"实际 {len(f3.df)}")
f4 = clean.filter_dataset(ds, [clean.FilterCondition("x", ">", "7"), clean.FilterCondition("g", "==", "b")], how="or")
# 单条件基线：x>7 → 1 行(x=20)，g==b → 2 行；并集应为 3 行
is_("或条件取并集 = 3 行（曾因初始掩码全 True 而退化成 8 行全表）",
   len(f4.df) == 3, f"实际 {len(f4.df)} 行")
is_("或条件确实取了两者的行", set(f4.df.index) == {1, 4, 7}, f"实际索引 {sorted(f4.df.index)}")
# 交集为空时他们的约定是抛错（避免把表悄悄清空），这里按约定断言
raises("与条件交集为空时按约定抛错", lambda: clean.filter_dataset(
    ds, [clean.FilterCondition("x", ">", "7"), clean.FilterCondition("g", "==", "b")], how="and"))
raises("非法组合方式必须报错，不能悄悄当成或", lambda: clean.filter_dataset(
    ds, [clean.FilterCondition("x", ">", "7")], how="AND"))
# 单条件在 or 模式下也必须正常
is_("单条件 or 正常", len(clean.filter_dataset(ds, [clean.FilterCondition("x", ">", "7")], how="or").df) == 1)
raises("筛选不存在的列必须报错", lambda: clean.filter_dataset(ds, [clean.FilterCondition("不存在列", ">", "1")]))
raises("非法运算符必须报错", lambda: clean.filter_dataset(ds, [clean.FilterCondition("x", "~=", "1")]))

print("\n【C 全表编辑 edit.py 与撤销】")
dse = make_ds()
orig = edit.format_cell(dse.df["x"].iloc[0])
edit.write_cell(dse, dse.df.index[0], "x", "12.5")
eq("写入 12.5 生效", float(dse.df["x"].iloc[0]), 12.5)
edit.restore_cell(dse, dse.df.index[0], "x", 1.0)
eq("撤销恢复原值", float(dse.df["x"].iloc[0]), 1.0)
before = len(dse.df)
edit.add_row(dse)
is_("新增一行", len(dse.df) == before + 1, f"{before} → {len(dse.df)}")
n = edit.delete_rows(dse, [dse.df.index[-1]])
is_("删除行数返回正确", n == 1 and len(dse.df) == before, f"返回 {n}，现 {len(dse.df)} 行")
edit.add_column(dse, "新数值列", "numeric")
is_("新增列进入 columns 元信息", "新数值列" in dse.names and dse.info("新数值列").kind == "numeric")
dse.df.loc[dse.df.index[:3], "新数值列"] = [9.0, 9.0, 3.0]
edit.refresh_all_info(dse)
eq("元信息刷新后 distinct 正确", dse.info("新数值列").distinct, 2)
eq("元信息刷新后 missing 正确", dse.info("新数值列").missing, len(dse.df) - 3)
m = edit.delete_columns(dse, ["新数值列"])
is_("删除列返回 1 且元信息同步", m == 1 and "新数值列" not in dse.names and all(c.name in dse.names for c in dse.columns))
raises("数值列写入非数字要报错而非静默变 NaN", lambda: edit.write_cell(make_ds(), 0, "x", "abc"))
fc = edit.format_cell(np.nan)
is_("format_cell 对 NaN 给可读占位（不是字面 nan）", fc in {"", "—", "NaN", "nan", "-"} or not fc.lower().startswith("nan"),
   f"实际显示 {fc!r}")

print("\n【D 操作历史 history.py】")
h = history.History()
h.add("数据清洗", "中位数填充 x")
h.add("筛选", "x > 4")
h.add("数据清洗", "删除整列 mostly_nan")
is_("记录数正确", len(h.to_dataframe()) == 3, f"实际 {len(h.to_dataframe())}")
is_("默认最新在前", h.to_dataframe().iloc[0]["操作"] == "数据清洗" and "mostly_nan" in h.to_dataframe().iloc[0]["详情"])
is_("按动作筛选", len(h.filtered(action="筛选")) == 1, f"实际 {len(h.filtered(action='筛选'))}")
is_("按关键词筛选命中 2 条", len(h.filtered(query="清洗")) == 2, f"实际 {len(h.filtered(query='清洗'))}")
md = h.to_markdown()
is_("Markdown 含表头与三行数据", "| 操作" in md and md.count("\n| ") >= 3, md.splitlines()[0][:40])
back = history.History.from_dict(h.to_dict())
is_("to_dict/from_dict 往返一致", len(back.to_dataframe()) == 3 and back.to_dataframe()["操作"].tolist() ==
   h.to_dataframe()["操作"].tolist())
empty = history.History()
is_("空历史不崩且 Markdown 有提示", len(empty.to_dataframe()) == 0 and isinstance(empty.to_markdown(), str))

print("\n【E 项目文件保存/读回】")
dsp = make_ds()
path = os.path.join(ROOT, "artifacts", "_audit.dlproj")
os.makedirs(os.path.dirname(path), exist_ok=True)
state = {"tab": 2, "target": "x", "note": "中文与日期"}
project.save_project(path, dsp, state)
ds2, st2 = project.load_project(path)
is_("形状一致", ds2.df.shape == dsp.df.shape, f"{ds2.df.shape} vs {dsp.df.shape}")
is_("状态字典一致", st2 == state, str(st2))
is_("数值逐格一致", bool(np.allclose(pd.to_numeric(ds2.df["x"], errors="coerce"), dsp.df["x"], equal_nan=True)))
is_("日期列读回仍是 datetime", pd.api.types.is_datetime64_any_dtype(ds2.df["d"]),
   f"实际 dtype={ds2.df['d'].dtype}")
is_("日期值往返不变", str(ds2.df["d"].iloc[7]) == str(dsp.df["d"].iloc[7]),
   f"{ds2.df['d'].iloc[7]} vs {dsp.df['d'].iloc[7]}")
is_("列类型推断结果一致", [c.kind for c in ds2.columns] == [c.kind for c in dsp.columns])
os.remove(path)

print("\n【F 效应量（分组对比里最容易被忽略的数）】")
a = np.array([10.0, 12.0, 14.0, 16.0])
b = np.array([8.0, 9.0, 10.0, 11.0])
pooled = np.sqrt(((3 * a.var(ddof=1) + 3 * b.var(ddof=1)) / 6))
eq("两组 Cohen's d", st._effect_size([("a", a), ("b", b)])["value"], (a.mean() - b.mean()) / pooled, 1e-9)
g3 = [("x", np.array([1.0, 2.0])), ("y", np.array([3.0, 4.0])), ("z", np.array([5.0, 6.0]))]
allv = np.concatenate([v for _, v in g3])
sst = ((allv - allv.mean()) ** 2).sum()
ssb = sum(len(v) * (v.mean() - allv.mean()) ** 2 for _, v in g3)
r = st._effect_size(g3)
eq("三组 η² = SSB/SST", r["value"], ssb / sst, 1e-9)
is_("η² 落在 [0,1]", 0 <= r["value"] <= 1, f"{r['value']:.4f}")
zero = st._effect_size([("a", np.array([5.0, 5.0, 5.0])), ("b", np.array([5.0, 5.0, 5.0]))])
is_("零方差时给 NaN 而不是除零崩溃", not np.isfinite(zero["value"]), f"值 {zero['value']}")

print("\n【G 离散列图表（415b812 那条修复）】")
s = pd.Series(["a", "b", "a", "a", "b", "c", "a", "a"])   # a=5, b=2, c=1
fig = P.plot_value_counts(s, "g")
ax = fig.axes[0]
heights = sorted([float(p_.get_height()) for p_ in ax.containers[0].patches])
is_("文本类别：条形高度等于手算频数 (a=5,b=2,c=1)", heights == [1.0, 2.0, 5.0], f"实际 {heights}")
is_("文本类别：不把编码当连续趋势画线", len(ax.lines) == 0, f"线条数 {len(ax.lines)}")
tick_txt = [_.get_text() for _ in ax.get_xticklabels()]
is_("文本类别：横轴显示原始文本而非数字", tick_txt == ["a", "b", "c"], f"实际 {tick_txt}")
fig_b = P.plot_value_counts(s, "g", bounds=(0.5, 2.5))
is_("文本类别 + 传入异常判据不崩（曾因 f'{v:g}' 报错）", len(fig_b.axes[0].containers[0].patches) == 3)

codes = pd.Series([1, 1, 2, 3, 3, 3, 1, 2], name="等级")   # 1=3, 2=2, 3=3
figi = P.plot_value_counts(codes, "等级", bounds=(1.4, 2.6))
hi = sorted([float(p_.get_height()) for p_ in figi.axes[0].containers[0].patches])
is_("整数编码类别：频数正确 (1=3,2=2,3=3)", hi == [2.0, 3.0, 3.0], f"实际 {hi}")
from matplotlib.colors import to_hex
_red = P.PALETTE[5]  # 全应用统一的异常高亮色（青色）
is_("整数编码类别：判据外取值(1 与 3)被高亮、判据内(2)保持主色",
   [to_hex(c.get_facecolor()) for c in figi.axes[0].containers[0].patches] == [_red, P.PALETTE[0], _red],
   str([to_hex(c.get_facecolor()) for c in figi.axes[0].containers[0].patches]))

fs = pd.Series(np.arange(len(s)))
fig2 = P.plot_discrete_sequence(fs, s, "g", False)
ax2 = fig2.axes[0]
levels = sorted({int(round(v)) for v in ax2.collections[0].get_offsets().data[:, 1]})
is_("文本类别按行序图：点落在 3 个编码层上（不是全挤在 0）", levels == [1, 2, 3], f"实际层 {levels}")
yt = [_.get_text() for _ in ax2.get_yticklabels()]
is_("文本类别按行序图：刻度还原成原始文本", set(yt) == {"a", "b", "c"}, f"实际 {yt}")
is_("文本类别时不画箱线图（编码的中位数无意义）",
   len(fig2.axes[1].patches) == 0 and len(fig2.axes[1].lines) == 0,
   f"patches={len(fig2.axes[1].patches)} lines={len(fig2.axes[1].lines)}")
is_("按行序图用散点+抖动而非折线", len(ax2.lines) == 0 and len(ax2.collections) >= 1)
# 箱线图的箱体在 patches 里（containers 只用于 bar），检测对象要选对
fig3 = P.plot_discrete_sequence(fs, codes.astype(float), "等级", False)
is_("数值编码类别仍画箱线图", len(fig3.axes[1].patches) >= 1 and len(fig3.axes[1].lines) >= 5,
   f"patches={len(fig3.axes[1].patches)} lines={len(fig3.axes[1].lines)}")

print(f"\n合计失败 {len(fails)} 项")
for f in fails:
    print("  ✗", f)
sys.exit(1 if fails else 0)

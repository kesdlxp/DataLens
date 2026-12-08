"""内核自检（不需要界面）：python3 tests/smoke_core.py"""
from __future__ import annotations

import os
import sys

import _support  # noqa: F401,E402  Windows 控制台切 UTF-8，避免打印 ✓ 等符号时崩溃

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.core import io as dsio  # noqa: E402
from app.core import models as mdl  # noqa: E402
from app.core import stats as st  # noqa: E402

DATA = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data", "demo_sales.csv")


def main() -> int:
    ok = True
    dsio.make_demo_dataset(DATA)
    ds = dsio.load_dataset(DATA)
    print(f"[加载] {ds.shape_text}  来源={os.path.basename(ds.source)}")
    print("[列类型]")
    for c in ds.columns:
        print(f"   {c.name:<8} {dsio.KIND_LABEL[c.kind]:<4} 缺失 {c.missing:>3}  取值 {c.distinct}")

    expect = {"日期": "datetime", "渠道": "category", "销售额": "numeric", "促销": "category"}
    for col, kind in expect.items():
        got = ds.info(col).kind
        flag = "OK" if got == kind else f"FAIL(得到 {got})"
        ok &= got == kind
        print(f"[推断] {col} -> {kind} {flag}")

    for m in st.OUTLIER_METHODS:
        r = st.detect_outliers(ds, "销售额", m)
        print(f"[异常值] {m:<22} {r.count:>3} 个 ({r.ratio:.2%})  边界 [{r.bounds[0]:.4g}, {r.bounds[1]:.4g}]")
        ok &= r.count > 0

    gc = st.group_compare(ds, "销售额", "渠道")
    tv = st.group_test(ds, "销售额", "渠道")
    print(f"[分组] 组数={len(gc)}  {tv['method']} p={tv['p_value']:.4g} 显著={tv['significant']}")

    pc = st.period_compare(ds, "销售额", "日期", "M", "环比")
    print(f"[时间段] 聚合出 {len(pc)} 期，首末期均值 {pc['销售额'].iloc[0]:.1f} -> {pc['销售额'].iloc[-1]:.1f}")

    xs = [c for c in ds.numeric_cols if c != "销售额"]
    pool = xs + [c for c in ds.category_cols if c != "销售额"]
    res = mdl.search_equations(ds, "销售额", pool, min_r2=0.05, top=10)
    print(f"\n[回归] 因变量=销售额，自变量池={pool}")
    print(mdl.correlations_for(ds, "销售额", xs).to_string(index=False))
    print("\n[候选关系方程]")
    for r in res:
        print(
            f"  {r.equation[:74]:<76} R²={r.metrics['r2']:.3f} CV={r.metrics['cv_r2']:.3f} "
            f"RMSE={r.metrics['rmse']:.4g} BIC={r.metrics['bic']:.1f} DW={r.diagnostics['durbin_watson']:.2f}"
        )
    ok &= len(res) >= 3
    if res:
        b = res[0]
        print(f"\n[最优] {b.equation}")
        print(b.equation_frame().to_string(index=False))
        print(f"[诊断] { {k: (round(v,4) if isinstance(v,float) else v) for k,v in b.diagnostics.items()} }")
        assert b.curve is not None and len(b.curve) == 200

    steps = mdl.forward_selection(ds, "销售额", pool, max_vars=4)
    print("\n[逐步选择 BIC]")
    for s in steps:
        print(f"  {s['vars']}  R²={s['r2']:.3f} BIC={s['bic']:.1f}")

    print("\n结果：" + ("全部通过" if ok else "存在失败项"))
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())

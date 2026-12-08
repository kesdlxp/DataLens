"""按作业七条要求逐项体检。python3 tests/audit_features.py"""
from __future__ import annotations

import os
import sys
import traceback
import _support  # noqa: F401,E402  Windows 控制台切 UTF-8，避免打印 ✓ 等符号时崩溃

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("MPLBACKEND", "agg")
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import pandas as pd  # noqa: E402

from app.core import clean as cl  # noqa: E402
from app.core import derive as dv  # noqa: E402
from app.core import edit as edit_core  # noqa: E402
from app.core import io as dsio  # noqa: E402
from app.core import models as mdl  # noqa: E402
from app.core import stats as st  # noqa: E402

SAMPLES = os.path.join(ROOT, "data", "samples")
CREDIT = os.path.join(SAMPLES, "信用卡数据集.csv")
ASHARE = os.path.join(SAMPLES, "上证A股")

results: list[tuple[str, str, str]] = []


def check(req: str, name: str, fn):
    try:
        detail = fn()
        results.append((req, name, f"OK　{detail or ''}"))
    except Exception as e:
        results.append((req, name, f"FAIL　{type(e).__name__}: {str(e)[:120]}"))
        traceback.print_exc(limit=2)


def main() -> int:
    credit = dsio.load_dataset(CREDIT)
    ashare = dsio.load_folder(ASHARE)
    demo_path = os.path.join(ROOT, "data", "demo_sales.csv")
    if not os.path.exists(demo_path):
        dsio.make_demo_dataset(demo_path)
    demo = dsio.load_dataset(demo_path)

    # ---------- 要求 1：加载数据 ----------
    check("1 加载", "CSV(GBK) 单文件", lambda: credit.shape_text)
    check("1 加载", "目录多文件合并", lambda: f"{ashare.shape_text}，分组={ashare.group_col}")
    check("1 加载", "Excel 读写", lambda: _excel_roundtrip(ashare))
    check("1 加载", "JSON 读写", lambda: _json_roundtrip(demo))
    check("1 加载", "标识列/泄漏列识别", lambda: f"排除 {len(credit.suspect_cols)} 列")
    check("1 加载", "混用日期格式", lambda: f"缺失 {ashare.info('日期').missing}")
    check("1 加载", "数据清洗", lambda: _clean_core(demo))
    check("1 加载", "清洗对话框", lambda: _clean_dialog(demo))
    check("1 加载", "列类型手动覆盖", lambda: _type_override(demo))
    check("1 加载", "按条件筛选", lambda: _filter_check(demo))
    check("1 加载", "项目保存/读取", _project_roundtrip)
    check("1 加载", "增删行列", lambda: _structure_check(demo))

    # ---------- 要求 2：变化 / 范围 / 异常 ----------
    check("2 变化", "时间轴趋势+滑动带", lambda: f"{len(st.rolling(ashare, '涨跌幅(%)', 20))} 行")
    check("2 变化", "无时间列时按行序", lambda: f"{len(st.rolling(credit, '年龄', 5))} 行")
    check("2 范围", "描述统计", lambda: f"极差 {st.describe(ashare, '收盘价(元)')['极差']:.2f}")
    check("2 范围", "离散列图表", _discrete_view)
    for m in st.OUTLIER_METHODS:
        check("2 异常", m, lambda m=m: f"{st.detect_outliers(ashare, '涨跌幅(%)', m).count} 个")
    check("2 异常", "异常记录表", lambda: f"{len(st.outlier_table(ashare, '涨跌幅(%)', st.detect_outliers(ashare, '涨跌幅(%)', 'MAD（稳健，抗污染）')))} 行")

    # ---------- 要求 3：对比分析 ----------
    check("3 对比", "分组对比表", lambda: f"{len(st.group_compare(ashare, '涨跌幅(%)', '简称'))} 组")
    check("3 对比", "分组显著性检验", lambda: st.group_test(ashare, "涨跌幅(%)", "简称")["method"])
    check("3 对比", "两组检验", lambda: st.group_test(credit, "年龄", "是否流失")["conclusion"][:24])
    check("3 对比", "多列相关矩阵", lambda: f"{st.correlation(ashare, ['开盘价(元)', '收盘价(元)', '涨跌幅(%)']).shape}")
    check("3 对比", "时间段环比", lambda: f"{len(st.period_compare(demo, '销售额', '日期', 'M', '环比'))} 期")
    check("3 对比", "时间段同比", lambda: f"{len(st.period_compare(demo, '销售额', '日期', 'M', '同比'))} 期")
    check("3 对比", "归一化", lambda: f"{st.normalize(pd.Series([1, 2, 100]), 'z-score').round(2).tolist()}")
    check("3 对比", "退化数据不崩", _degenerate_group)
    check("3 对比", "效应量与事后比较", lambda: _effect_and_posthoc(demo))

    # ---------- 要求 4：回归与关系方程 ----------
    check("4 回归", "连续因变量方程搜索", lambda: f"{len(mdl.search_equations(demo, '销售额', ['访客数', '广告投入', '气温'], top=6))} 个方程")
    check("4 回归", "类别自变量独热", lambda: _onehot(demo))
    check("4 回归", "二分类自动切 Logistic", lambda: mdl.search_equations(credit, "是否流失", ["年龄", "月收入水平"], top=3)[0].kind)
    check("4 回归", "Logistic 指标齐全", lambda: {
        k: round(mdl.search_equations(credit, "是否流失", ["年龄", "月收入水平"], top=1)[0].metrics[k], 3)
        for k in ("auc", "cv_auc", "pseudo_r2", "ks")
    })
    check("4 回归", "重复标签自动剔除", lambda: mdl.drop_target_clones(credit, "是否流失", ["消费评分（0-5）", "年龄"])[1])
    check("4 回归", "残差诊断", lambda: {k: round(v, 3) for k, v in mdl.search_equations(demo, "销售额", ["气温"], top=1)[0].diagnostics.items() if k in ("shapiro_p", "durbin_watson", "bp_p")})
    check("4 回归", "逐步回归(连续)", lambda: f"{len(mdl.forward_selection(demo, '销售额', ['访客数', '广告投入', '气温', '客单价']))} 步")
    check("4 回归", "逐步回归(二分类)", lambda: _stepwise_binary(credit))
    check("4 回归", "单变量模型族全覆盖", lambda: _families(demo))
    check("4 回归", "0/1 虚拟变量单模型", lambda: _binary_single(demo))
    check("4 回归", "纯类别自变量不崩", lambda: _categorical_only(demo))

    # ---------- 要求 附加：时序派生 ----------
    check("附加 派生", "分组派生不串行", lambda: _check_lag_no_leak(ashare))
    check("附加 派生", "派生列数量", lambda: f"{sum('·' in c for c in dv.derive(ashare, ['收盘价(元)'], ['pct','diff','lag1','lag5','lag20','ma20','vol20','logret'], group_col='数据来源').names)} 列")

    # ---------- 要求 5：界面（离屏驱动） ----------
    check("5 界面", "主窗口四页", lambda: _ui_check())
    check("5 界面", "导出图表", lambda: _export_check())
    check("5 界面", "导出 HTML 报告", lambda: _report_check())
    check("5 界面", "导出 PDF", _pdf_check)
    check("5 界面", "后台线程搜索", _async_search)
    check("5 界面", "可编辑数据预览", _edit_check)
    check("5 界面", "全表编辑与撤销", _full_edit_check)
    check("5 界面", "操作历史", _history_check)
    check("5 界面", "历史筛选与 Markdown", _history_filter_check)
    check("5 界面", "生图进度条", _busy_check)
    check("5 界面", "变量池整行勾选", _row_click_check)
    check("5 界面", "深色主题切换", lambda: _theme_check())
    check("5 图表", "拟合曲线与坐标轴同尺度", lambda: _curve_fills_axes(demo))

    # ---------- 要求 7：独立软件 ----------
    check("7 打包", "PyInstaller 可用", lambda: _pyinstaller_check())

    width = max(len(r[1]) for r in results) + 2
    for req in ["1 加载", "2 变化", "2 范围", "2 异常", "3 对比", "4 回归", "附加 派生", "5 界面", "5 图表", "7 打包"]:
        rows = [r for r in results if r[0] == req]
        if not rows:
            continue
        print(f"\n【{req}】")
        for _, name, status in rows:
            print(f"  {'✓' if status.startswith('OK') else '✗'} {name:<{width}} {status}")

    bad = [r for r in results if r[2].startswith("FAIL")]
    print(f"\n合计 {len(results)} 项，失败 {len(bad)} 项")
    for _, name, status in bad:
        print("  ✗", name, status)
    return 1 if bad else 0


def _onehot(ds):
    m = mdl.fit_multi(ds, "销售额", ["促销", "渠道"])
    if m is None:
        raise AssertionError("类别自变量的多元模型未能拟合")
    terms = [c.term for c in m.coef if "=" in c.term]
    if len(terms) != 3:  # 促销 2 级→1 项，渠道 3 级→2 项
        raise AssertionError(f"独热项数量异常：{terms}")
    # 回归搜索在"纯类别自变量池"下也必须给出结果（历史上这里会被误判成标签克隆而清空）
    res = mdl.search_equations(ds, "销售额", ["促销", "渠道"], top=5)
    if not res:
        raise AssertionError("纯类别自变量池下没有产出方程")
    return f"{terms}；纯类别池仍产出 {len(res)} 个方程"


def _families(ds):
    ok = [f.key for f in mdl.SINGLE_FAMILIES if mdl.fit_single(ds, "销售额", "访客数", f.key)]
    if len(ok) != len(mdl.SINGLE_FAMILIES):
        raise AssertionError(f"只有 {len(ok)}/{len(mdl.SINGLE_FAMILIES)} 个模型族可拟合：{ok}")
    # 自变量含负值时，对数/平方根/指数/幂必须被跳过而不是产出错误结果
    skipped = [f.key for f in mdl.SINGLE_FAMILIES if mdl.fit_single(ds, "销售额", "气温", f.key) is None]
    need = {"log", "sqrt", "exp", "power"}
    if not need.issubset(set(skipped)):
        raise AssertionError(f"负值自变量下未正确跳过：{skipped}")
    return f"{len(ok)}/{len(mdl.SINGLE_FAMILIES)} 族可用；气温含负值时自动跳过 {sorted(skipped)}"


def _degenerate_group():
    df = pd.DataFrame({"组": ["甲", "乙"] * 10, "值": [1.0] * 20})
    ds = dsio.load_dataset_from_frame(df)
    r = st.group_test(ds, "值", "组")
    if r["method"] != "—":
        raise AssertionError(f"常量列应提示无法检验，实际得到 {r['method']}")
    return r["reason"][:24]


def _binary_single(ds):
    m = mdl.fit_single(ds, "销售额", "促销", "linear")
    if m is None:
        raise AssertionError("0/1 虚拟变量没有产出单变量线性模型")
    return f"销售额 = {m.coef[0].value:.2f} + {m.coef[1].value:.2f}·促销，R²={m.metrics['r2']:.3f}"


def _stepwise_binary(credit):
    cols = ["年龄", "月收入水平", "累计使用月数"]
    steps = mdl.forward_selection(credit, "是否流失", cols)
    bt = mdl.binary_target(credit, "是否流失")
    df = credit.df.copy()
    df["流失标签"] = pd.Series(bt.y, index=df.index).map({0.0: "留存", 1.0: "流失"})
    text_steps = mdl.forward_selection(dsio.load_dataset_from_frame(df), "流失标签", cols)
    if not steps:
        raise AssertionError("数值二分类没有产出逐步回归步骤")
    if not text_steps:
        raise AssertionError("字符串标签的二分类没有产出逐步回归步骤")
    return f"数值标签 {len(steps)} 步；字符串标签 {len(text_steps)} 步"


def _discrete_view():
    from PySide6.QtWidgets import QApplication

    from app.ui.shell import MainWindow

    app = QApplication.instance() or QApplication(sys.argv)
    win = MainWindow()
    win.load_path(CREDIT)
    win.tabs.setCurrentIndex(1)
    win.observer.col.setCurrentText("连续12个月份活跃")
    win.observer.refresh()
    app.processEvents()
    text = win.explain_view.toPlainText()
    if "种整数取值" not in text:
        raise AssertionError("离散列没有切换到频数视图")
    if win.observer.trend_plot.canvas is None or win.observer.dist_plot.canvas is None:
        raise AssertionError("离散列图表没有生成")
    return "离散列改用「取值频数 + 行序抖动」，不再画连续趋势带"


def _effect_and_posthoc(demo):
    t = st.group_test(demo, "销售额", "渠道")
    eff = t.get("effect") or {}
    value = float(eff.get("value", float("nan")))
    if not (value == value):  # nan
        raise AssertionError("没有给出效应量")
    ph = t.get("posthoc") or []
    if len(ph) != 3:  # 三个渠道 -> 3 对
        raise AssertionError(f"事后比较应有 3 对，实际 {len(ph)}")
    return f"{eff['label']}={value:.3f}，事后比较 {len(ph)} 对"


def _categorical_only(demo):
    cr = mdl.correlations_for(demo, "促销", ["渠道"])
    cols = ["自变量", "Pearson r", "p 值", "Spearman ρ", "方向", "强度"]
    if list(cr.columns) != cols:
        raise AssertionError(f"空相关表缺少列：{list(cr.columns)}")
    if not cr.empty:
        raise AssertionError("纯类别自变量不应产生 Pearson 相关行")
    return "空相关表带列名，未抛 KeyError"


def _clean_core(demo):
    if cl.missing_table(demo).empty:
        raise AssertionError("演示数据没有缺失列，无法验证清洗")
    filled = cl.clean_dataset(demo, cl.CleanOptions(numeric_fill="mean", category_fill="mode"))
    if int(filled.df.isna().sum().sum()) != 0:
        raise AssertionError("均值/众数填补后仍有缺失")
    dropped = cl.clean_dataset(demo, cl.CleanOptions(drop_rows_in=["客单价"]))
    if len(dropped.df) >= len(demo.df):
        raise AssertionError("按列删除缺失行没有生效")
    narrow = cl.clean_dataset(demo, cl.CleanOptions(drop_columns_over=0.0))
    if narrow.df.shape[1] >= demo.df.shape[1]:
        raise AssertionError("按缺失率删除列没有生效")
    return f"填补后 0 缺失；删行 {len(demo.df)}→{len(dropped.df)}；删列 {demo.df.shape[1]}→{narrow.df.shape[1]}"


def _clean_dialog(demo):
    from PySide6.QtWidgets import QApplication

    from app.ui.clean_dialog import CleanDialog

    app = QApplication.instance() or QApplication(sys.argv)
    dlg = CleanDialog(demo)
    dlg.num_fill.setCurrentIndex(1)  # 均值
    dlg.drop_rows.setChecked(True)
    built = dlg._build()
    app.processEvents()
    if int(built.df.isna().sum().sum()) != 0:
        raise AssertionError("清洗对话框应用后仍有缺失")
    if "应用后预计" not in dlg.preview.text():
        raise AssertionError("清洗对话框没有生成预览")
    return f"应用后 {built.df.shape[0]:,} 行 × {built.df.shape[1]} 列，无缺失"


def _type_override(demo):
    ds = dsio.load_dataset(os.path.join(ROOT, "data", "demo_sales.csv"))
    ds.set_kind("访客数", "category")
    if "访客数" in ds.numeric_cols:
        raise AssertionError("改成类别后仍出现在数值列里")
    ds.set_kind("访客数", "numeric")
    if "访客数" not in ds.numeric_cols:
        raise AssertionError("改回数值后不在数值列里")
    ds.set_kind("促销", "boolean")
    if ds.info("促销").kind != "boolean":
        raise AssertionError("0/1 列没有改成布尔")
    try:
        ds.set_kind("日期", "numeric")
    except ValueError:
        pass
    else:
        raise AssertionError("时间列应拒绝直接改为数值")
    return "数值↔类别、类别→布尔正常；时间→数值被拦截"


def _filter_check(demo):
    from PySide6.QtWidgets import QApplication

    from app.ui.filter_dialog import FilterDialog

    app = QApplication.instance() or QApplication(sys.argv)
    numeric = cl.filter_dataset(demo, [cl.FilterCondition("销售额", ">", "300")])
    if numeric.df.empty or len(numeric.df) >= len(demo.df):
        raise AssertionError("数值条件筛选没有生效")
    combo = cl.filter_dataset(
        demo,
        [cl.FilterCondition("渠道", "==", "线上"), cl.FilterCondition("促销", "==", "1")],
        how="and",
    )
    dlg = FilterDialog(demo)
    dlg.rows[0]["col"].setCurrentText("销售额")
    dlg.rows[0]["op"].setCurrentText("大于")
    dlg.rows[0]["val"].setText("300")
    built = dlg._build()
    app.processEvents()
    if built.df.empty or "筛选后预计" not in dlg.preview.text():
        raise AssertionError("筛选对话框没有生成预览/结果")
    return f"单条件 {len(numeric.df)} 行；AND 组合 {len(combo.df)} 行；对话框 {len(built.df)} 行"


def _project_roundtrip():
    from PySide6.QtWidgets import QApplication

    from app.ui.shell import MainWindow

    app = QApplication.instance() or QApplication(sys.argv)
    win = MainWindow()
    win.load_path(os.path.join(ROOT, "data", "demo_sales.csv"))
    win.tabs.setCurrentIndex(3)
    win.modeler.y.setCurrentText("销售额")
    win.modeler.vars.set_all(True)
    path = os.path.join(ROOT, "artifacts", "_audit_project.datalens.json")
    os.makedirs(os.path.dirname(path), exist_ok=True)
    win.save_project(path)

    win2 = MainWindow()
    win2.open_project(path)
    app.processEvents()
    ok = (
        win2.ds is not None
        and win2.ds.df.shape == win.ds.df.shape
        and [c.kind for c in win2.ds.columns] == [c.kind for c in win.ds.columns]
        and win2.modeler.y.currentText() == "销售额"
        and win2.tabs.currentIndex() == 3
    )
    os.remove(path)
    if not ok:
        raise AssertionError("项目恢复后的数据或界面状态不一致")
    return f"{win2.ds.shape_text}，恢复页签与因变量"


def _excel_roundtrip(ds):
    path = os.path.join(ROOT, "artifacts", "_audit.xlsx")
    os.makedirs(os.path.dirname(path), exist_ok=True)
    ds.df.head(500).to_excel(path, index=False)
    back = dsio.load_dataset(path)
    os.remove(path)
    return f"{back.shape_text}（写500行读回）"


def _json_roundtrip(ds):
    path = os.path.join(ROOT, "artifacts", "_audit.json")
    os.makedirs(os.path.dirname(path), exist_ok=True)
    ds.df.head(300).to_json(path, orient="records", force_ascii=False)
    back = dsio.load_dataset(path)
    os.remove(path)
    return f"{back.shape_text}，日期列={back.index_col}"


def _check_lag_no_leak(ds):
    new = dv.derive(ds, ["收盘价(元)"], ["lag1"], group_col=ds.group_col)
    col = "收盘价(元)·滞后1期"
    df = new.df
    first_days = df.groupby(ds.group_col)["日期"].min()
    bad = 0
    for code, d in first_days.items():
        v = df[(df[ds.group_col] == code) & (df["日期"] == d)][col].iloc[0]
        if not pd.isna(v):
            bad += 1  # 每组第一行的滞后值本应为空
    if bad:
        raise AssertionError(f"{bad} 只股票的首行滞后值非空，滞后可能跨实体串行")
    n = int(df.groupby(ds.group_col)[col].apply(lambda s: int(s.isna().sum())).max())
    return f"每组首行滞后为空（每组空值数≤{n}），未跨实体串行"


def _ui_check():
    from PySide6.QtWidgets import QApplication

    from app.ui.shell import MainWindow

    app = QApplication.instance() or QApplication(sys.argv)
    win = MainWindow()
    win.resize(1400, 860)
    win.load_path(CREDIT)
    app.processEvents()
    if win.overview.preview_table.rowCount() == 0:
        raise AssertionError("数据预览表为空")
    tabs = win.tabs.count()
    win.tabs.setCurrentIndex(3)
    win.modeler.y.load_specific(win.ds, list(win.ds.numeric_cols) + list(win.ds.binary_cols), prefer="是否流失")
    win.modeler.vars.load(win.ds, exclude="是否流失")
    win.modeler.vars.set_all(True)
    win.modeler.refresh()
    app.processEvents()
    n = win.modeler.eq_table.rowCount()
    if n < 3:
        raise AssertionError(f"回归页只给出 {n} 个方程")
    return f"{tabs} 个页签，Logistic 方程 {n} 条"


def _export_check():
    import shutil
    from types import SimpleNamespace

    from PySide6.QtWidgets import QApplication

    from app.ui.shell import MainWindow

    app = QApplication.instance() or QApplication(sys.argv)
    win = MainWindow()
    win.load_path(CREDIT)
    win.tabs.setCurrentIndex(1)
    win.observer.refresh()
    base = win._chart_export_dir()
    before = {d for d in os.listdir(base) if d.startswith("图表导出")}
    win.export_charts()
    created = sorted({d for d in os.listdir(base) if d.startswith("图表导出")} - before)
    if not created:
        raise AssertionError("没有生成导出目录")
    out = os.path.join(base, created[-1])
    n = len([f for f in os.listdir(out) if f.endswith(".png")])
    shutil.rmtree(out, ignore_errors=True)
    if n == 0:
        raise AssertionError("导出目录为空")

    # 导出落点必须是项目下的 exports/，不得写进数据目录
    # （旧行为把 PNG 写到数据文件同级，实际污染过 data/samples/ 并被提交进仓库）
    expected = os.path.join(win._app_root(), "exports")
    if os.path.normcase(os.path.abspath(base)) != os.path.normcase(os.path.abspath(expected)):
        raise AssertionError(f"导出落点应为 {expected}，实际 {base}")
    win.ds = SimpleNamespace(source=ASHARE + "（8 个文件）")
    folder_out = win._chart_export_dir()
    if os.path.normcase(os.path.abspath(folder_out)) != os.path.normcase(os.path.abspath(expected)):
        raise AssertionError(f"目录数据集也应导出到 {expected}，实际 {folder_out}")
    polluted = [d for d in os.listdir(os.path.dirname(CREDIT)) if d.startswith("图表导出")]
    if polluted:
        raise AssertionError(f"数据目录被污染：{polluted}")
    return f"{n} 张 PNG；目录数据集落点正确"


def _report_check():
    from PySide6.QtWidgets import QApplication

    from app.ui.shell import MainWindow

    app = QApplication.instance() or QApplication(sys.argv)
    win = MainWindow()
    win.load_path(os.path.join(ROOT, "data", "demo_sales.csv"))
    win.overview._preview()
    win.tabs.setCurrentIndex(3)
    win.modeler.y.setCurrentText("销售额")
    win.modeler.vars.set_all(True)
    win.modeler.refresh()
    app.processEvents()

    path = os.path.join(ROOT, "artifacts", "_report_audit.html")
    os.makedirs(os.path.dirname(path), exist_ok=True)
    win.export_report(path)
    if not os.path.exists(path):
        raise AssertionError("报告文件没有生成")
    text = open(path, encoding="utf-8").read()
    os.remove(path)
    for key in ("数据概览", "回归方程与参数", "<img"):
        if key not in text:
            raise AssertionError(f"报告缺少「{key}」")
    return f"{len(text) // 1024} KB，含表格与内嵌图"


def _pdf_check():
    from PySide6.QtWidgets import QApplication

    from app.ui.shell import MainWindow

    app = QApplication.instance() or QApplication(sys.argv)
    win = MainWindow()
    win.load_path(os.path.join(ROOT, "data", "demo_sales.csv"))
    win.overview._preview()
    app.processEvents()
    path = os.path.join(ROOT, "artifacts", "_audit_report.pdf")
    win.export_pdf(path)
    if not os.path.exists(path):
        raise AssertionError("PDF 没有生成")
    size = os.path.getsize(path)
    with open(path, "rb") as f:
        head = f.read(4)
    os.remove(path)
    if head != b"%PDF" or size < 20_000:
        raise AssertionError(f"PDF 内容异常：{head!r}，{size} 字节")
    return f"{size // 1024} KB"


def _async_search():
    from PySide6.QtCore import QEventLoop, QTimer
    from PySide6.QtWidgets import QApplication

    from app.ui.shell import MainWindow

    app = QApplication.instance() or QApplication(sys.argv)
    win = MainWindow()
    win.load_path(os.path.join(ROOT, "data", "demo_sales.csv"))
    win.tabs.setCurrentIndex(3)
    modeler = win.modeler
    modeler.y.setCurrentText("销售额")
    modeler.vars.set_all(True)
    modeler._start_search()
    if modeler.progress.isHidden():
        raise AssertionError("后台搜索时进度条没有出现")
    worker = modeler._worker
    if worker is None:
        raise AssertionError("后台线程没有启动")
    loop = QEventLoop()
    finished = {"ok": False}

    def _mark_finished():
        finished["ok"] = True
        loop.quit()

    worker.finished.connect(_mark_finished)
    QTimer.singleShot(60_000, loop.quit)
    loop.exec()
    if not finished["ok"]:
        current = modeler._worker
        if current is not None and current.isRunning():
            current.wait(60_000)
    app.processEvents()
    if modeler.eq_table.rowCount() == 0:
        raise AssertionError("后台搜索结束后方程表为空")
    if not modeler.go.isEnabled() or not modeler.progress.isHidden():
        raise AssertionError("后台搜索结束后没有恢复按钮/进度条")
    return f"后台完成 {modeler.eq_table.rowCount()} 条方程"


def _edit_check():
    from PySide6.QtWidgets import QApplication

    from app.ui.shell import MainWindow

    app = QApplication.instance() or QApplication(sys.argv)
    win = MainWindow()
    win.load_path(os.path.join(ROOT, "data", "demo_sales.csv"))
    app.processEvents()
    table = win.overview.preview_table
    headers = [table.horizontalHeaderItem(i).text() for i in range(table.columnCount())]
    col = headers.index("销售额")
    uid_before = win.ds.uid
    table.item(0, col).setText("999.5")
    app.processEvents()
    if abs(float(win.ds.df.iloc[0]["销售额"]) - 999.5) > 1e-9:
        raise AssertionError("预览表修改没有写回 Dataset")
    if win.ds.uid == uid_before:
        raise AssertionError("修改数据后没有使模型缓存失效")
    table.item(0, col).setText("abc")
    app.processEvents()
    if abs(float(win.ds.df.iloc[0]["销售额"]) - 999.5) > 1e-9:
        raise AssertionError("非法输入没有回退")
    return "写入生效、缓存失效，非法值被拒绝并回退"


def _full_edit_check():
    from PySide6.QtWidgets import QApplication

    from app.ui.edit_dialog import EditTableDialog

    app = QApplication.instance() or QApplication(sys.argv)
    ds = dsio.load_dataset(os.path.join(ROOT, "data", "demo_sales.csv"))
    dlg = EditTableDialog(ds)
    model = dlg.model
    col = ds.df.columns.get_loc("销售额")
    old = ds.df.iloc[500]["销售额"]
    if not model.setData(model.index(500, col), "777.7"):
        raise AssertionError("全表编辑写入被拒绝")
    if abs(float(ds.df.iloc[500]["销售额"]) - 777.7) > 1e-9:
        raise AssertionError("全表编辑没有写回 Dataset")
    model.undo()
    if abs(float(ds.df.iloc[500]["销售额"]) - float(old)) > 1e-9:
        raise AssertionError("撤销没有恢复原值")
    model.redo()
    if abs(float(ds.df.iloc[500]["销售额"]) - 777.7) > 1e-9:
        raise AssertionError("重做没有恢复修改")
    if model.setData(model.index(500, col), "abc"):
        raise AssertionError("非法输入不应写入")
    if abs(float(ds.df.iloc[500]["销售额"]) - 777.7) > 1e-9:
        raise AssertionError("非法输入改变了数据")
    app.processEvents()
    return "写入/撤销/重做/非法拒绝全部正常"


def _history_check():
    from PySide6.QtWidgets import QApplication

    from app.ui.shell import MainWindow

    app = QApplication.instance() or QApplication(sys.argv)
    win = MainWindow()
    win.load_path(os.path.join(ROOT, "data", "demo_sales.csv"))
    app.processEvents()
    if not win.history.entries:
        raise AssertionError("加载数据后没有生成操作历史")
    win._log("自检", "写入一条测试记录")
    if win.history_table.rowCount() == 0:
        raise AssertionError("历史表没有显示记录")
    if win.history_table.item(0, 1).text() != "自检":
        raise AssertionError("历史表不是最新记录在最上面")
    if "操作记录" not in win._report_html():
        raise AssertionError("报告里没有操作记录小节")
    return f"{len(win.history.entries)} 条记录，最近：自检"


def _structure_check(demo):
    from PySide6.QtWidgets import QApplication

    from app.ui.edit_dialog import EditTableDialog

    app = QApplication.instance() or QApplication(sys.argv)
    ds = dsio.load_dataset(os.path.join(ROOT, "data", "demo_sales.csv"))
    rows, cols = ds.df.shape
    label = edit_core.add_row(ds)
    if len(ds.df) != rows + 1:
        raise AssertionError("添加行没有生效")
    edit_core.add_column(ds, "新增列", "numeric")
    if ds.info("新增列").kind != "numeric" or ds.df.shape[1] != cols + 1:
        raise AssertionError("添加列没有生效")
    edit_core.delete_rows(ds, [label])
    edit_core.delete_columns(ds, ["新增列"])
    if ds.df.shape != (rows, cols):
        raise AssertionError("删除行列后形状没有恢复")

    dlg = EditTableDialog(ds)
    dlg._add_row()
    if len(ds.df) != rows + 1:
        raise AssertionError("对话框添加行没有生效")
    dlg._undo()
    if len(ds.df) != rows:
        raise AssertionError("结构撤销没有恢复行数")
    return "增行/增列/删行/删列/结构撤销均正常"


def _history_filter_check():
    from PySide6.QtWidgets import QApplication

    from app.ui.shell import MainWindow

    app = QApplication.instance() or QApplication(sys.argv)
    win = MainWindow()
    win.load_path(os.path.join(ROOT, "data", "demo_sales.csv"))
    app.processEvents()
    win._log("测试动作A", "alpha 关键字")
    win._log("测试动作B", "beta")
    win.history_search.setText("alpha")
    app.processEvents()
    if win.history_table.rowCount() != 1:
        raise AssertionError(f"历史筛选应剩 1 条，实际 {win.history_table.rowCount()}")
    if win.history_table.item(0, 1).text() != "测试动作A":
        raise AssertionError("历史筛选结果不正确")
    path = os.path.join(ROOT, "artifacts", "_audit_history.md")
    win.export_history(path)
    text = open(path, encoding="utf-8").read()
    os.remove(path)
    if "# DataLens 分析日志" not in text or "测试动作A" not in text:
        raise AssertionError("Markdown 导出内容不完整")
    win.history_search.clear()
    return "关键字筛选 1 条，Markdown 导出正常"


def _busy_check():
    from PySide6.QtWidgets import QApplication

    from app.ui.shell import MainWindow

    app = QApplication.instance() or QApplication(sys.argv)
    win = MainWindow()
    win.load_path(os.path.join(ROOT, "data", "demo_sales.csv"))
    win.tabs.setCurrentIndex(1)
    seen = []
    win.observer.busy.connect(lambda text: seen.append(text))
    win.observer.col.setCurrentText("销售额")
    win.observer.refresh()
    app.processEvents()
    if not seen:
        raise AssertionError("生图时没有发出进度信号")
    if not win.busy_bar.isHidden():
        raise AssertionError("生图结束后进度条没有收起")
    return f"显示「{seen[-1]}」后自动收起"


def _row_click_check():
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QApplication

    from app.ui.shell import MainWindow

    app = QApplication.instance() or QApplication(sys.argv)
    win = MainWindow()
    win.resize(1400, 860)
    win.load_path(CREDIT)
    win.tabs.setCurrentIndex(3)
    win.show()
    app.processEvents()
    items = win.modeler.vars._list.checkboxes()
    if not win.modeler.vars.selected():
        raise AssertionError("加载数据后没有默认勾选任何变量")
    if "已选" not in win.modeler.sel_count.text():
        raise AssertionError("没有显示已选变量计数")
    check = items[0]
    check.setChecked(False)
    QTest.mouseClick(check, Qt.LeftButton, pos=check.rect().center())
    app.processEvents()
    if not check.isChecked():
        raise AssertionError("点击整行空白处没有勾选变量")
    return "默认勾选、已选计数、整行点击均正常"


def _theme_check():
    from PySide6.QtWidgets import QApplication

    from app.ui.shell import MainWindow

    app = QApplication.instance() or QApplication(sys.argv)
    win = MainWindow()
    win.load_path(CREDIT)
    win.toggle_theme()
    sheet = win.styleSheet()
    dark = "background: #16181d" in sheet
    panel_dark = "QTextBrowser#Explain { background: #1d2026" in sheet
    inline = win.explain_view.styleSheet()
    win.toggle_theme()
    if not dark:
        raise AssertionError("深色样式未生效")
    if not panel_dark:
        raise AssertionError("深色样式未覆盖右侧结论面板")
    if inline:
        raise AssertionError(f"结论面板仍有硬编码样式：{inline[:40]}")
    return "浅/深可切换，结论面板跟随主题"


def _curve_fills_axes(ds):
    """用户反馈：幂函数曲线像和坐标轴不是一套。量化标准=曲线纵向至少占轴高 25%。"""
    from app.core import plots as P

    m = mdl.fit_single(ds, "销售额", "访客数", "power")
    pair = ds.df[["销售额", "访客数"]].dropna()
    out = {}
    for view in ("focus", "full", "log"):
        fig = P.plot_fit(m, pair, "访客数", "销售额", view=view)
        ax = fig.axes[0]
        lo, hi = ax.get_ylim()
        if view == "log":
            import math as _m

            frac = (_m.log(m.curve["fit"].max()) - _m.log(m.curve["fit"].min())) / (
                _m.log(hi) - _m.log(lo))
        else:
            frac = (m.curve["fit"].max() - m.curve["fit"].min()) / (hi - lo)
        out[view] = frac
    if out["focus"] < 0.25:
        raise AssertionError(f"聚焦模式下曲线只占轴高 {out['focus']:.1%}，仍然被压扁")
    if out["full"] >= out["focus"]:
        raise AssertionError(f"聚焦模式没有比全量模式更聚焦（{out['focus']:.2f} vs {out['full']:.2f}）")
    clipped = getattr(P.plot_fit(m, pair, "访客数", "销售额", view="focus"), "clipped_note", "")
    return (f"曲线占轴高 聚焦 {out['focus']:.0%} / 全量 {out['full']:.0%} / 对数 {out['log']:.0%}；"
            f"{clipped or '无裁切'}")


def _pyinstaller_check():
    import importlib.util
    import shutil

    found = importlib.util.find_spec("PyInstaller") is not None
    exe = shutil.which("pyinstaller")
    if not found:
        raise AssertionError("未安装 PyInstaller（pip install pyinstaller 后可打包）")
    hint = "" if exe else "；注意 pip --user 装的命令行入口不在 PATH，用 python -m PyInstaller 调用"
    return f"模块可用{hint}"


if __name__ == "__main__":
    raise SystemExit(main())

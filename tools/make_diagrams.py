"""生成软件结构图与 UML 图（架构 / 类图 / 时序图 / 模块依赖）。

用法：python3 tools/make_diagrams.py
输出：docs/diagrams/*.svg 与 *.png，以及可直接双击查看的 docs/结构图.html

模块依赖关系是用 ast 从源码真实抽取的，代码结构变了重跑即可。
"""
from __future__ import annotations

import ast
import os
import sys

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib.patches import FancyArrowPatch, FancyBboxPatch  # noqa: E402

matplotlib.rcParams["font.sans-serif"] = ["PingFang SC", "Heiti SC", "Microsoft YaHei", "Arial"]
matplotlib.rcParams["axes.unicode_minus"] = False

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "docs", "diagrams")
os.makedirs(OUT, exist_ok=True)

INK = "#1f2937"
BLUE = "#2563eb"
GREEN = "#059669"
ORANGE = "#f97316"
PURPLE = "#7c3aed"
GREY = "#6b7280"
LIGHT = "#f3f4f6"
BORDER = "#d6d9de"


def canvas(w_in, h_in):
    fig = plt.figure(figsize=(w_in, h_in), dpi=150)
    ax = fig.add_axes([0, 0, 1, 1])
    ax.set_xlim(0, 100)
    ax.set_ylim(0, 100)
    ax.axis("off")
    return fig, ax


def box(ax, x, y, w, h, title, lines=None, color=BLUE, fill="#ffffff", fontsize=9.5):
    ax.add_patch(FancyBboxPatch((x, y), w, h, boxstyle="round,pad=0.6,rounding_size=1.2",
                                linewidth=1.4, edgecolor=color, facecolor=fill))
    ax.text(x + w / 2, y + h - 2.6, title, ha="center", va="top", fontsize=fontsize,
            fontweight="bold", color=INK)
    if lines:
        body = "\n".join(lines)
        ax.text(x + w / 2, y + h - 6.6, body, ha="center", va="top", fontsize=fontsize - 1.6,
                color=GREY, linespacing=1.45)


def arrow(ax, p0, p1, color=GREY, style="-|>", dashed=False, label=None, lw=1.4, rad=0.0):
    ax.add_patch(FancyArrowPatch(p0, p1, arrowstyle=style, mutation_scale=12, linewidth=lw,
                                 color=color, linestyle=(0, (4, 3)) if dashed else "-",
                                 connectionstyle=f"arc3,rad={rad}"))
    if label:
        ax.text((p0[0] + p1[0]) / 2, (p0[1] + p1[1]) / 2 + 1.2, label, ha="center", va="bottom",
                fontsize=8, color=color)


def title(ax, text, sub=None):
    ax.text(1.5, 98.2, text, ha="left", va="top", fontsize=14, fontweight="bold", color=INK)
    if sub:
        ax.text(1.5, 94.4, sub, ha="left", va="top", fontsize=9, color=GREY)


def save(fig, name):
    fig.savefig(os.path.join(OUT, f"{name}.png"))
    fig.savefig(os.path.join(OUT, f"{name}.svg"))
    plt.close(fig)
    print("  生成", f"docs/diagrams/{name}.png / .svg")


# ============ 1. 分层架构与数据流 ============
def node(ax, x, y_top, w, title_text, lines=None, color=BLUE, fill="#ffffff", fs=9.3, sub_fs=8.3):
    """按内容自动算高度的方框，返回矩形（供箭头精确取边）。"""
    n = len(lines) if lines else 0
    h = (8.8 + 3.2 * n) if lines else 6.6
    ax.add_patch(FancyBboxPatch((x, y_top - h), w, h, boxstyle="round,pad=0.5,rounding_size=1.1",
                                linewidth=1.5, edgecolor=color, facecolor=fill))
    ax.text(x + w / 2, y_top - (3.6 if lines else h / 2), title_text, ha="center", va="center",
            fontsize=fs, fontweight="bold", color=INK)
    if lines:
        yy = y_top - 7.0
        for ln in lines:
            ax.text(x + w / 2, yy, ln, ha="center", va="center", fontsize=sub_fs, color=GREY)
            yy -= 3.2
    return {"x": x, "y": y_top - h, "w": w, "h": h, "top": y_top, "cx": x + w / 2,
            "cy": y_top - h / 2}


def layout(ax, rows, gap=2.4, top=92.0, left=1.5, right=98.5):
    """整行自动排版：每行高度取该行最高节点，行间接口留给箭头。"""
    placed = {}
    y = top
    for row in rows:
        def _h(n):
            return (8.8 + 3.2 * len(n.get("l") or [])) if n.get("l") else 6.6
        rh = max((_h(n) for n in row), default=7.0)
        widths = [n["w"] for n in row]
        total = sum(widths)
        slack = (right - left) - total
        step = slack / max(len(row) - 1, 1) if len(row) > 1 else 0
        x = left
        for ni, n in enumerate(row):
            if isinstance(n, dict):
                r = node(ax, x, y, n["w"], n["t"], n.get("l"), n.get("c", BLUE), n.get("f", "#ffffff"))
                placed[n["k"]] = r
                x += n["w"] + step
            else:
                x += n  # 占位宽度
        y -= rh + gap
    return placed, y


def link(ax, a, b, color=GREY, label=None, dashed=False, rad=0.0, mode="v"):
    if mode == "v":
        p0, p1 = (a["cx"], a["y"]), (b["cx"], b["top"])
    elif mode == "h":
        p0, p1 = (a["x"] + a["w"], a["cy"]), (b["x"], b["cy"])
    else:
        p0, p1 = (a["x"] + a["w"] - 1, a["top"]), (b["x"] + b["w"], b["y"])
    arrow(ax, p0, p1, color=color, dashed=dashed, rad=rad, lw=1.3)
    if label:
        ax.text((p0[0] + p1[0]) / 2 + 1.0, (p0[1] + p1[1]) / 2, label, ha="left", va="center",
                fontsize=8, color=color)


def diagram_architecture():
    fig, ax = canvas(11.8, 8.4)
    title(ax, "DataLens 分层架构与数据流",
          "界面层只负责输入与呈现，统计与金融计算全在 core 层；两层之间只传 Dataset 与 DataFrame")

    spec = [
        [
            {"k": "src", "w": 22, "t": "数据源", "l": ["单个 CSV/Excel/JSON 或同结构目录"], "c": ORANGE},
            {"k": "demo", "w": 19, "t": "演示数据", "l": ["make_demo_dataset()"], "c": ORANGE},
            {"k": "exp", "w": 20, "t": "导出", "l": ["图表 PNG", "结果表 CSV"], "c": GREY},
        ],
        [
            {"k": "io", "w": 44, "t": "接入层  app/core/io.py",
             "l": ["load_dataset() 嗅探编码·推断类型　load_folder() 多文件合并", "标识列 / 泄漏列识别 · 空列丢弃"], "c": BLUE},
            {"k": "ds", "w": 26, "t": "Dataset", "l": ["df · columns[] · warnings", "model_pool / index_col / group_col"],
             "c": GREEN, "f": "#ecfdf5"},
        ],
        [
            {"k": "stats", "w": 23, "t": "描述与对比", "c": PURPLE,
             "l": ["core/stats.py", "异常×4 · 分组检验 · 环比"]},
            {"k": "models", "w": 23, "t": "回归与分类", "c": PURPLE,
             "l": ["core/models.py", "search_equations · fit_logit"]},
            {"k": "tvm", "w": 23, "t": "货币时间价值", "c": PURPLE,
             "l": ["core/tvm.py", "npv/irr · 还款 · 久期凸度"]},
            {"k": "derive", "w": 23, "t": "时序派生", "c": PURPLE,
             "l": ["core/derive.py", "收益率/差分/滞后 · 防串行"]},
        ],
        [
            {"k": "plots", "w": 97, "t": "绘图层  core/plots.py — 每个函数返回一个 Figure，主题感知可重染",
             "l": ["plot_trend · plot_distribution · plot_group_compare · plot_fit(view=聚焦/全量/对数) · "
                   "plot_validation · plot_logit_validation · plot_npv_curve · plot_returns"], "c": BLUE},
        ],
        [
            {"k": "ui", "w": 97, "t": "界面层  app/ui — MainWindow（工具栏 / 变量树 / 五个页签 / 说明面板）",
             "l": ["① 总览　② 变化·范围·异常　③ 对比　④ 回归方程与验证　⑤ 货币时间价值",
                   "复用控件：ColumnCombo · MultiColumnList · PlotArea · Card"], "c": GREEN},
        ],
    ]
    flat = [n for row in spec for n in row]
    lookup = {n["k"]: n for n in flat}
    rows = [[lookup[n["k"]] for n in row] for row in spec]
    P, bottom = layout(ax, [[dict(v) for v in row] for row in rows])

    link(ax, P["src"], P["io"])
    link(ax, P["demo"], P["io"], rad=-0.2)
    link(ax, P["io"], P["ds"], mode="h", label="构造")
    for k in ("stats", "models", "tvm", "derive"):
        link(ax, P["ds"], P[k], color=PURPLE, rad=0.05)
        link(ax, P[k], P["plots"], color=PURPLE)
    link(ax, P["plots"], P["ui"], label="Figure 嵌入画布")
    link(ax, P["ui"], P["exp"], mode="up", dashed=True, label="savefig")
    save(fig, "01_架构与数据流")


# ============ 2. UML 类图 ============
def uml_class(ax, x, y_top, w, name, attrs, methods, color=BLUE):
    """UML 三格类框，高度按内容算，返回矩形。"""
    h = 6.4 + 3.0 * (len(attrs) + len(methods)) + 1.6
    ax.add_patch(FancyBboxPatch((x, y_top - h), w, h, boxstyle="round,pad=0.35,rounding_size=0.8",
                                linewidth=1.5, edgecolor=color, facecolor="#ffffff"))
    ax.text(x + w / 2, y_top - 3.2, name, ha="center", va="center", fontsize=9.6,
            fontweight="bold", color=INK)
    ax.plot([x, x + w], [y_top - 5.6, y_top - 5.6], color=BORDER, lw=1)
    yy = y_top - 8.4
    for a in attrs:
        ax.text(x + 1.4, yy, a, ha="left", va="center", fontsize=8.2, color="#374151")
        yy -= 3.0
    ax.plot([x, x + w], [yy + 1.5, yy + 1.5], color=BORDER, lw=1)
    for m in methods:
        ax.text(x + 1.4, yy, m, ha="left", va="center", fontsize=8.2, color=GREY)
        yy -= 3.0
    return {"x": x, "y": y_top - h, "w": w, "h": h, "top": y_top, "cx": x + w / 2, "cy": y_top - h / 2}


def comp(ax, a, b, label):
    """组合关系：从 b 顶边连到 a 右边，靠近 a 一侧画菱形。"""
    p0 = (b["cx"], b["top"])
    p1 = (a["x"] + a["w"], a["cy"])
    ax.add_patch(FancyArrowPatch(p0, p1, arrowstyle="-", linewidth=1.3, color=GREEN,
                                 connectionstyle="arc3,rad=0"))
    dx, dy = p1[0] - 2.2, p1[1]
    ax.add_patch(plt.Polygon([[dx, dy], [dx + 2.2, dy + 1.5], [dx + 4.4, dy], [dx + 2.2, dy - 1.5]],
                             closed=True, facecolor="#ffffff", edgecolor=GREEN, lw=1.3))
    ax.text((p0[0] + p1[0]) / 2, (p0[1] + p1[1]) / 2 + 1.6, label, ha="center", fontsize=8.2, color=GREEN)


def dep(ax, a, b, label, color=GREY):
    arrow(ax, (a["cx"], a["y"] if b["top"] < a["y"] else a["cy"]),
          (b["cx"], b["top"] if b["top"] < a["y"] else b["cy"]),
          color=color, dashed=True, rad=0.0)
    ax.text((a["cx"] + b["cx"]) / 2, (a["cy"] + b["cy"]) / 2 + 1.6, label, ha="center",
            fontsize=8, color=color)


def stack(ax, x, w, top, items, gap=4.5):
    """同一列里自上而下摆放 UML 类框，返回 name→rect。"""
    out, y = {}, top
    for name, attrs, methods, color in items:
        r = uml_class(ax, x, y, w, name, attrs, methods, color)
        out[name] = r
        y = r["y"] - gap
    return out


def comp_v(ax, upper, lower, label, color=GREEN):
    """列内组合：下框顶边 → 上框底边，菱形贴上框。"""
    x = (upper["cx"] + lower["cx"]) / 2
    y0, y1 = lower["top"], upper["y"]
    ax.plot([x, x], [y0, y1], color=color, lw=1.3)
    ax.add_patch(plt.Polygon([[x, y1], [x - 2.0, y1 + 2.2], [x, y1 + 4.4], [x + 2.0, y1 + 2.2]],
                             closed=True, facecolor="#ffffff", edgecolor=color, lw=1.3))
    ax.text(x + 2.6, (y0 + y1) / 2, label, ha="left", va="center", fontsize=8.2, color=color)


def diagram_classes():
    fig, ax = canvas(12.8, 8.8)
    title(ax, "UML 类图（数据结构与界面骨架）",
          "菱形=组合（生命周期归属）　虚线箭头=依赖（调用）　方法只列对外接口")

    A = stack(ax, 1.5, 26, 88, [
        ("Dataset", ["df: DataFrame", "columns: list[ColumnInfo]", "source / warnings",
                     "index_col / group_col: str"],
         ["numeric_cols", "binary_cols", "model_pool", "suspect_cols", "summary_frame()"], GREEN),
        ("ColumnInfo", ["name / kind / original_dtype", "missing / missing_ratio", "distinct",
                        "suspect: str"], ["is_numeric"], GREEN),
    ])
    B = stack(ax, 30.5, 30, 88, [
        ("ModelResult", ["name / family / equation", "target / predictors", "coef: list[CoefRow]",
                         "metrics / diagnostics", "curve / residual / roc / confusion", "kind: ols | logit"],
         ["headline_metrics()", "equation_frame()", "score"], BLUE),
        ("CoefRow", ["term / value", "std_err / t / p"], ["significant"], BLUE),
        ("Family", ["key / label / template", "requires_positive_x"], ["design_single(x)"], BLUE),
    ])
    C = stack(ax, 64, 33, 88, [
        ("MainWindow(QMainWindow)", ["ds: Dataset", "tabs: QTabWidget", "explain_view: QTextBrowser"],
         ["open_file() / open_folder()", "load_folder_path()", "derive_columns()",
          "export_charts()", "toggle_theme()"], ORANGE),
        ("页签（QWidget 子类）", ["OverviewTab · ObserverTab", "ComparatorTab · ModelerTab",
                                "TvmTab（⑤ 单独文件）"],
         ["set_dataset(ds)", "explain: Signal(str)"], ORANGE),
        ("OutlierResult", ["method_key", "mask: Series", "bounds / count / ratio"],
         ["detail　← stats.detect_outliers()"], PURPLE),
    ])

    comp_v(ax, A["Dataset"], A["ColumnInfo"], "1 — 1..*")
    comp_v(ax, B["ModelResult"], B["CoefRow"], "1 — 1..*")
    x = B["CoefRow"]["cx"]
    ax.plot([x, x], [B["CoefRow"]["y"], B["Family"]["top"]], color=BLUE, lw=1.2)
    ax.text(x + 2.2, (B["CoefRow"]["y"] + B["Family"]["top"]) / 2, "使用", fontsize=8.2, color=BLUE)
    comp_v(ax, C["MainWindow(QMainWindow)"], C["页签（QWidget 子类）"], "◆ 5 个", ORANGE)

    # 跨列依赖：界面读写数据对象
    arrow(ax, (C["MainWindow(QMainWindow)"]["x"], C["MainWindow(QMainWindow)"]["cy"]),
          (A["Dataset"]["x"] + A["Dataset"]["w"], A["Dataset"]["cy"] + 2),
          color=GREY, dashed=True, rad=0.16)
    ax.text(45, 47.5, "MainWindow 持有并读写 Dataset（所有页签共用同一份）", fontsize=8.2, color=GREY, ha="center")
    save(fig, "02_UML类图")


# ============ 3. UML 时序图：生成关系方程 ============
def diagram_sequence():
    fig, ax = canvas(12.6, 8.4)
    title(ax, "UML 时序图：点「生成关系方程」之后发生了什么",
          "竖直虚线是对象的生命线；编号即调用顺序；虚线框标出二分类与连续变量的不同路径")

    actors = [("ModelerTab", 7, BLUE), ("search_equations", 24.5, PURPLE), ("drop_target_clones", 42, PURPLE),
              ("fit_single / multi", 60, GREEN), ("fit_logit", 77.5, ORANGE), ("plots → PlotArea", 92, BLUE)]
    top, bottom = 84, 6
    for name, x, color in actors:
        box(ax, x - 7, top, 14, 6, name, color=color, fontsize=8.2)
        ax.plot([x, x], [top - 1, bottom], color=BORDER, lw=1.2, ls=(0, (3, 3)))

    y = top - 8
    step = 9.0

    def m(x0, x1, text, color=INK, dashed=False, note=None, selfmsg=False):
        nonlocal y
        if selfmsg:
            ax.text(x0 + 2.2, y + 1.0, text, ha="left", va="center", fontsize=8.4, color=color)
            arrow(ax, (x0, y - 1.6), (x0, y - 4.6), color=color, rad=0.9, lw=1.2)
        else:
            arrow(ax, (x0, y), (x1, y), color=color, dashed=dashed, lw=1.3)
            ax.text((x0 + x1) / 2, y + 1.6, text, ha="center", va="bottom", fontsize=8.4, color=color)
        if note:
            ax.text((x0 + x1) / 2 if not selfmsg else x0 + 16, y - (6.2 if selfmsg else 3.4), note,
                    ha="center", va="top", fontsize=7.6, color=GREY)
        y -= step

    m(7, 24.5, "1  refresh(y, xs)", note="界面把因变量与勾选的自变量交给内核")
    m(24.5, 42, "2  drop_target_clones(y, xs)")
    m(42, 24.5, "3  keep / clones", dashed=True,
      note="纯度≥98%(二分类) 或 η²≥0.98(连续) 或 |r|≥0.99 → 判为重复标签")
    m(24.5, 24.5, "4  binary_target(y) 判定因变量类型", color=PURPLE, selfmsg=True)

    y_alt_top = y + 6
    ax.add_patch(FancyBboxPatch((45, bottom + 8), 52, y_alt_top - (bottom + 8),
                                boxstyle="round,pad=0.4,rounding_size=1", linewidth=1.2,
                                edgecolor=GREY, facecolor="#fafafa", linestyle=(0, (5, 4)), zorder=0))
    ax.text(46.5, y_alt_top - 2.5, "alt", fontsize=9, fontweight="bold", color=GREY)
    m(24.5, 77.5, "5a  fit_logit(单变量 / 两两 / 全池)", color=ORANGE,
      note="Newton-Raphson 极大似然；AUC / KS / 混淆矩阵 / 5 折 CV")
    ax.plot([45, 97], [y + 0.7, y + 0.7], color=GREY, lw=1, ls=(0, (4, 4)))
    m(24.5, 60, "5b  fit_single × 7 个模型族", color=GREEN)
    m(24.5, 60, "6  fit_multi 两两 + 全变量", color=GREEN,
      note="对数/幂模型做 Duan smearing，R² 统一到原始尺度后才排序")
    m(24.5, 7, "7  排序后的 ModelResult 列表", color=BLUE, dashed=True,
      note="界面填表；选中一行 → plot_fit(view=聚焦/全量/对数) + plot_validation")
    save(fig, "03_UML时序图")


# ============ 4. 模块依赖（ast 真实抽取） ============
def collect_edges():
    """解析 app/**/*.py 的 import，得到 {模块: 依赖集合}。

    要处理三种写法：`from ..core import io`（两级相对）、`from .tabs import x`（同级）、
    `from app.core import tvm`（绝对）。之前只认同级，导致图上没有箭头。
    """
    files = {}
    for sub in ("core", "ui"):
        d = os.path.join(ROOT, "app", sub)
        for f in sorted(os.listdir(d)):
            if f.endswith(".py") and f != "__init__.py":
                files[f"{sub}/{f[:-3]}"] = os.path.join(d, f)
    # app/main.py 也要算进来，否则图上它是个没有出边的孤岛
    top_main = os.path.join(ROOT, "app", "main.py")
    if os.path.exists(top_main):
        files["ui/main"] = top_main
    known = set(files)
    edges = {m: set() for m in files}
    for mod, path in files.items():
        sub = mod.split("/")[0]
        pkg = ["app", sub] if path.endswith(os.path.join(sub, os.path.basename(path))) else ["app"]
        tree = ast.parse(open(path, encoding="utf-8").read())
        for node in ast.walk(tree):
            if not isinstance(node, ast.ImportFrom):
                continue
            level = node.level or 0
            if level == 0:
                parts = (node.module or "").split(".")
                if len(parts) >= 2 and parts[0] == "app":
                    base = ["app"] + parts[1:]
                    for a in node.names:
                        for cand in ("/".join(base + [a.name]), "/".join(base)):
                            if cand in known:
                                edges[mod].add(cand)
                continue
            base = pkg[: len(pkg) - (level - 1)]
            if node.module:
                base = base + node.module.split(".")
            for a in node.names:
                cands = ["/".join(base + [a.name]), "/".join(base)]
                for cand in cands:
                    cand = cand.replace("app/", "")
                    if cand in known:
                        edges[mod].add(cand)
        edges[mod].discard(mod)
    return edges


def diagram_dependencies():
    edges = collect_edges()
    pos = {
        "core/io": (10, 78), "core/stats": (30, 88), "core/models": (30, 66),
        "core/tvm": (52, 88), "core/derive": (52, 66), "core/plots": (76, 78),
        "ui/widgets": (10, 40), "ui/tabs": (34, 40), "ui/tvm_tab": (60, 40),
        "ui/shell": (34, 14), "ui/main": (70, 14),
    }
    fig, ax = canvas(11.4, 7.4)
    title(ax, "模块依赖图（由 ast 从源码抽取，非手工维护）",
          "箭头 A→B 表示 A 引用 B。core 不反向依赖 ui；ui 是唯一同时碰 Qt 与 matplotlib 的边界层")
    ax.text(2, 52.5, "↑ core 层（纯计算，不碰 Qt）", fontsize=8.6, color=GREY)
    ax.text(2, 8.5, "↓ ui 层（Qt + matplotlib 的唯一边界）", fontsize=8.6, color=GREY)
    rects = {}
    for m, (x, y) in pos.items():
        rects[m] = node(ax, x - 8.6, y, 17.2, m, color=BLUE if m.startswith("core") else GREEN, fs=8.8)
    for src, ds in sorted(edges.items()):
        if src not in rects:
            continue
        for d in sorted(ds):
            if d not in rects:
                continue
            a, b = rects[src], rects[d]
            x0, y0 = a["cx"], (a["y"] if b["top"] < a["y"] else a["cy"])
            x1, y1 = b["cx"], (b["top"] if b["top"] < a["y"] else b["cy"])
            arrow(ax, (x0, y0), (x1, y1), color=GREY, dashed=True, lw=1.0, rad=0.1)
    n_edges = sum(len(v) for v in edges.values())
    ax.text(50, 3.5, f"共 {len(edges)} 个模块、{n_edges} 条 import 关系；新增模块后重跑本脚本即可。",
            fontsize=8.2, color=GREY, ha="center")
    save(fig, "04_模块依赖")


def write_html():
    svgs = ["01_架构与数据流", "02_UML类图", "03_UML时序图", "04_模块依赖"]
    parts = ["""<!doctype html><html lang="zh"><head><meta charset="utf-8">
<title>DataLens 结构图</title><style>
body{font-family:-apple-system,"PingFang SC","Microsoft YaHei",sans-serif;background:#f7f8fa;color:#1f2937;margin:0;padding:28px}
h1{font-size:20px;margin:0 0 4px}p.sub{color:#6b7280;margin:0 0 22px;font-size:13px}
section{background:#fff;border:1px solid #e6e8eb;border-radius:12px;padding:16px 18px;margin-bottom:22px}
h2{font-size:15px;margin:0 0 10px}svg{width:100%;height:auto}
.note{font-size:12.5px;color:#6b7280;margin-top:8px;line-height:1.7}
</style></head><body><h1>DataLens 结构图</h1>
<p class="sub">由 <code>tools/make_diagrams.py</code> 生成；改代码后重跑即可更新。</p>"""]
    for i, s in enumerate(svgs):
        path = os.path.join(OUT, f"{s}.svg")
        with open(path, encoding="utf-8") as f:
            svg = f.read()
        import re

        svg = re.sub(r'<\?xml.*?\?>', '', svg, flags=re.S)
        parts.append(f"<section><h2>{s.replace('_', ' ', 1)}</h2>{svg}</section>")
    parts.append("""<section><h2>怎么读这几张图</h2><div class="note">
1) 想知道某个功能在哪：先看架构图的五个页签，再顺着箭头找到 core 里的模块。<br>
2) 想知道数据怎么流动：架构图里橙色（数据源）→ 蓝色（接入）→ 绿色（Dataset）→ 紫色（计算）→ 蓝色（绘图）→ 绿色（界面）。<br>
3) 想知道一次点击发生了什么：时序图，编号即调用顺序，虚线框是二分类/连续变量的分支。<br>
4) 想知道改一个文件会影响谁：依赖图，箭头方向就是 import 方向。</div></section></body></html>""")
    out = os.path.join(ROOT, "docs", "结构图.html")
    with open(out, "w", encoding="utf-8") as f:
        f.write("".join(parts))
    print("  生成 docs/结构图.html（双击打开）")


if __name__ == "__main__":
    print("生成结构图：")
    diagram_architecture()
    diagram_classes()
    diagram_sequence()
    diagram_dependencies()
    write_html()

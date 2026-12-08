# DataLens — 数据分析与回归建模桌面软件

面向"给定数据集 → 描述 → 对比 → 回归建模"的一体化桌面工具。列名不写死，单个 CSV / Excel / JSON、或整个同结构文件目录都能直接加载。已用两份真实数据验证：银行客户流失表（10,127 行）与上证 A 股日线面板（仓库内附 8 只股票样本，本地完整数据为 1095 个分文件）。

## 运行

```bash
cd DataLens
python3 -m pip install -r requirements.txt
python3 run_data_lens.py                 # 打开后点「载入演示数据」即可体验完整流程
python3 run_data_lens.py 你的数据.csv     # 直接带数据启动
python3 run_data_lens.py 某个数据目录      # 多文件合并（如上证A股日线文件夹）
```

Windows 上把 `python3` 换成 `python` 即可。顶部菜单：**文件**（打开数据 / 文件夹 / 项目，保存项目，演示数据）、**数据处理**（全表编辑 / 数据清洗 / 按条件筛选行 / 时序派生列）、**导出**（PNG / HTML / PDF），右侧是深色浅色切换。

## 一键启动（Windows）

双击仓库根目录的 **`启动DataLens.bat`** 即可，不需要先打开终端：

- 自动在 `py` 启动器、Anaconda / Miniconda、PATH 和常见安装目录里找一个 **Python 3.10+ 且依赖齐全** 的解释器（本机装的 `D:\python\python.exe` 如果坏了会被自动跳过）；
- 缺少依赖时会询问是否执行 `pip install -r requirements.txt`；
- 把数据文件或文件夹直接拖到 bat 上（或 `启动DataLens.bat "D:\数据\销售.csv"`）可以带数据启动；
- 默认保留控制台窗口，启动失败能看到报错；`启动DataLens.bat -Quiet` 用 `pythonw` 后台启动，不留窗口；
- `启动DataLens.bat -Check` 只体检不启动，打印选中的解释器、pandas / PySide6 版本并试导入界面模块；
- 想强制指定解释器，设环境变量 `DATALENS_PYTHON` 为 `python.exe` 的完整路径。

bat 只负责转交参数，真正逻辑在 `launch.ps1`；两个文件都要和 `run_data_lens.py` 放在同一目录。

## 自检

```bash
python3 tests/smoke_core.py    # 分析内核（不需要界面）
python3 tests/smoke_ui.py      # 离屏跑通五个页签并截图到 artifacts/shots/
python3 tests/smoke_real.py    # 用 data/samples 的两份真实数据走一遍界面，含 Logistic 与派生列
python3 tests/smoke_dialogs.py # 驱动真实的文件/目录选择框：选中、确定、取消、空目录
python3 tests/smoke_tvm.py     # 货币时间价值内核，逐条用课件口径手算值断言
python3 tests/smoke_tvm_ui.py  # 页签⑤四个子面板的界面自检
python3 tests/audit_features.py # 按作业七条要求逐项体检（56 项）
python3 -m pyflakes app        # 静态检查：未使用的导入/变量（pip install pyflakes）
```

自检脚本会自己把标准输出切到 UTF-8（`tests/_support.py`），所以 Windows 的 GBK 控制台也能直接跑，不会再因为打印 `✓`、`²` 而抛 `UnicodeEncodeError`。脚本里的中文与符号不需要额外设 `PYTHONIOENCODING`。

文件与目录选择框使用 `QFileDialog` 的非原生面板（`DontUseNativeDialog`），因此可被脚本驱动，行为在 Windows / macOS / CI 上保持一致。

## 打包成独立软件

```bash
pyinstaller --noconfirm --windowed --name DataLens \
  --collect-all matplotlib --collect-all PySide6 \
  --collect-subdata pandas --collect-subdata sklearn \
  run_data_lens.py
```

Windows 得到 `dist/DataLens/DataLens.exe`，macOS 得到 `dist/DataLens/DataLens.app`。
`.github/workflows/build.yml` 里配好了双平台自动打包（需要把本目录作为独立仓库推到 GitHub，或在本地分别执行上面的命令）。

## 功能与作业要求的对应

| 要求 | 位置 | 说明 |
|---|---|---|
| 1 加载数据 | `app/core/io.py` | 多编码嗅探（UTF-8 / GBK）、列类型自动推断、缺失值统计、数据字典；**原始数据预览**（前 200 行可直接改值）与**全表编辑**（任意行，Ctrl+Z 撤销 / Ctrl+Shift+Z 重做，可增删行列）；**数据清洗**（填补均值/中位数/众数/固定值、按缺失率删列、按列删含缺失行）；**按条件筛选行**（数值/日期/类别多条件 AND/OR）；**右键变量树手动改列类型**（数值/类别/时间/布尔/文本/标识）；**项目保存/读取**（`.datalens.json` 单文件复现数据与各页配置）；**目录级多文件合并**（文件名进分组列）；自动识别标识列（客户id）与疑似泄漏列（贝叶斯后验概率）并排除出模型池；混用日期格式安全解析 |
| 2 变化 / 范围 / 异常 | 页签② `app/core/stats.py` | 滑动均值带、百分位剖面、箱线 / 小提琴；3σ、IQR、MAD、IsolationForest 四种判据可切换并联动高亮；**离散列（≤12 种整数取值）自动改用「取值频数 + 按行序抖动」展示**，不再画没有意义的连续趋势与 ±2σ 带 |
| 3 对比分析 | 页签③ | 分组对比（含 t / Mann-Whitney / ANOVA / Kruskal 检验 + **Cohen's d / η² 效应量 + Tukey / Bonferroni 事后两两比较**）、多列归一化对比、时间段环比 / 同比 |
| 4 回归与关系方程 | 页签④ `app/core/models.py` | 连续因变量：7 个模型族 × 任意自变量组合 + 二元/多元 + 逐步回归，输出 R² / 调整R² / 交叉验证R² / RMSE / AIC / BIC 与残差诊断（Q-Q、DW、Breusch-Pagan、VIF）。二分类因变量自动切 Logistic（Newton-Raphson），输出伪R²、AUC、KS、混淆矩阵、优势比森林图。类别自变量自动独热编码；**自变量池点击整行即可勾选/取消，默认勾选相关度最高的 4 个并显示「已选 N / M」**。**自动剔除与因变量近乎等价的"重复标签/派生列"**，避免 AUC=1 的假完美结果 |
| 5 界面 | `app/ui/` | 三栏布局 + 顶部菜单，浅 / 深色主题；每个图支持滚轮缩放 / 拖动平移 / 双击复位 / 右键保存；生成任何图表时状态栏显示进度条；一键导出全部 PNG、**HTML 报告**或 **PDF 报告**（含表格与内嵌图）；回归搜索在后台线程执行并显示进度条，界面不冻结；右侧「操作历史」可搜索/按动作筛选、导出 Markdown，并随项目与报告保存 |
| 6 AI 分工 | `docs/AI分工与实现过程.md` | PPT 直接可用的内容 |
| 课程知识落地 | 页签⑤ `app/core/tvm.py` | 货币时间价值：单利/复利/连续复利与频数收敛、有效年利率两种换算口径、活期 360 天口径计息、四种还款方式计划表（含提前还款与 LPR 重定价）、债券现值/终值/转让值、NPV/IRR/XNPV/XIRR（含多根与符号法则提示）、简单与对数收益率、麦考利久期/修正久期/凸度。详见 `docs/货币时间价值-知识点落地对照.md` |
| 附加 | `app/core/derive.py` | 时序派生列：收益率、对数收益、一阶差分、滞后 1/5/20 期、20 期均线与波动率，支持按实体分组避免滞后跨行串行 |
| 工程约定 | `docs/代码结构与质量约定.md` | 分层职责、数据契约、编码/命名/自检约定，以及本次代码整理做了哪些合并与去重 |
| 竞品对标 | `docs/竞品对比与改进清单.md` | 与 jamovi / JASP / SPSS / Orange 的能力矩阵、本轮补齐的功能、性能前后对比与下一轮优先级 |

## 目录

```
app/core/    io 数据接入 · edit 单元格编辑 · clean 清洗/筛选 · project 项目文件 · history 操作历史 · stats 描述与对比 · models 回归与Logistic · tvm 货币时间价值 · derive 时序派生 · plots 图表
app/ui/      widgets 通用控件 · tabs 四个分析页 · tvm_tab 时间价值页 · clean_dialog 清洗 · filter_dialog 筛选 · edit_dialog 全表编辑 · shell 主窗口
tests/       _support 测试公共设置 · smoke_core · smoke_ui · smoke_real · smoke_dialogs · smoke_tvm · smoke_tvm_ui · audit_features
data/        demo_sales.csv 演示数据 · samples/ 两份真实数据样本
docs/        AI分工与实现过程 · 货币时间价值-知识点落地对照 · 代码结构与质量约定 · 竞品对比与改进清单 · 推送到GitHub
启动DataLens.bat   Windows 一键启动入口（转交给 launch.ps1）
launch.ps1         启动器逻辑：找 Python、查依赖、处理数据路径
```

## 架构一览

```
数据文件 / 目录 ──► app/core/io.py：编码嗅探 → 列类型推断 → Dataset（df + ColumnInfo + 警告）
                                    │
        ┌───────────────────────────┼────────────────────────────┐
        ▼                           ▼                            ▼
  stats 描述/对比/异常        models 回归/Logistic         derive 时序派生
        └───────────────┬───────────┴────────────────────────────┘
                        ▼
              app/core/plots.py：每个函数返回一个 matplotlib Figure
                        ▼
        app/ui/：tabs / tvm_tab 组装控件，shell 负责工具栏、变量树与结论面板
```

约定：`io / stats / models / tvm / derive` 不导入 Qt；`plots` 只依赖 matplotlib（qtagg 后端，供界面嵌入与 PNG 导出）；界面层只调用核心层的公开函数。所有分析列都由 `Dataset` 的列类型推断得到，代码里不出现具体列名。

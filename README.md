# DataLens — 数据分析与回归建模桌面软件

面向"给定数据集 → 描述 → 对比 → 回归建模"的一体化桌面工具。列名不写死，单个 CSV / Excel / JSON、或整个同结构文件目录都能直接加载。

本仓库只包含软件本体：代码、启动入口、依赖清单、打包配置。验证脚本、课程文档与外部数据集不入库（已写进 `.gitignore`，本地仍保留）。

## 运行

```bash
python3 -m pip install -r requirements.txt
python3 run_data_lens.py                 # 打开后点「载入演示数据」即可体验完整流程
python3 run_data_lens.py 你的数据.csv     # 直接带数据启动
python3 run_data_lens.py 某个数据目录      # 多文件合并（如按股票分文件的日线数据）
```

顶部菜单：**文件**（打开数据 / 文件夹 / 项目，保存项目，演示数据）、**数据处理**（全表编辑 / 数据清洗 / 按条件筛选行 / 时序派生列）、**导出**（PNG / HTML / PDF），右侧是深色浅色切换。

## 一键启动（macOS）

双击 **`启动DataLens.command`** 即可，不需要先打开终端：

- 自动在 PATH、`/opt/homebrew/bin`、`/usr/local/bin`、`/usr/bin` 里找 python3；
- 缺依赖时先执行 `pip install --user -r requirements.txt` 再启动；
- 可把数据文件或目录作为参数传入：`./启动DataLens.command ~/数据/销售.csv`；
- `./启动DataLens.command --check` 只体检不启动，打印选中的解释器与各依赖版本。

Windows 没有提供脚本入口，装好依赖后执行 `python run_data_lens.py [数据文件或目录]`。

## 构建前自检

CI 在打包前执行一段内联检查（不依赖仓库外的脚本）：加载演示数据并断言列类型推断正确、异常检测有命中、回归搜索给出有限 R² 的候选方程、货币时间价值公式等于手算值（单利 100 元 × 10% × 1 年 = 110；半年复利 5% 的 EAR = 5.0625%），最后离屏构造主窗口并加载数据。任何一步失败都不会产出安装包。

需要更完整的验证（内核、五个页签、真实数据、选择框驱动、按作业要求逐项审计）时，把测试脚本放在 `tests/` 下运行即可，该目录不入库。

文件与目录选择框使用 `QFileDialog` 的非原生面板（`DontUseNativeDialog`），行为在 Windows / macOS / CI 上一致，也因此可以被脚本驱动。

## 打包成独立软件

**正式交付以 Windows 为准**，macOS 产物只作开发期附带验证。

Windows（cmd 或 PowerShell，需先 `pip install -r requirements.txt`）：

```bat
pyinstaller --noconfirm --windowed --name DataLens ^
  --collect-all matplotlib --collect-all PySide6 ^
  --collect-data pandas --collect-data sklearn ^
  --add-data "data/demo_sales.csv;data" ^
  run_data_lens.py
```

得到 `dist\DataLens\DataLens.exe`；同目录的 `_internal\` 是依赖，必须与 exe 一起打包分发。
注意是 `--collect-data`，不是 `--collect-subdata`——后者不存在，写错的命令在参数解析阶段就退出，根本到不了打包那一步（这个错曾在 README 与 CI 里同时存在，实际从未成功打包过）。

macOS 用同样参数执行即可，产物为 `dist/DataLens/DataLens`（未签名，他人首次打开需右键"打开"或 `xattr -d com.apple.quarantine`）。

CI 打完包会执行 `DataLens --selfcheck`：**让产物自己跑一遍关键链路**——加载演示数据、列类型推断、异常检测命中数、回归搜索、三个货币时间价值公式（单利 100×10%×1=110、半年复利 5% 的 EAR=5.0625%、连续复利等于频数极限）、四个分析页真实渲染出画布、导出目录可写。任一项失败就不算打包成功。源码测试全绿不代表冻结环境可用：资源路径、matplotlib 后端、Qt 插件这类问题只在产物里才暴露。

本地同样可以直接验：

```bash
./dist/DataLens/DataLens --selfcheck      # 验打包产物
python3 run_data_lens.py --selfcheck      # 验源码
```

`.github/workflows/build.yml` 配好了双平台自动打包：打 tag（`git tag v0.1.0 && git push origin v0.1.0`）或在 Actions 页面点 "Run workflow"。产物在该次运行页底部的 Artifacts 下载；**不要把打包目录提交进仓库**（GitHub 单文件上限 100MB，实测 macOS 产物 842MB）。

## 功能与作业要求的对应

| 要求 | 位置 | 说明 |
|---|---|---|
| 1 加载数据 | `app/core/io.py` | 多编码嗅探（UTF-8 / GBK）、列类型自动推断、缺失值统计、数据字典；**原始数据预览**（前 200 行可直接改值）与**全表编辑**（任意行，Ctrl+Z 撤销 / Ctrl+Shift+Z 重做，可增删行列）；**数据清洗**（填补均值/中位数/众数/固定值、按缺失率删列、按列删含缺失行）；**按条件筛选行**（数值/日期/类别多条件 AND/OR）；**右键变量树手动改列类型**（数值/类别/时间/布尔/文本/标识）；**项目保存/读取**（`.datalens.json` 单文件复现数据与各页配置）；**目录级多文件合并**（文件名进分组列）；自动识别标识列（客户id）与疑似泄漏列（贝叶斯后验概率）并排除出模型池；混用日期格式安全解析 |
| 2 变化 / 范围 / 异常 | 页签② `app/core/stats.py` | 滑动均值带、百分位剖面、箱线 / 小提琴；3σ、IQR、MAD、IsolationForest 四种判据可切换并联动高亮；**离散列（≤12 种整数取值）自动改用「取值频数 + 按行序抖动」展示**，不再画没有意义的连续趋势与 ±2σ 带 |
| 3 对比分析 | 页签③ | 分组对比（含 t / Mann-Whitney / ANOVA / Kruskal 检验 + **Cohen's d / η² 效应量 + Tukey / Bonferroni 事后两两比较**）、多列归一化对比、时间段环比 / 同比 |
| 4 回归与关系方程 | 页签④ `app/core/models.py` | 连续因变量：7 个模型族 × 任意自变量组合 + 二元/多元 + 逐步回归，输出 R² / 调整R² / 交叉验证R² / RMSE / AIC / BIC 与残差诊断（Q-Q、DW、Breusch-Pagan、VIF）。二分类因变量自动切 Logistic（Newton-Raphson），输出伪R²、AUC、KS、混淆矩阵、优势比森林图。类别自变量自动独热编码；**自变量池点击整行即可勾选/取消，默认勾选相关度最高的 4 个并显示「已选 N / M」**。**自动剔除与因变量近乎等价的"重复标签/派生列"**，避免 AUC=1 的假完美结果 |
| 5 界面 | `app/ui/` | 三栏布局 + 顶部菜单，浅 / 深色主题；每个图支持滚轮缩放 / 拖动平移 / 双击复位 / 右键保存；生成任何图表时状态栏显示进度条；一键导出全部 PNG、**HTML 报告**或 **PDF 报告**（含表格与内嵌图）；回归搜索在后台线程执行并显示进度条，界面不冻结；右侧「操作历史」可搜索/按动作筛选、导出 Markdown，并随项目与报告保存 |
| 6 AI 分工 | 本地交付材料（不入库） | 说明哪些部分由 AI 实现、借助 AI 的过程与返工案例 |
| 课程知识落地 | 页签⑤ `app/core/tvm.py` | 货币时间价值：单利/复利/连续复利与频数收敛、有效年利率两种换算口径、活期 360 天口径计息、四种还款方式计划表（含提前还款与 LPR 重定价）、债券现值/终值/转让值、NPV/IRR/XNPV/XIRR（含多根与笛卡尔符号法则提示）、简单与对数收益率、麦考利久期/修正久期/凸度 |
| 附加 | `app/core/derive.py` | 时序派生列：收益率、对数收益、一阶差分、滞后 1/5/20 期、20 期均线与波动率，支持按实体分组避免滞后跨行串行 |

## 目录

```
app/core/    io 数据接入 · edit 单元格编辑 · clean 清洗与筛选 · project 项目文件 · history 操作历史 · stats 描述与对比 · models 回归与 Logistic · tvm 货币时间价值 · derive 时序派生 · plots 图表
app/ui/      widgets 通用控件 · tabs 四个分析页 · tvm_tab 时间价值页 · clean_dialog 清洗 · filter_dialog 筛选 · edit_dialog 全表编辑 · shell 主窗口
data/        demo_sales.csv 演示数据（含趋势/季节/促销/异常/缺失；文件缺失时由 io.make_demo_dataset 自动生成）
.github/     workflows/build.yml 双平台自动打包 + 构建前自检
run_data_lens.py       源码运行入口
启动DataLens.command    macOS 双击启动入口（自动找解释器、装依赖、--check 体检）
```

不入库但本地保留的：`tests/` 验证脚本、`docs/` 课程文档、`data/samples/` 外部数据集、`artifacts/` 截图、`exports/` 导出产物、`tools/` 结构图生成脚本。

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

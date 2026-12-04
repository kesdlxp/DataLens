# 推送 DataLens 到 GitHub（备忘）

本机现状：`data-lens/` 已经是 git 仓库，首个提交 `edd9df2` 已完成，
提交身份为仓库级配置（没动全局），凭证走 macOS keychain 里已存的 `kesdlxp` 令牌，
所以正常情况**不会要求登录**。

## 一次性推送（两条命令）

1. 浏览器打开 https://github.com/new ，Repository name 填 `DataLens`，
   其余全部默认，**不要勾 "Add a README"**（否则首次 push 会因远程非空被拒）。
   可见性：Public 免费跑 Actions；Private 每月 2000 分钟额度也够用。

2. 回到终端：

```bash
cd /Users/kesd/Desktop/Qcoder/data-lens
git remote add origin https://github.com/kesdlxp/DataLens.git
git push -u origin main
```

验证：

```bash
git log --oneline -1
git ls-remote --heads origin        # 应能看到 refs/heads/main
```

## 如果不想把老师给的数据公开

```bash
cd /Users/kesd/Desktop/Qcoder/data-lens
printf 'data/samples/\n' >> .gitignore
git rm -r --cached data/samples
git commit -m "移除样例数据，仅保留合成演示数据"
```

代价：`tests/smoke_real.py` 与 `tests/smoke_dialogs.py` 会因缺数据而跳过，
CI 里只剩内核与演示数据界面自检。

## 之后想触发双平台打包

workflow 只在手动或打 tag 时运行，普通 push 不会打包。

```bash
git tag v0.1.0 && git push origin v0.1.0
```

或在网页 Actions 页面点 "Run workflow"。产物在仓库 → Actions → 最近一次运行
→ 底部 Artifacts → `DataLens-windows` / `DataLens-macos`（zip）。
**不要把 exe 提交进仓库**：单文件上限 100MB，而打包目录通常 200–400MB。

## 三种常见报错

| 现象 | 原因 | 处理 |
|---|---|---|
| `remote: Repository not found` (404) | 网页上还没建仓库，或名字/大小写不符 | 先建仓库再 push |
| `403 Resource protected by...` / 要求输入密码 | 令牌过期或权限不足 | 重新生成 fine-grained token（只勾该仓库 Contents: Read and write），执行 `security delete-internet-password -s github.com` 清掉旧凭证后重试 |
| `! [rejected] main -> main (fetch first)` | 建仓库时勾了 README | `git pull origin main --rebase --allow-unrelated-histories` 后再 push |

## 日常增量上传

```bash
git add -A && git commit -m "说明这次改了什么" && git push
```

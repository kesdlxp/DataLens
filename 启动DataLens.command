#!/bin/bash
# DataLens 启动脚本（macOS 双击可用）
# 首次运行会自动装依赖；之后直接开界面。
#   双击：本文件在终端里执行
#   命令行：./启动DataLens.command [可选的数据文件或目录]
#   自检：./启动DataLens.command --check   （只检查环境，不开窗口）

set -u
cd "$(dirname "$0")" || exit 1

find_python() {
    for c in python3 /opt/homebrew/bin/python3 /usr/local/bin/python3 /usr/bin/python3; do
        if command -v "$c" >/dev/null 2>&1; then
            command -v "$c"
            return 0
        fi
    done
    return 1
}

PY="$(find_python)"
if [ -z "${PY:-}" ]; then
    echo "没找到 python3。先装一个：brew install python3"
    exit 1
fi

need=0
"$PY" - <<'PYEOF' >/dev/null 2>&1 || need=1
import PySide6, pandas, numpy, scipy, matplotlib, sklearn  # noqa: F401
PYEOF

if [ "${1:-}" = "--check" ]; then
    echo "解释器 : $PY ($("$PY" -V 2>&1))"
    echo "依赖   : $([ $need -eq 0 ] && echo 齐全 || echo 缺失)"
    "$PY" - <<'PYEOF'
import importlib
for m in ("PySide6", "pandas", "numpy", "scipy", "matplotlib", "sklearn", "openpyxl"):
    try:
        mod = importlib.import_module(m)
        print(f"  ✓ {m:<12} {getattr(mod, '__version__', '?')}")
    except Exception as e:
        print(f"  ✗ {m:<12} {type(e).__name__}: {e}")
PYEOF
    exit 0
fi

if [ $need -eq 1 ]; then
    echo "首次运行：正在安装依赖（需要几分钟）…"
    "$PY" -m pip install --user -r requirements.txt || {
        echo "依赖安装失败，可手动执行：$PY -m pip install --user -r requirements.txt"
        exit 1
    }
fi

exec "$PY" run_data_lens.py "$@"

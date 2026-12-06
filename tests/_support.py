"""测试脚本共用的小工具，供 `python tests/xxx.py` 直接运行时导入。

Windows 默认控制台是 GBK，脚本里的「✓ ✗ ² μ」等字符会让 print 抛
UnicodeEncodeError（看起来像测试失败，其实是终端编码问题）。这里在导入时
把标准输出/错误切到 UTF-8，Windows、macOS、Linux 行为一致。
"""
from __future__ import annotations

import sys


def _force_utf8_output() -> None:
    for stream in (sys.stdout, sys.stderr):
        # 被重定向到管道/文件时 reconfigure 同样有效；老版本 Python 没有它
        if hasattr(stream, "reconfigure"):
            try:
                stream.reconfigure(encoding="utf-8", errors="replace")
            except (ValueError, OSError):  # pragma: no cover - 极少见的受限流
                pass


_force_utf8_output()

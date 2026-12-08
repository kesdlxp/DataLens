"""运行期可写路径的统一出口。

为什么需要这个模块：打包成 `--windowed` 的 exe 后没有控制台，任何未捕获异常
都会静默消失；而安装位置（如 C:\\Program Files）可能是只读的，不能假设
"程序所在目录可写"。所有对外写文件（导出、报告、崩溃日志）都必须先试探可写性，
并且把落点告诉用户。
"""
from __future__ import annotations

import os
import sys
from datetime import datetime

APP_NAME = "DataLens"


def app_root() -> str:
    """程序本体所在目录：冻结环境取可执行文件目录，源码运行取仓库根。"""
    if getattr(sys, "frozen", False):
        return os.path.dirname(sys.executable)
    return os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def resource_root() -> str:
    """随包只读资源的根目录（演示数据等）。"""
    if getattr(sys, "frozen", False):
        return getattr(sys, "_MEIPASS", app_root())
    return app_root()


def _is_writable(d: str) -> bool:
    try:
        os.makedirs(d, exist_ok=True)
        probe = os.path.join(d, ".writeable")
        with open(probe, "w", encoding="utf-8") as fh:
            fh.write("1")
        os.remove(probe)
        return True
    except OSError:
        return False


def fallback_root() -> str:
    """用户目录下的可写根：%LOCALAPPDATA%（Windows）或 ~/Documents。"""
    if sys.platform == "win32":
        base = os.environ.get("LOCALAPPDATA") or os.path.expanduser("~")
        return os.path.join(base, APP_NAME)
    return os.path.join(os.path.expanduser("~"), "Documents", f"{APP_NAME}数据")


def writable_dir(subdir: str) -> str:
    """返回 <安装目录>/<subdir>，不可写时逐级回退，保证一定能落盘。"""
    for base in (app_root(), fallback_root(), os.path.expanduser("~")):
        d = os.path.join(base, subdir)
        if _is_writable(d):
            return d
    return os.getcwd()


def log_dir() -> str:
    return writable_dir("logs")


def crash_log_path() -> str:
    return os.path.join(log_dir(), f"崩溃记录_{datetime.now():%Y%m%d_%H%M%S}.log")


def write_crash_log(text: str) -> str:
    path = crash_log_path()
    try:
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(text)
    except OSError:
        path = os.path.join(os.path.expanduser("~"), os.path.basename(path))
        try:
            with open(path, "w", encoding="utf-8") as fh:
                fh.write(text)
        except OSError:
            return ""
    return path

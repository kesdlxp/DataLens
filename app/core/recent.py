"""最近打开记录。

存成一个可读的 JSON，放在可写目录下的 config/recent.json，
不用注册表/plist，方便你直接查看和删除。
"""
from __future__ import annotations

import json
import os
from datetime import datetime

from . import paths

MAX_ITEMS = 8


def _file() -> str:
    return os.path.join(paths.writable_dir("config"), "recent.json")


def load() -> list[dict]:
    """返回最近打开列表（最新在前），已不存在的路径自动丢弃。"""
    try:
        with open(_file(), encoding="utf-8") as fh:
            items = json.load(fh)
    except (OSError, ValueError):
        return []
    out = []
    for it in items if isinstance(items, list) else []:
        p = str(it.get("path", ""))
        if not p:
            continue
        out.append({"path": p, "kind": it.get("kind", "file"),
                    "opened_at": it.get("opened_at", ""), "rows": it.get("rows"),
                    "cols": it.get("cols")})
    # 路径已经不存在的（U 盘拔了、文件删了）不再显示，但也不主动写回
    return [it for it in out if os.path.exists(it["path"])][:MAX_ITEMS]


def remember(path: str, kind: str = "file", rows: int | None = None, cols: int | None = None) -> list[dict]:
    """记录一次打开；同一路径重复打开会置顶，最多保留 8 条。"""
    items = load()
    norm = os.path.abspath(path)
    items = [it for it in items if os.path.abspath(it["path"]) != norm]
    items.insert(0, {"path": norm, "kind": kind,
                     "opened_at": datetime.now().strftime("%Y-%m-%d %H:%M"),
                     "rows": rows, "cols": cols})
    items = items[:MAX_ITEMS]
    try:
        with open(_file(), "w", encoding="utf-8") as fh:
            json.dump(items, fh, ensure_ascii=False, indent=1)
    except OSError:
        pass
    return items


def clear() -> None:
    try:
        os.remove(_file())
    except OSError:
        pass


def display(it: dict) -> str:
    name = os.path.basename(it["path"].rstrip("/")) or it["path"]
    tail = f"{it['rows']:,}×{it['cols']}" if it.get("rows") else ("文件夹" if it["kind"] == "folder" else "文件")
    return f"{name}　·　{tail}　·　{it['opened_at']}"

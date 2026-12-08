"""操作历史 / 分析日志：记录加载、清洗、筛选、建模、导出等动作。"""
from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import datetime

import pandas as pd


@dataclass
class HistoryEntry:
    at: str
    action: str
    detail: str = ""


class History:
    """按时间顺序保存操作记录；最多保留 500 条，随项目文件一起保存。"""

    MAX_ENTRIES = 500

    def __init__(self, entries: list[HistoryEntry] | None = None):
        self.entries: list[HistoryEntry] = list(entries or [])

    def add(self, action: str, detail: str = "") -> None:
        self.entries.append(
            HistoryEntry(datetime.now().strftime("%Y-%m-%d %H:%M:%S"), action, detail)
        )
        if len(self.entries) > self.MAX_ENTRIES:
            del self.entries[: len(self.entries) - self.MAX_ENTRIES]

    def to_dict(self) -> list[dict]:
        return [asdict(e) for e in self.entries]

    @classmethod
    def from_dict(cls, items) -> "History":
        entries = []
        for item in items or []:
            try:
                entries.append(HistoryEntry(str(item["at"]), str(item["action"]), str(item.get("detail", ""))))
            except (KeyError, TypeError):
                continue
        return cls(entries)

    def filtered(self, query: str = "", action: str = "") -> list[HistoryEntry]:
        """按关键字（动作或详情）与动作名过滤，供界面筛选/导出使用。"""
        q = query.strip().lower()
        result = []
        for entry in self.entries:
            if action and entry.action != action:
                continue
            if q and q not in entry.action.lower() and q not in entry.detail.lower():
                continue
            result.append(entry)
        return result

    @staticmethod
    def entries_to_dataframe(entries: list[HistoryEntry], newest_first: bool = True) -> pd.DataFrame:
        rows = [
            {"时间": e.at[11:19] if len(e.at) >= 19 else e.at, "操作": e.action, "详情": e.detail}
            for e in entries
        ]
        if newest_first:
            rows.reverse()
        return pd.DataFrame(rows, columns=["时间", "操作", "详情"])

    def to_dataframe(self, newest_first: bool = True) -> pd.DataFrame:
        return self.entries_to_dataframe(self.entries, newest_first)

    def to_markdown(self, entries: list[HistoryEntry] | None = None) -> str:
        """把记录导出为 Markdown 表格；详情里的竖线会转义，避免破坏表格。"""
        items = self.entries if entries is None else entries
        lines = [
            "# DataLens 分析日志",
            "",
            f"- 导出时间：{datetime.now():%Y-%m-%d %H:%M:%S}",
            f"- 记录数：{len(items)}",
            "",
            "| 时间 | 操作 | 详情 |",
            "| --- | --- | --- |",
        ]
        for e in items:
            detail = (e.detail or "").replace("|", "\\|").replace("\n", " ").strip()
            lines.append(f"| {e.at} | {e.action.replace('|', '/')} | {detail} |")
        return "\n".join(lines) + "\n"

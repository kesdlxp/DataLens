"""统一的"必填未填就弹窗提醒"工具。

规则：任何需要用户输入才能执行的动作，输入缺失或无效时**不执行**，
并明确弹窗说明缺什么、该在哪填。不再出现"点了按钮没反应"的情况。
"""
from __future__ import annotations

import os
import sys

from PySide6.QtWidgets import QMessageBox

# 最近弹出的提醒，供自动化测试断言"确实提醒过"
_recent: list[tuple[str, str]] = []


def popups() -> list[tuple[str, str]]:
    return list(_recent)


def last_popup() -> tuple[str, str] | None:
    return _recent[-1] if _recent else None


def clear_popups() -> None:
    _recent.clear()


def _muted() -> bool:
    """无人值守环境（CI、离屏自检）里不能弹模态框——那会让流程永久卡住。"""
    return bool(os.environ.get("DATALENS_NO_POPUP")) or os.environ.get("QT_QPA_PLATFORM") == "offscreen"


def popup(parent, title: str, text: str, icon: str = "warning") -> None:
    _recent.append((title, text))
    if _muted():
        print(f"[提醒·已抑制弹窗] {title}：{text}", file=sys.stderr)
        return
    box = QMessageBox(parent)
    box.setWindowTitle(title)
    box.setIcon({"warning": QMessageBox.Warning, "critical": QMessageBox.Critical,
                 "info": QMessageBox.Information}[icon])
    box.setText(text)
    box.setStandardButtons(QMessageBox.Ok)
    box.exec()


def need(parent, condition: bool, text: str, title: str = "缺少必要输入") -> bool:
    """条件不满足时弹窗并返回 False，调用方据此中止。

    用法：
        if not need(self, bool(col), "请先在「变量」里选择要分析的列。"):
            return
    """
    if condition:
        return True
    popup(parent, title, text)
    return False


def has_data(parent, ds, action: str = "该操作") -> bool:
    """所有动作的公共前置：必须先加载数据。"""
    return need(parent, ds is not None, f"{action}需要先加载数据。"
                                        "可通过工具栏「打开数据 / 打开文件夹」载入，"
                                        "或点「载入演示数据」试用。")

"""项目文件（.datalens.json）：把当前数据快照与各页配置存成一个可复现的文件。

数据快照用 pandas 的 `to_json(orient="table")` 保留列类型，再 zlib 压缩 + base64
放进 JSON；这样单个文件就能重开，不依赖原始 CSV 还在不在，也不会执行 pickle。
"""
from __future__ import annotations

import base64
import json
import zlib
from dataclasses import asdict
from datetime import datetime
from io import StringIO

import pandas as pd

from .io import ColumnInfo, Dataset

APP_ID = "DataLens"
PROJECT_VERSION = 1


def save_project(path: str, ds: Dataset, state: dict) -> None:
    """把 Dataset 与界面状态写成 JSON 项目文件。"""
    table_json = ds.df.to_json(orient="table", force_ascii=False)
    packed = base64.b64encode(zlib.compress(table_json.encode("utf-8"), 6)).decode("ascii")
    payload = {
        "app": APP_ID,
        "version": PROJECT_VERSION,
        "saved_at": datetime.now().isoformat(timespec="seconds"),
        "dataset": {
            "source": ds.source,
            "index_col": ds.index_col,
            "group_col": ds.group_col,
            "warnings": list(ds.warnings),
            "columns": [asdict(c) for c in ds.columns],
            "data_zlib_b64": packed,
        },
        "state": state,
    }
    with open(path, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=1)


def load_project(path: str) -> tuple[Dataset, dict]:
    """读回项目文件；损坏或版本不兼容时抛 ValueError。"""
    with open(path, "r", encoding="utf-8") as f:
        payload = json.load(f)
    if payload.get("app") != APP_ID:
        raise ValueError("不是 DataLens 项目文件")
    if int(payload.get("version", 0)) > PROJECT_VERSION:
        raise ValueError("项目文件由更新版本的 DataLens 生成")

    block = payload.get("dataset") or {}
    try:
        raw = zlib.decompress(base64.b64decode(block["data_zlib_b64"])).decode("utf-8")
        df = pd.read_json(StringIO(raw), orient="table")
    except Exception as e:
        raise ValueError(f"项目里的数据块无法解析：{e}") from e
    df = df.reset_index(drop=True)

    columns = [ColumnInfo(**c) for c in block.get("columns", [])]
    if not columns:
        raise ValueError("项目文件缺少列信息")
    names = [c.name for c in columns]
    missing = [n for n in names if n not in df.columns]
    if missing:
        raise ValueError(f"项目里的数据缺少列：{'、'.join(missing[:4])}")
    df = df[names]

    ds = Dataset(
        df=df,
        columns=columns,
        source=block.get("source", ""),
        warnings=list(block.get("warnings", [])),
        index_col=block.get("index_col"),
        group_col=block.get("group_col"),
    )
    return ds, payload.get("state") or {}

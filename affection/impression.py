"""只读读取印象插件的用户概述，用于好感度面板联动。"""

from __future__ import annotations

import json
from pathlib import Path

IMPRESSION_PLUGIN = "astrbot_plugin_impression"


def impression_file(data_dir) -> Path:
    """印象插件的数据文件在同一个 plugin_data 目录下的兄弟目录里。"""
    return Path(data_dir).parent / IMPRESSION_PLUGIN / "impressions.json"


def load_impression(data_dir, uid: str) -> dict | None:
    """读取当前用户的好印象概述和标签；失败或没记录时返回 None。"""
    path = impression_file(data_dir)
    if not path.exists():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8-sig"))
    except Exception:
        return None
    users = data.get("users") if isinstance(data, dict) else None
    if not isinstance(users, dict):
        return None
    rec = users.get(str(uid))
    if not isinstance(rec, dict):
        return None
    summary = str(rec.get("summary") or "").strip()
    raw_tags = rec.get("tags")
    tags = []
    if isinstance(raw_tags, list):
        for item in raw_tags:
            text = str(item or "").strip()
            if text and text not in tags:
                tags.append(text)
            if len(tags) >= 8:
                break
    if not summary and not tags:
        return None
    try:
        updated_at = float(rec.get("updated_at") or 0)
    except Exception:
        updated_at = 0.0
    return {"summary": summary, "tags": tags, "updated_at": updated_at}

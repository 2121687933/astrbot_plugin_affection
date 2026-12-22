"""首次安装时从 AstrBot 本地聊天记录里回看最近几天的对话，初始化好感度。

这里直接读 SQLite 数据库，不调用模型、不往上下文里塞任何历史消息。
"""

from __future__ import annotations

import json
import os
import re
import sqlite3
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

from .mood import tone_score

MARKER_NAME = "history_import.json"
BOT_NAMES = {"astrbot", "bot", "机器人"}
_PREFIX_RE = re.compile(r"^\[[^\]]*\]\s*.*?\(ID:[^)]+\):\s*(.*)$")


def _walk_texts(obj, out: list[str]) -> None:
    if isinstance(obj, str):
        out.append(obj)
        return
    if isinstance(obj, list):
        for item in obj:
            _walk_texts(item, out)
        return
    if isinstance(obj, dict):
        data = obj.get("data")
        if isinstance(data, dict) and isinstance(data.get("text"), str):
            out.append(data["text"])
            return
        if isinstance(obj.get("text"), str):
            out.append(obj["text"])
            return
        for key in ("content", "message", "data"):
            if key in obj:
                _walk_texts(obj[key], out)
                return


def extract_message_text(content) -> str:
    """从 platform_message_history.content 里取出干净的聊天文本。"""
    raw = content
    if isinstance(raw, (bytes, bytearray)):
        raw = raw.decode("utf-8", errors="ignore")
    text = ""
    if isinstance(raw, str):
        stripped = raw.strip()
        if stripped[:1] in "[{" and stripped:
            try:
                texts: list[str] = []
                _walk_texts(json.loads(stripped), texts)
                text = "\n".join(texts)
            except Exception:
                text = stripped
        else:
            text = stripped
    else:
        texts = []
        _walk_texts(raw, texts)
        text = "\n".join(texts)

    cleaned: list[str] = []
    for line in text.splitlines():
        line = line.strip()
        if not line:
            continue
        match = _PREFIX_RE.match(line)
        if match:
            line = match.group(1).strip()
        if not line:
            continue
        if line.startswith(("/", "／")):
            continue
        cleaned.append(line)
    return "\n".join(cleaned)[:4000]


def find_db_path(data_dir: str | Path) -> Path | None:
    """依次查找 AstrBot 的 data_v4.db。"""
    candidates: list[Path] = []
    try:
        from astrbot.core.utils.astrbot_path import get_astrbot_data_path

        candidates.append(Path(get_astrbot_data_path()) / "data_v4.db")
    except Exception:
        pass
    base = Path(data_dir).resolve()
    for up in (base.parent.parent, base.parent.parent.parent, base):
        candidates.append(up / "data_v4.db")
    seen: set[Path] = set()
    for path in candidates:
        try:
            key = path.resolve()
        except Exception:
            key = path
        if key in seen:
            continue
        seen.add(key)
        if path.is_file():
            return path
    return None


def _as_utc_cutoff(now: float, days: int) -> str:
    moment = datetime.fromtimestamp(float(now), timezone.utc) - timedelta(days=max(1, int(days)))
    return moment.strftime("%Y-%m-%d %H:%M:%S")


def compute_points(total_tone: float, count: int, max_points: int = 100) -> int:
    """把一段时间内的语气累计换算成初始好感度。"""
    count = max(0, int(count or 0))
    if count <= 0:
        return 0
    try:
        total = float(total_tone)
    except Exception:
        total = 0.0
    avg = total / count
    score = avg * 2.0
    if avg > 0.3:
        score += min(6.0, count * 0.06)
    elif avg < -0.3:
        score -= min(6.0, count * 0.04)
    cap = max(1, int(max_points or 100))
    points = int(round(score))
    return max(-cap, min(cap, points))


def analyze_history(
    db_path: str | Path,
    days: int = 7,
    now: float | None = None,
    ignore_ids: set[str] | None = None,
) -> dict[str, dict]:
    """统计最近 days 天内每位说话人的语气，返回 {uid: {...}}；只读数据库。"""
    now = float(time.time() if now is None else now)
    cutoff = _as_utc_cutoff(now, days)
    ignore = {str(x) for x in (ignore_ids or set()) if str(x)}
    con = sqlite3.connect(str(db_path), timeout=5)
    try:
        cur = con.cursor()
        cur.execute(
            "SELECT sender_id, sender_name, content FROM platform_message_history "
            "WHERE created_at >= ? AND sender_id IS NOT NULL AND sender_id != '' "
            "ORDER BY created_at ASC",
            (cutoff,),
        )
        buckets: dict[str, dict] = {}
        for sender_id, sender_name, content in cur.fetchall():
            uid = str(sender_id or "").strip()
            name = str(sender_name or "").strip()
            if not uid or uid in ignore:
                continue
            if name.casefold() in BOT_NAMES:
                continue
            text = extract_message_text(content)
            if not text:
                continue
            tone = tone_score(text)
            bucket = buckets.setdefault(uid, {"uid": uid, "name": name or uid, "count": 0, "tone": 0.0})
            bucket["count"] += 1
            bucket["tone"] += tone
            if name:
                bucket["name"] = name
        return buckets
    finally:
        con.close()


def _write_marker(data_dir: str | Path, payload: dict) -> None:
    try:
        target = Path(data_dir)
        target.mkdir(parents=True, exist_ok=True)
        tmp = target / (MARKER_NAME + ".tmp")
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(payload, f, ensure_ascii=False, indent=2)
        os.replace(tmp, target / MARKER_NAME)
    except Exception:
        pass


def _read_marker(data_dir: str | Path) -> dict | None:
    marker = Path(data_dir) / MARKER_NAME
    if not marker.is_file():
        return None
    try:
        with open(marker, "r", encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def import_history(
    store,
    data_dir: str | Path,
    days: int = 7,
    max_points: int = 100,
    db_path: str | Path | None = None,
    now: float | None = None,
    force: bool = False,
) -> dict:
    """首次安装时执行一次历史对话导入；已经执行过或已有存档则跳过。"""
    now = float(time.time() if now is None else now)
    days = max(1, min(365, int(days or 7)))
    max_points = max(1, min(1000, int(max_points or 100)))
    marker = _read_marker(data_dir)
    if marker and not force:
        return {
            "ok": True,
            "skipped": "already_imported",
            "status": marker.get("status", "imported"),
            "users": int(marker.get("users", 0) or 0),
        }

    # 已经有用户存档：这是升级或二次安装，不能凭历史覆盖现有好感度。
    try:
        existing = bool(store.top(1))
    except Exception:
        existing = False
    if existing and not force:
        _write_marker(
            data_dir,
            {
                "version": 1,
                "status": "skipped_existing",
                "imported_at": now,
                "days": days,
                "users": 0,
                "messages": 0,
            },
        )
        return {"ok": True, "skipped": "existing_data", "users": 0, "messages": 0}

    path = Path(db_path) if db_path is not None else find_db_path(data_dir)
    if not path or not Path(path).is_file():
        return {"ok": False, "skipped": "db_not_found", "users": 0, "messages": 0}

    try:
        buckets = analyze_history(path, days, now)
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "skipped": "db_error", "error": str(exc), "users": 0, "messages": 0}

    total_messages = 0
    imported = 0
    for uid, bucket in buckets.items():
        count = int(bucket.get("count", 0) or 0)
        if count <= 0:
            continue
        points = compute_points(bucket.get("tone", 0.0), count, max_points)
        store.seed_points(uid, str(bucket.get("name") or uid), points, now, chats=count)
        total_messages += count
        imported += 1

    payload = {
        "version": 1,
        "status": "imported",
        "imported_at": now,
        "days": days,
        "users": imported,
        "messages": total_messages,
        "db": str(path),
    }
    _write_marker(data_dir, payload)
    payload.update({"ok": True})
    return payload

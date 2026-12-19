"""机器人心情：优先读「鱼的心」的状态，没装时从机器人回复语气估算。"""

from __future__ import annotations

import json
import time
from pathlib import Path

BOND_INTIMATE_AT = 66.0
BOND_CLOSE_AT = 62.0

MODE_LABELS = {
    "calm": "日常",
    "wronged": "委屈",
    "angry": "生气",
    "afraid": "害怕",
    "shut": "回避",
}

# 没有鱼心状态时的兜底：看机器人自己的回复语气，不看用户说了什么
POSITIVE_WORDS = {
    "开心": 3.0,
    "高兴": 2.0,
    "喜欢": 2.0,
    "嘻嘻": 2.0,
    "嘿嘿": 2.0,
    "好耶": 3.0,
    "爱你": 3.0,
    "抱抱": 2.0,
    "可爱": 2.0,
    "温暖": 2.0,
    "太好了": 3.0,
    "谢谢": 1.0,
    "晚安": 1.0,
    "呀": 0.4,
    "啦": 0.4,
}
NEGATIVE_WORDS = {
    "讨厌": 3.0,
    "生气": 2.0,
    "不理你": 3.0,
    "别烦": 3.0,
    "烦": 2.0,
    "滚": 3.0,
    "走开": 3.0,
    "闭嘴": 3.0,
    "恶心": 3.0,
    "失望": 2.0,
    "难过": 2.0,
    "冷淡": 2.0,
    "无聊": 2.0,
    "哼": 1.5,
    "随便": 1.0,
    "不想": 1.5,
    "才不要": 2.0,
}


def _num(value, default: float = 0.0) -> float:
    try:
        return float(value)
    except Exception:
        return default


def _clamp(value: float, lo: float = 0.0, hi: float = 100.0) -> float:
    return max(lo, min(hi, value))


def read_fish_state(path: str | Path | None) -> dict | None:
    """读取「鱼的心」state.json；不存在或损坏时返回 None。"""
    if not path:
        return None
    try:
        state_path = Path(path)
        if not state_path.is_file():
            return None
        with open(state_path, "r", encoding="utf-8") as f:
            state = json.load(f)
        return state if isinstance(state, dict) else None
    except Exception:
        return None


def fish_mood(state: dict | None) -> dict | None:
    """从鱼心状态算出心情分（-∞~+∞）和心情标签。"""
    if not isinstance(state, dict):
        return None
    drives = state.get("drives")
    if not isinstance(drives, dict):
        return None
    try:
        stress = _clamp(_num(drives.get("stress", 50.0), 50.0))
        fatigue = _clamp(_num(drives.get("fatigue", 50.0), 50.0))
        attachment = _clamp(_num(drives.get("attachment", 50.0), 50.0))
        intimacy = _clamp(_num(drives.get("intimacy", 50.0), 50.0))
        joy = _clamp(_num(drives.get("joy", 50.0), 50.0))
        social = _clamp(_num(drives.get("social", 50.0), 50.0))
        reflection = _clamp(_num(drives.get("reflection", 50.0), 50.0))
        curiosity = _clamp(_num(drives.get("curiosity", 50.0), 50.0))
        blame = max(0.0, _num(state.get("blame_pressure", 0.0), 0.0))
        mode = str(state.get("mode") or "calm").strip().lower()
    except Exception:
        return None

    if stress >= 50:
        base_label = "紧绷"
    elif fatigue >= 65:
        base_label = "累了"
    elif attachment >= BOND_INTIMATE_AT and intimacy >= BOND_INTIMATE_AT:
        base_label = "黏人"
    elif attachment >= BOND_CLOSE_AT:
        base_label = "想亲近"
    elif joy >= 74:
        base_label = "开心"
    elif reflection >= 65:
        base_label = "走神"
    elif curiosity >= 66:
        base_label = "好奇"
    else:
        base_label = "日常"
    mode_label = MODE_LABELS.get(mode, "日常")
    label = mode_label if mode != "calm" else base_label

    score = (
        (joy - 50.0) * 1.0
        + (intimacy - 50.0) * 1.0
        + (attachment - 50.0) * 0.8
        + (social - 50.0) * 0.4
        - (stress - 20.0) * 1.2
        - (fatigue - 30.0) * 0.8
        - blame * 1.5
    )
    if mode == "wronged":
        score -= 10.0
    elif mode == "angry":
        score -= 25.0
    elif mode in ("afraid", "shut"):
        score -= 30.0
    return {
        "score": round(score, 2),
        "label": label,
        "mode": mode,
        "source": "fish_heart",
    }


def text_mood(text: str) -> dict | None:
    """兜底：按机器人回复语气估算心情；没有明显语气时返回 None。"""
    low = str(text or "").casefold()
    if not low:
        return None
    total = 0.0
    for word, weight in POSITIVE_WORDS.items():
        if word in low:
            total += weight
    for word, weight in NEGATIVE_WORDS.items():
        if word in low:
            total -= weight
    if total == 0:
        return None
    return {
        "score": round(total * 5.0, 2),
        "label": "开心" if total > 0 else "不高兴",
        "mode": "",
        "source": "reply_tone",
    }


def mood_delta(score: float, scale: int = 10) -> int:
    """把心情分换算成好感度变化；不设上下限。"""
    scale = max(1, int(scale or 10))
    q = _num(score, 0.0) / scale
    if q >= 0:
        return int(q + 0.5)
    return -int(-q + 0.5)


def detect_mood(
    state_path: str | Path | None,
    response_text: str = "",
    scale: int = 10,
) -> dict | None:
    """优先鱼心状态；没有可用状态时退回回复语气。"""
    mood = fish_mood(read_fish_state(state_path))
    if mood is None:
        mood = text_mood(response_text)
    if mood is None:
        return None
    mood["delta"] = mood_delta(mood["score"], scale)
    return mood

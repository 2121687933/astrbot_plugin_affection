"""机器人内置心情系统：不读取其他插件，按自己的心情慢慢波动。"""

from __future__ import annotations

import json
import os
import random
import threading
import time
from pathlib import Path

MOOD_VERSION = 2

# (最低分, 标签, 模式, 语气提示)
MOOD_LEVELS = (
    (70.0, "超级开心", "elated", "心情特别好，语气轻快，愿意多聊两句。"),
    (40.0, "开心", "happy", "心情不错，语气自然轻快一点。"),
    (15.0, "还不错", "good", "心情平稳偏好，可以温和热情一些。"),
    (-15.0, "平静", "calm", "心情平平淡淡，正常聊天就好。"),
    (-40.0, "有点低落", "low", "心情有点低落，话少一点，语气安静些。"),
    (-70.0, "低落", "sad", "心情低落，语气偏安静，不太想多说话。"),
    (-float("inf"), "生闷气", "gloomy", "心情不太好，句子短一点，带点小情绪，但别迁怒。"),
)

POSITIVE_WORDS = {
    "开心": 3.0,
    "高兴": 2.0,
    "喜欢": 2.0,
    "喜欢你": 1.5,
    "嘻嘻": 2.0,
    "嘿嘿": 2.0,
    "哈哈": 1.2,
    "好耶": 3.0,
    "爱你": 3.0,
    "抱抱": 2.0,
    "抱抱你": 1.0,
    "亲亲": 2.5,
    "贴贴": 2.5,
    "想你": 2.5,
    "么么": 2.0,
    "可爱": 2.0,
    "温暖": 2.0,
    "温柔": 1.2,
    "太好了": 3.0,
    "好棒": 2.5,
    "真棒": 2.5,
    "厉害": 1.2,
    "不错": 1.0,
    "辛苦了": 1.5,
    "乖乖": 1.0,
    "摸摸": 0.8,
    "笑死": 1.5,
    "幸福": 2.0,
    "谢谢": 1.0,
    "晚安": 1.0,
    "早安": 0.8,
    "呀": 0.4,
    "啦": 0.4,
}
NEGATIVE_WORDS = {
    "讨厌": 3.0,
    "讨厌你": 2.0,
    "生气": 2.0,
    "气死": 3.0,
    "不理你": 3.0,
    "不想理": 3.0,
    "别理我": 3.0,
    "离我远点": 3.0,
    "别烦": 3.0,
    "烦死": 2.5,
    "烦": 2.0,
    "滚蛋": 3.5,
    "滚": 3.0,
    "走开": 3.0,
    "闭嘴": 3.0,
    "恶心": 3.0,
    "失望": 2.0,
    "伤心": 2.0,
    "难过": 2.0,
    "冷淡": 2.0,
    "无聊": 2.0,
    "敷衍": 2.0,
    "过分": 1.5,
    "无语": 1.5,
    "没兴趣": 2.0,
    "才不要": 2.0,
    "不想": 1.5,
    "别来": 1.5,
    "笨蛋": 1.5,
    "蠢": 2.0,
    "垃圾": 2.5,
    "废物": 2.5,
    "混蛋": 2.5,
    "吵": 0.8,
    "哼": 1.5,
    "随便": 1.0,
}


def _num(value, default: float = 0.0) -> float:
    try:
        return float(value)
    except Exception:
        return default


def mood_label(score: float) -> tuple[str, str, str]:
    """把心情分映射成（标签, 模式, 语气提示）。"""
    s = _num(score, 0.0)
    for threshold, label, mode, hint in MOOD_LEVELS:
        if s >= threshold:
            return label, mode, hint
    return "生闷气", "gloomy", "心情不太好，句子短一点，带点小情绪，但别迁怒。"


def tone_score(text: str) -> float:
    """看一段话的语气，返回 -24~24 左右的语气分；带情绪标点会稍微放大。"""
    low = str(text or "").casefold()
    if not low:
        return 0.0
    total = 0.0
    for word, weight in POSITIVE_WORDS.items():
        if word in low:
            total += weight
    for word, weight in NEGATIVE_WORDS.items():
        if word in low:
            total -= weight
    if total == 0.0:
        return 0.0
    marks = low.count("!") + low.count("！") + low.count("~") + low.count("～")
    boost = 1.0 + min(0.5, marks * 0.12)
    return round(max(-24.0, min(24.0, total * 2.2 * boost)), 2)


def mood_delta(score: float, scale: int = 10) -> int:
    """把心情分换算成好感度变化；不设上下限。"""
    scale = max(1, int(scale or 10))
    q = _num(score, 0.0) / scale
    if q >= 0:
        return int(q + 0.5)
    return -int(-q + 0.5)


class MoodEngine:
    """全局内置心情：持久化在插件自己的 mood.json 里。"""

    def __init__(self, path: str | Path):
        self.path = Path(path)
        self._lock = threading.RLock()
        self.state = self._default_state()
        self.load()

    @staticmethod
    def _default_state() -> dict:
        return {
            "version": MOOD_VERSION,
            "score": 0.0,
            "updated_at": 0.0,
            "total_updates": 0,
            "last_delta": 0,
            "last_tone": 0.0,
            "last_user_tone": 0.0,
            "last_social": 0.0,
            "last_event": 0.0,
            "last_reason": "",
        }

    def load(self) -> None:
        with self._lock:
            self.state = self._default_state()
            if not self.path.is_file():
                return
            try:
                with open(self.path, "r", encoding="utf-8") as f:
                    data = json.load(f)
            except Exception:
                return
            if not isinstance(data, dict):
                return
            self.state["score"] = _num(data.get("score"), 0.0)
            self.state["updated_at"] = _num(data.get("updated_at"), 0.0)
            self.state["total_updates"] = int(data.get("total_updates", 0) or 0)
            self.state["last_delta"] = int(data.get("last_delta", 0) or 0)
            self.state["last_tone"] = _num(data.get("last_tone"), 0.0)
            self.state["last_user_tone"] = _num(data.get("last_user_tone"), 0.0)
            self.state["last_social"] = _num(data.get("last_social"), 0.0)
            self.state["last_event"] = _num(data.get("last_event"), 0.0)
            self.state["last_reason"] = str(data.get("last_reason", "") or "")[:120]

    def save(self) -> None:
        with self._lock:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.path.with_name(self.path.name + ".tmp")
            payload = {"version": MOOD_VERSION, **self.state}
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(payload, f, ensure_ascii=False, indent=2)
            os.replace(tmp, self.path)

    def snapshot(self) -> dict:
        with self._lock:
            score = _num(self.state.get("score"), 0.0)
            label, mode, hint = mood_label(score)
            return {
                "score": round(score, 2),
                "label": label,
                "mode": mode,
                "hint": hint,
                "delta": int(self.state.get("last_delta", 0) or 0),
                "updated_at": _num(self.state.get("updated_at"), 0.0),
                "total_updates": int(self.state.get("total_updates", 0) or 0),
                "reason": str(self.state.get("last_reason", "") or ""),
            }

    def set_score(self, score: float, now: float | None = None) -> dict:
        """直接设置心情分（测试或调试用）。"""
        with self._lock:
            self.state["score"] = round(_num(score, 0.0), 2)
            self.state["updated_at"] = float(time.time() if now is None else now)
            self.save()
            return self.snapshot()

    def adjust(self, delta: float, reason: str = "", now: float | None = None) -> dict:
        """机器人自己决定改变心情；不设上下限，并记下原因。"""
        now = float(time.time() if now is None else now)
        note = str(reason or "").strip()[:120]
        with self._lock:
            prev = _num(self.state.get("score"), 0.0)
            new_score = prev + _num(delta, 0.0)
            self.state.update(
                {
                    "score": round(new_score, 2),
                    "updated_at": now,
                    "total_updates": int(self.state.get("total_updates", 0) or 0) + 1,
                    "last_delta": 0,
                    "last_reason": note,
                }
            )
            self.save()
            snap = self.snapshot()
            snap.update({"delta_source": "agent", "reason": note})
            return snap

    def update(
        self,
        response_text: str = "",
        now: float | None = None,
        scale: int = 10,
        rng: random.Random | None = None,
        user_text: str = "",
        level: int = 1,
    ) -> dict:
        """回复后让心情自己波动一次，并算出这次的好感度变化。"""
        now = float(time.time() if now is None else now)
        r = rng or random
        with self._lock:
            prev = _num(self.state.get("score"), 0.0)
            prev_at = _num(self.state.get("updated_at"), 0.0)
            hours = max(0.0, now - prev_at) / 3600.0 if prev_at else 0.0
            if hours > 0:
                prev *= 0.92 ** min(hours, 48.0)  # 时间会把情绪慢慢冲淡

            tone = tone_score(response_text)
            user_tone = tone_score(user_text)
            try:
                lv = int(level)
            except Exception:
                lv = 1
            social = 0.0
            if lv > 1:
                social += min(2.5, (lv - 1) * 0.35)
            elif lv < 0:
                social -= min(3.0, abs(lv) * 0.5)

            roll = r.random()
            if roll < 0.18:
                event = r.uniform(-10.0, -3.0)
            elif roll < 0.36:
                event = r.uniform(3.0, 10.0)
            else:
                event = r.uniform(-2.0, 2.0)

            # 心情惯性 + 自己回复的语气 + 对方的语气 + 关系带来的感受 + 小波动；不设上下限
            new_score = prev * 0.62 + tone * 0.80 + user_tone * 0.70 + social + event
            delta = mood_delta(new_score, scale)
            self.state.update(
                {
                    "score": round(new_score, 2),
                    "updated_at": now,
                    "total_updates": int(self.state.get("total_updates", 0) or 0) + 1,
                    "last_delta": delta,
                    "last_tone": tone,
                    "last_user_tone": user_tone,
                    "last_social": round(social, 2),
                    "last_event": round(event, 2),
                    "last_reason": "",
                }
            )
            self.save()
            snap = self.snapshot()
            snap.update(
                {
                    "tone": tone,
                    "user_tone": user_tone,
                    "social": round(social, 2),
                    "event": round(event, 2),
                }
            )
            return snap

"""好感度存档：JSON 持久化，线程安全。"""

from __future__ import annotations

import copy
import json
import os
import random
import threading
import time
from pathlib import Path

from .cards import GIFTS, level_info

STORE_VERSION = 1

_DEFAULTS = {
    "name": "",
    "points": 0,
    "created_at": 0,
    "updated_at": 0,
    "total_chats": 0,
    "total_signins": 0,
    "total_interacts": 0,
    "total_gifts": 0,
    "last_chat_at": 0,
    "last_chat_date": "",
    "last_interact_at": 0,
    "last_signin_date": "",
    "signin_streak": 0,
    "daily_date": "",
    "daily_gain": 0,
    "daily_loss": 0,
    "daily_loss_date": "",
    "last_mood_label": "",
    "last_mood_delta": 0,
    "last_mood_at": 0,
    "total_mood_adjusts": 0,
    "last_agent_reason": "",
    "last_agent_delta": 0,
    "last_agent_at": 0,
    "total_agent_adjusts": 0,
    "agent_notes": [],
    "gifts": {},
}


def _date(ts: float) -> str:
    return time.strftime("%Y-%m-%d", time.localtime(ts))


class AffectionStore:
    def __init__(self, path: str | Path):
        self.path = Path(path)
        self._lock = threading.RLock()
        self.users: dict[str, dict] = {}
        self._load()

    # ---------- 读写 ----------

    def _load(self) -> None:
        self.users = {}
        if not self.path.is_file():
            return
        try:
            with open(self.path, "r", encoding="utf-8") as f:
                data = json.load(f)
            users = data.get("users") if isinstance(data, dict) else None
            if isinstance(users, dict):
                self.users = {str(k): v for k, v in users.items() if isinstance(v, dict)}
        except Exception:
            self.users = {}

    def save(self) -> None:
        with self._lock:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.path.with_name(self.path.name + ".tmp")
            payload = {"version": STORE_VERSION, "users": self.users}
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(payload, f, ensure_ascii=False, indent=2)
            os.replace(tmp, self.path)

    # ---------- 内部工具 ----------

    def _ensure(self, uid: str, name: str, now: float) -> dict:
        key = str(uid)
        rec = self.users.get(key)
        if not isinstance(rec, dict):
            rec = copy.deepcopy(_DEFAULTS)
            rec["gifts"] = {}
            rec["agent_notes"] = []
            rec["name"] = name or key
            rec["created_at"] = now
            rec["updated_at"] = now
            self.users[key] = rec
        else:
            for k, default in _DEFAULTS.items():
                if k not in rec or (k == "gifts" and not isinstance(rec.get(k), dict)):
                    rec[k] = copy.deepcopy(default)
            if not isinstance(rec.get("agent_notes"), list):
                rec["agent_notes"] = []
            if name:
                rec["name"] = name
        if not rec.get("name"):
            rec["name"] = key
        return rec

    @staticmethod
    def _start_day(rec: dict, today: str) -> None:
        if rec.get("daily_date") != today:
            rec["daily_date"] = today
            rec["daily_gain"] = 0

    def _grant(self, rec: dict, amount: int, today: str, now: float) -> int:
        """加分，不设每日上限。"""
        amount = max(0, int(amount))
        if amount <= 0:
            return 0
        self._start_day(rec, today)
        rec["points"] = int(rec.get("points", 0) or 0) + amount
        rec["daily_gain"] = int(rec.get("daily_gain", 0) or 0) + amount
        rec["updated_at"] = now
        return amount

    @staticmethod
    def _touch(rec: dict, now: float) -> None:
        rec["updated_at"] = now

    # ---------- 查询 ----------

    def get(self, uid: str) -> dict | None:
        with self._lock:
            rec = self.users.get(str(uid))
            return copy.deepcopy(rec) if isinstance(rec, dict) else None

    def progress(self, uid: str, name: str = "", now: float | None = None) -> dict:
        now = time.time() if now is None else float(now)
        today = _date(now)
        with self._lock:
            rec = self.users.get(str(uid))
            points = int(rec.get("points", 0) or 0) if isinstance(rec, dict) else 0
            info = level_info(points)
            daily_gain = 0
            if isinstance(rec, dict) and rec.get("daily_date") == today:
                daily_gain = int(rec.get("daily_gain", 0) or 0)
            daily_loss = 0
            if isinstance(rec, dict) and rec.get("daily_loss_date") == today:
                daily_loss = int(rec.get("daily_loss", 0) or 0)
            return {
                "uid": str(uid),
                "name": (rec.get("name") if isinstance(rec, dict) else "") or name or str(uid),
                "points": points,
                **info,
                "daily_gain": daily_gain,
                "daily_loss": daily_loss,
                "signin_streak": int(rec.get("signin_streak", 0) or 0) if isinstance(rec, dict) else 0,
                "total_chats": int(rec.get("total_chats", 0) or 0) if isinstance(rec, dict) else 0,
                "total_signins": int(rec.get("total_signins", 0) or 0) if isinstance(rec, dict) else 0,
                "total_interacts": int(rec.get("total_interacts", 0) or 0) if isinstance(rec, dict) else 0,
                "total_gifts": int(rec.get("total_gifts", 0) or 0) if isinstance(rec, dict) else 0,
                "last_mood_label": (rec.get("last_mood_label") if isinstance(rec, dict) else "") or "",
                "last_mood_delta": int(rec.get("last_mood_delta", 0) or 0) if isinstance(rec, dict) else 0,
                "last_mood_at": float(rec.get("last_mood_at", 0) or 0) if isinstance(rec, dict) else 0.0,
                "total_mood_adjusts": int(rec.get("total_mood_adjusts", 0) or 0) if isinstance(rec, dict) else 0,
                "last_agent_reason": (rec.get("last_agent_reason") if isinstance(rec, dict) else "") or "",
                "last_agent_delta": int(rec.get("last_agent_delta", 0) or 0) if isinstance(rec, dict) else 0,
                "last_agent_at": float(rec.get("last_agent_at", 0) or 0) if isinstance(rec, dict) else 0.0,
                "total_agent_adjusts": int(rec.get("total_agent_adjusts", 0) or 0) if isinstance(rec, dict) else 0,
                "agent_notes": copy.deepcopy(rec.get("agent_notes", []))
                if isinstance(rec, dict) and isinstance(rec.get("agent_notes"), list)
                else [],
            }

    def top(self, limit: int = 10, uids: set[str] | list[str] | None = None) -> list[dict]:
        limit = max(1, min(100, int(limit or 10)))
        allowed = {str(uid) for uid in uids} if uids is not None else None
        with self._lock:
            rows = []
            for uid, rec in self.users.items():
                if allowed is not None and str(uid) not in allowed:
                    continue
                if not isinstance(rec, dict):
                    continue
                points = int(rec.get("points", 0) or 0)
                info = level_info(points)
                rows.append(
                    {
                        "uid": str(uid),
                        "name": rec.get("name") or str(uid),
                        "points": points,
                        "level": info["level"],
                        "title": info["title"],
                        "updated_at": float(rec.get("updated_at", 0) or 0),
                    }
                )
            rows.sort(key=lambda r: (-r["points"], -r["updated_at"], r["name"]))
            return rows[:limit]

    def find_by_name(self, query: str) -> list[dict]:
        q = (query or "").strip().casefold()
        if not q:
            return []
        with self._lock:
            hits = []
            for uid, rec in self.users.items():
                if not isinstance(rec, dict):
                    continue
                name = str(rec.get("name") or uid)
                if q in name.casefold() or q == str(uid):
                    points = int(rec.get("points", 0) or 0)
                    info = level_info(points)
                    hits.append(
                        {
                            "uid": str(uid),
                            "name": name,
                            "points": points,
                            "level": info["level"],
                            "title": info["title"],
                        }
                    )
            hits.sort(key=lambda r: (-r["points"], r["name"]))
            return hits

    # ---------- 互动 ----------

    def chat(
        self,
        uid: str,
        name: str,
        now: float,
        cooldown_sec: int,
        base_gain: int,
        first_bonus: int,
    ) -> dict:
        """普通聊天加好感：有冷却，首次聊天有额外奖励。"""
        now = float(now)
        today = _date(now)
        with self._lock:
            rec = self._ensure(uid, name, now)
            rec["total_chats"] = int(rec.get("total_chats", 0) or 0) + 1
            before = level_info(int(rec.get("points", 0) or 0))["level"]
            gain = 0
            first_today = False
            last_at = float(rec.get("last_chat_at", 0) or 0)
            if cooldown_sec <= 0 or now - last_at >= cooldown_sec:
                amount = max(0, int(base_gain))
                if rec.get("last_chat_date") != today:
                    first_today = True
                    amount += max(0, int(first_bonus))
                gain = self._grant(rec, amount, today, now)
                rec["last_chat_at"] = now
                rec["last_chat_date"] = today
            self._touch(rec, now)
            after = level_info(int(rec.get("points", 0) or 0))["level"]
            self.save()
            return {
                "ok": True,
                "gain": gain,
                "first_today": first_today,
                "level_before": before,
                "level_after": after,
                "level_up": after > before,
                "points": int(rec.get("points", 0) or 0),
            }

    def note_chat(self, uid: str, name: str, now: float) -> dict:
        """只记录聊天次数和最近聊天时间，不加分。"""
        now = float(now)
        today = _date(now)
        with self._lock:
            rec = self._ensure(uid, name, now)
            rec["total_chats"] = int(rec.get("total_chats", 0) or 0) + 1
            rec["last_chat_at"] = now
            rec["last_chat_date"] = today
            self._touch(rec, now)
            self.save()
            return {
                "ok": True,
                "total_chats": int(rec.get("total_chats", 0) or 0),
                "points": int(rec.get("points", 0) or 0),
            }

    def interact(
        self,
        uid: str,
        name: str,
        now: float,
        cooldown_sec: int,
        gain_min: int,
        gain_max: int,
        rng: random.Random | None = None,
    ) -> dict:
        now = float(now)
        today = _date(now)
        with self._lock:
            rec = self._ensure(uid, name, now)
            before = level_info(int(rec.get("points", 0) or 0))["level"]
            last_at = float(rec.get("last_interact_at", 0) or 0)
            if cooldown_sec > 0 and now - last_at < cooldown_sec:
                wait = int(cooldown_sec - (now - last_at)) + 1
                return {
                    "ok": False,
                    "reason": "cooldown",
                    "wait": max(1, wait),
                    "gain": 0,
                    "points": int(rec.get("points", 0) or 0),
                    "level_before": before,
                    "level_after": before,
                }
            lo = max(1, int(gain_min))
            hi = max(lo, int(gain_max))
            r = rng or random
            amount = r.randint(lo, hi)
            gain = self._grant(rec, amount, today, now)
            rec["last_interact_at"] = now
            rec["total_interacts"] = int(rec.get("total_interacts", 0) or 0) + 1
            self._touch(rec, now)
            after = level_info(int(rec.get("points", 0) or 0))["level"]
            self.save()
            return {
                "ok": True,
                "gain": gain,
                "level_before": before,
                "level_after": after,
                "level_up": after > before,
                "points": int(rec.get("points", 0) or 0),
            }

    def signin(
        self,
        uid: str,
        name: str,
        now: float,
        base: int,
        bonus_max: int,
    ) -> dict:
        now = float(now)
        today = _date(now)
        yesterday = _date(now - 86400)
        with self._lock:
            rec = self._ensure(uid, name, now)
            before = level_info(int(rec.get("points", 0) or 0))["level"]
            if rec.get("last_signin_date") == today:
                return {
                    "ok": False,
                    "reason": "already",
                    "gain": 0,
                    "streak": int(rec.get("signin_streak", 0) or 0),
                    "points": int(rec.get("points", 0) or 0),
                    "level": before,
                }
            streak = 1
            if rec.get("last_signin_date") == yesterday:
                streak = int(rec.get("signin_streak", 0) or 0) + 1
            bonus = min(max(0, streak - 1), max(0, int(bonus_max)))
            amount = max(0, int(base)) + bonus
            gain = self._grant(rec, amount, today, now)
            rec["last_signin_date"] = today
            rec["signin_streak"] = streak
            rec["total_signins"] = int(rec.get("total_signins", 0) or 0) + 1
            self._touch(rec, now)
            after = level_info(int(rec.get("points", 0) or 0))["level"]
            self.save()
            return {
                "ok": True,
                "gain": gain,
                "streak": streak,
                "bonus": bonus,
                "points": int(rec.get("points", 0) or 0),
                "level_before": before,
                "level_after": after,
                "level_up": after > before,
            }

    def gift(
        self,
        uid: str,
        name: str,
        gift_key: str,
        now: float,
    ) -> dict:
        now = float(now)
        today = _date(now)
        gift = GIFTS.get(gift_key)
        if not gift:
            return {"ok": False, "reason": "unknown_gift", "gain": 0}
        with self._lock:
            rec = self._ensure(uid, name, now)
            before = level_info(int(rec.get("points", 0) or 0))["level"]
            gifts = rec.get("gifts")
            if not isinstance(gifts, dict):
                gifts = {}
                rec["gifts"] = gifts
            if gifts.get(gift_key) == today:
                return {
                    "ok": False,
                    "reason": "already",
                    "gain": 0,
                    "points": int(rec.get("points", 0) or 0),
                    "level": before,
                }
            gain = self._grant(rec, int(gift["points"]), today, now)
            gifts[gift_key] = today
            rec["total_gifts"] = int(rec.get("total_gifts", 0) or 0) + 1
            self._touch(rec, now)
            after = level_info(int(rec.get("points", 0) or 0))["level"]
            self.save()
            return {
                "ok": True,
                "gain": gain,
                "points": int(rec.get("points", 0) or 0),
                "level_before": before,
                "level_after": after,
                "level_up": after > before,
            }

    def mood_adjust(self, uid: str, name: str, delta: int, label: str, now: float) -> dict:
        """按机器人心情加减好感度：不设每日上限、没有冷却，可以扣成负数。"""
        delta = int(delta)
        now = float(now)
        today = _date(now)
        with self._lock:
            rec = self._ensure(uid, name, now)
            before_points = int(rec.get("points", 0) or 0)
            before_level = level_info(before_points)["level"]
            if delta == 0:
                return {
                    "ok": False,
                    "reason": "neutral",
                    "delta": 0,
                    "points": before_points,
                    "level_before": before_level,
                    "level_after": before_level,
                }
            after_points = before_points + delta
            rec["points"] = after_points
            if delta > 0:
                self._start_day(rec, today)
                rec["daily_gain"] = int(rec.get("daily_gain", 0) or 0) + delta
            else:
                if rec.get("daily_loss_date") != today:
                    rec["daily_loss_date"] = today
                    rec["daily_loss"] = 0
                rec["daily_loss"] = int(rec.get("daily_loss", 0) or 0) + (-delta)
            rec["last_mood_label"] = str(label or "")
            rec["last_mood_delta"] = delta
            rec["last_mood_at"] = now
            rec["total_mood_adjusts"] = int(rec.get("total_mood_adjusts", 0) or 0) + 1
            rec["updated_at"] = now
            after_level = level_info(after_points)["level"]
            self.save()
            return {
                "ok": True,
                "delta": delta,
                "mood_label": str(label or ""),
                "points": after_points,
                "level_before": before_level,
                "level_after": after_level,
                "level_up": after_level > before_level,
                "level_down": after_level < before_level,
            }

    def agent_adjust(
        self,
        uid: str,
        name: str,
        delta: int,
        reason: str,
        now: float,
    ) -> dict:
        """机器人自主调整好感度：可加可减、不设上限，并记下关系印象。"""
        delta = int(delta)
        now = float(now)
        today = _date(now)
        note = str(reason or "").strip()[:120]
        with self._lock:
            rec = self._ensure(uid, name, now)
            before_points = int(rec.get("points", 0) or 0)
            before_level = level_info(before_points)["level"]
            after_points = before_points + delta
            if delta != 0:
                rec["points"] = after_points
                if delta > 0:
                    self._start_day(rec, today)
                    rec["daily_gain"] = int(rec.get("daily_gain", 0) or 0) + delta
                else:
                    if rec.get("daily_loss_date") != today:
                        rec["daily_loss_date"] = today
                        rec["daily_loss"] = 0
                    rec["daily_loss"] = int(rec.get("daily_loss", 0) or 0) + (-delta)
                rec["last_agent_delta"] = delta
                rec["total_agent_adjusts"] = int(rec.get("total_agent_adjusts", 0) or 0) + 1
            rec["last_agent_reason"] = note
            rec["last_agent_at"] = now
            if note:
                notes = rec.get("agent_notes")
                if not isinstance(notes, list):
                    notes = []
                    rec["agent_notes"] = notes
                notes.append({"delta": delta, "note": note, "at": now})
                del notes[:-10]
            rec["updated_at"] = now
            after_level = level_info(after_points)["level"]
            self.save()
            return {
                "ok": True,
                "reason": "note" if delta == 0 else "ok",
                "delta": delta,
                "agent_reason": note,
                "points": after_points,
                "level_before": before_level,
                "level_after": after_level,
                "level_up": after_level > before_level,
                "level_down": after_level < before_level,
            }

    def adjust(self, uid: str, name: str, delta: int, now: float) -> dict:
        """管理员手动增减好感度，允许扣成负数，不受每日上限影响。"""
        now = float(now)
        with self._lock:
            rec = self._ensure(uid, name, now)
            before_points = int(rec.get("points", 0) or 0)
            before_level = level_info(before_points)["level"]
            delta = int(delta)
            after_points = before_points + delta
            rec["points"] = after_points
            rec["updated_at"] = now
            after_level = level_info(after_points)["level"]
            self.save()
            return {
                "ok": True,
                "delta": delta,
                "points": after_points,
                "level_before": before_level,
                "level_after": after_level,
                "level_up": after_level > before_level,
                "level_down": after_level < before_level,
            }

    def seed_points(self, uid: str, name: str, points: int, now: float, chats: int = 0) -> dict:
        """首次安装时用历史对话初始化某人的好感度。"""
        now = float(now)
        with self._lock:
            rec = self._ensure(uid, name, now)
            before = int(rec.get("points", 0) or 0)
            rec["points"] = int(points)
            if chats:
                rec["total_chats"] = max(int(rec.get("total_chats", 0) or 0), int(chats))
            rec["updated_at"] = now
            self.save()
            return {"ok": True, "uid": str(uid), "before": before, "points": int(points)}

    # ---------- 管理 ----------

    def reset(self, uid: str) -> bool:
        with self._lock:
            removed = self.users.pop(str(uid), None) is not None
            if removed:
                self.save()
            return removed

    def reset_all(self) -> int:
        with self._lock:
            count = len(self.users)
            self.users = {}
            self.save()
            return count

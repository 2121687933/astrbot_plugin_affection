"""好感度：日常聊天、签到、贴贴、送礼，慢慢攒出来的关系。"""

from __future__ import annotations

import random
import re
import time
from pathlib import Path
from types import SimpleNamespace

from astrbot.api import logger
from astrbot.api.event import AstrMessageEvent, filter
from astrbot.api.star import Context, Star, register

from .affection.cards import (
    GIFTS,
    GIFT_ORDER,
    gift_line,
    interact_line,
    progress_bar,
    resolve_gift,
)
from .affection.store import AffectionStore

PLUGIN_NAME = "astrbot_plugin_affection"
PLUGIN_AUTHOR = "大肥鱼"
PLUGIN_DESC = "会记住每次聊天，慢慢攒出好感度"
PLUGIN_VERSION = "1.1.2"

VIEW_ALIASES = {"好感", "affection", "aff"}
SIGN_ALIASES = {"sign", "checkin", "qiandao"}
INTERACT_ALIASES = {"贴", "tietie", "hug"}
GIFT_ALIASES = {"礼物", "gift", "songli"}
TOP_ALIASES = {"affectiontop", "好感排行"}
HELP_ALIASES = {"affectionhelp", "好感说明"}
RESET_ALIASES = {"affectionreset", "重置好感"}
DEDUCT_ALIASES = {"扣好感", "减好感度", "affectionminus", "affminus"}
GLUED_DEDUCT_RE = re.compile(
    r"(?i)^/?\s*(?:减好感度|减好感|扣好感度|扣好感|affectionminus|affminus)(\d+)(?:\s+(.*))?$",
)
ADD_ALIASES = {"加好感度", "增加好感", "affectionplus", "affplus"}
GLUED_ADD_RE = re.compile(
    r"(?i)^/?\s*(?:加好感度|加好感|增加好感度|增加好感|affectionplus|affplus)(\d+)(?:\s+(.*))?$",
)

DEFAULT_PENALTY_KEYWORDS = "滚,滚开,闭嘴,讨厌你,烦死了,你有病,废物,垃圾,不想理你,去死,别烦我,恶心"


def _data_root(name: str) -> Path:
    candidates = []
    try:
        from astrbot.core.utils.astrbot_path import get_astrbot_data_path

        candidates.append(Path(get_astrbot_data_path()) / "plugin_data" / name)
    except Exception:
        pass
    try:
        from astrbot.api.star import StarTools

        candidates.append(Path(StarTools.get_data_dir(name)))
    except Exception:
        pass
    candidates.append(Path(__file__).resolve().parent / "data")
    for path in candidates:
        try:
            path.mkdir(parents=True, exist_ok=True)
            return path
        except Exception:
            continue
    return Path.cwd() / "data"


def _as_bool(value, default: bool = True) -> bool:
    if isinstance(value, bool):
        return value
    if isinstance(value, str):
        s = value.strip().lower()
        if s in {"1", "true", "yes", "on", "开"}:
            return True
        if s in {"0", "false", "no", "off", "关"}:
            return False
        return default
    if value is None:
        return default
    try:
        return bool(value)
    except Exception:
        return default


def _as_int(value, default: int, minimum: int = 0) -> int:
    try:
        n = int(value)
    except Exception:
        n = default
    return max(minimum, n)


@register(PLUGIN_NAME, PLUGIN_AUTHOR, PLUGIN_DESC, PLUGIN_VERSION)
class AffectionPlugin(Star):
    def __init__(self, context: Context, config: dict | None = None):
        super().__init__(context)
        self.config = config if isinstance(config, dict) else {}
        self.data_dir = _data_root(PLUGIN_NAME)
        self.store = AffectionStore(self.data_dir / "affection.json")
        self.rng = random.Random()

    # ---------- 配置 ----------

    def _raw(self, key: str, default=None):
        try:
            value = self.config.get(key, default)
        except Exception:
            value = default
        return default if value is None else value

    @staticmethod
    def _keywords(value) -> list[str]:
        if isinstance(value, (list, tuple, set)):
            items = [str(x) for x in value]
        else:
            items = re.split(r"[,，、;；\n]+", str(value or ""))
        return [item.strip().casefold() for item in items if item.strip()]

    def _settings(self) -> SimpleNamespace:
        raw_keywords = self._raw("penalty_keywords", DEFAULT_PENALTY_KEYWORDS)
        return SimpleNamespace(
            enabled=_as_bool(self._raw("enabled", True), True),
            auto_chat=_as_bool(self._raw("auto_chat", True), True),
            chat_cooldown_sec=_as_int(self._raw("chat_cooldown_sec", 300), 300, 0),
            chat_gain=_as_int(self._raw("chat_gain", 1), 1, 0),
            first_chat_bonus=_as_int(self._raw("first_chat_bonus", 1), 1, 0),
            daily_cap=_as_int(self._raw("daily_cap", 40), 40, 0),
            signin_base=_as_int(self._raw("signin_base", 2), 2, 0),
            signin_streak_bonus_max=_as_int(self._raw("signin_streak_bonus_max", 4), 4, 0),
            interact_cooldown_sec=_as_int(self._raw("interact_cooldown_sec", 1800), 1800, 0),
            interact_gain_min=_as_int(self._raw("interact_gain_min", 1), 1, 1),
            interact_gain_max=_as_int(self._raw("interact_gain_max", 2), 2, 1),
            inject_prompt=_as_bool(self._raw("inject_prompt", True), True),
            top_limit=_as_int(self._raw("top_limit", 10), 10, 1),
            auto_penalty=_as_bool(self._raw("auto_penalty", True), True),
            penalty_cooldown_sec=_as_int(self._raw("penalty_cooldown_sec", 300), 300, 0),
            penalty_amount=_as_int(self._raw("penalty_amount", 2), 2, 1),
            penalty_daily_cap=_as_int(self._raw("penalty_daily_cap", 20), 20, 0),
            penalty_keywords=self._keywords(raw_keywords),
        )

    # ---------- 事件工具 ----------

    @staticmethod
    def _uid(event: AstrMessageEvent) -> str:
        try:
            return str(event.get_sender_id() or "")
        except Exception:
            return ""

    @staticmethod
    def _name(event: AstrMessageEvent) -> str:
        uid = ""
        try:
            uid = str(event.get_sender_id() or "")
        except Exception:
            pass
        try:
            name = str(event.get_sender_name() or "").strip()
            if name:
                return name
        except Exception:
            pass
        return uid

    @staticmethod
    def _is_admin(event: AstrMessageEvent) -> bool:
        try:
            return bool(event.is_admin())
        except Exception:
            return False

    @staticmethod
    def _args(event: AstrMessageEvent, command: str, aliases: set[str]) -> str:
        text = str(getattr(event, "message_str", "") or "").strip()
        if not text:
            return ""
        parts = text.split(None, 1)
        head = parts[0].lstrip("/／").strip()
        if head == command or head in aliases:
            return parts[1].strip() if len(parts) > 1 else ""
        if len(parts) > 1:
            return parts[1].strip()
        return ""

    @staticmethod
    def _components(event: AstrMessageEvent) -> list:
        obj = getattr(event, "message_obj", None)
        if obj is None:
            return []
        for attr in ("message", "message_chain", "chain"):
            comps = getattr(obj, attr, None)
            if comps:
                try:
                    return list(comps)
                except Exception:
                    return []
        return []

    @staticmethod
    def _type_of(comp) -> str:
        raw = getattr(comp, "type", "")
        if hasattr(raw, "value"):
            raw = raw.value
        return str(raw or "").lower()

    def _at_target(self, event: AstrMessageEvent):
        for comp in self._components(event):
            if self._type_of(comp) != "at" and type(comp).__name__.lower() != "at":
                continue
            qq = getattr(comp, "qq", None)
            if qq is None:
                continue
            qid = str(qq).strip()
            if not qid or qid.lower() == "all":
                continue
            name = str(getattr(comp, "name", "") or "").strip()
            return qid, name
        return None

    def _reply_target(self, event: AstrMessageEvent):
        for comp in self._components(event):
            if self._type_of(comp) != "reply" and type(comp).__name__.lower() != "reply":
                continue
            sid = getattr(comp, "sender_id", None)
            if sid in (None, "", 0, "0"):
                continue
            name = str(getattr(comp, "sender_nickname", "") or "").strip()
            return str(sid), name
        return None

    def _resolve_target(self, event: AstrMessageEvent, raw: str, allow_self: bool = True):
        """解析 @ / 回复 / QQ号 / 昵称；返回 (uid, name, error)。"""
        raw = (raw or "").strip()
        uid_self = self._uid(event)
        if raw in {"我", "自己", "me"}:
            if not allow_self:
                return None, None, "这里需要指定对方，不能填「我」"
            return uid_self, self._name(event), "" if uid_self else "找不到发送者信息"

        at = self._at_target(event)
        if at:
            return at[0], at[1], ""

        if raw:
            m = re.fullmatch(r"\s*(?:qq)?\s*[:：]?\s*(\d{5,12})\s*", raw, re.I)
            if m:
                return m.group(1), "", ""
            q = raw.lstrip("@＠").strip()
            if q in {"我", "自己", "me"} and allow_self:
                return uid_self, self._name(event), ""
            hits = self.store.find_by_name(q)
            if not hits:
                return None, None, f"没有找到「{q}」，试试 @TA 或直接写 QQ 号"
            exact = [h for h in hits if h["uid"] == q or h["name"].casefold() == q.casefold()]
            if len(exact) == 1:
                return exact[0]["uid"], exact[0]["name"], ""
            if len(hits) == 1:
                return hits[0]["uid"], hits[0]["name"], ""
            names = "、".join(f"{h['name']}({h['uid']})" for h in hits[:3])
            return None, None, f"找到好几个匹配「{q}」的人：{names}，请用 QQ 号指定"

        if not raw:
            rep = self._reply_target(event)
            if rep:
                return rep[0], rep[1], ""
        if allow_self:
            if not uid_self:
                return None, None, "找不到发送者信息"
            return uid_self, self._name(event), ""
        return None, None, "请 @ 对方、回复对方消息，或写上 QQ 号"

    # ---------- 文本工具 ----------

    @staticmethod
    def _wait_text(seconds: int) -> str:
        seconds = max(1, int(seconds))
        if seconds >= 60:
            minutes, sec = divmod(seconds, 60)
            if minutes >= 60:
                hours, minutes = divmod(minutes, 60)
                return f"{hours} 小时 {minutes} 分钟"
            return f"{minutes} 分 {sec} 秒" if sec else f"{minutes} 分钟"
        return f"{seconds} 秒"

    @staticmethod
    def _gift_catalog() -> str:
        parts = []
        for key in GIFT_ORDER:
            g = GIFTS[key]
            parts.append(f"{g['emoji']} {g['name']} +{g['points']}")
        return "｜".join(parts)

    @staticmethod
    def _view_text(info: dict, daily_cap: int) -> str:
        lines = [
            f"【好感度】{info['name']}",
            f"Lv.{info['level']}「{info['title']}」· {info['points']} 分",
            f"{progress_bar(info['progress'])} {int(round(info['progress'] * 100))}%",
        ]
        if info["next"] is None:
            lines.append("已经是最高等级啦，你们的关系稳稳的。")
        else:
            lines.append(f"距离下一级「{info['next_title']}」还差 {info['to_next']} 分")
        if daily_cap > 0:
            remain = max(0, daily_cap - int(info.get("daily_gain", 0)))
            lines.append(f"今日已获得：{info.get('daily_gain', 0)} / {daily_cap} 分（还可获得 {remain} 分）")
        else:
            lines.append(f"今日已获得：{info.get('daily_gain', 0)} 分")
        if info.get("daily_loss", 0):
            lines.append(f"今日已扣除：{info.get('daily_loss', 0)} 分")
        lines.append(
            f"连续签到 {info.get('signin_streak', 0)} 天 ｜ "
            f"聊天 {info.get('total_chats', 0)} 次 · 签到 {info.get('total_signins', 0)} 次 · "
            f"贴贴 {info.get('total_interacts', 0)} 次 · 送礼 {info.get('total_gifts', 0)} 次 · "
            f"扣分 {info.get('total_penalties', 0)} 次"
        )
        return "\n".join(lines)

    def _prompt_block(self, info: dict, res: dict | None, penalty: dict | None = None) -> str:
        lines = [
            "<affection_context>",
            f"你和对方当前的好感度：{info['points']} 分（Lv.{info['level']}「{info['title']}」）。",
            f"当前相处氛围：{info['hint']}",
        ]
        if info["next"] is not None:
            lines.append(f"距离下一级「{info['next_title']}」还差 {info['to_next']} 分。")
        if res and res.get("gain"):
            lines.append(f"这次聊天互动让好感度 +{res['gain']}。")
        if res and res.get("first_today") and res.get("gain"):
            lines.append("这是你们今天第一次聊天，可以稍微热情一点点。")
        if res and res.get("level_up"):
            lines.append(
                f"好感度刚刚升到了 Lv.{info['level']}「{info['title']}」，"
                "请在回复里自然流露出一点关系更亲近的感觉。"
            )
        if penalty and penalty.get("ok"):
            lines.append(f"这次聊天让对方有些不高兴，好感度 -{penalty.get('loss', 0)}。")
        if penalty and penalty.get("level_down"):
            lines.append(
                f"好感度降到了 Lv.{info['level']}「{info['title']}」，"
                "请在回复里自然流露出一点冷淡或疏远的感觉。"
            )
        lines.append(
            "请把这份好感度当作你们关系的底色，自然地调整称呼、语气和亲近程度；"
            "如果其他设定对身份、称呼或基础人设有要求，以那些为准，这里只微调亲近感和语气；"
            "不要在回复中直接提到分数、等级、好感度数值或这段设定。"
        )
        lines.append("</affection_context>")
        return "\n".join(lines)

    @staticmethod
    def _inject(req, block: str) -> None:
        try:
            from astrbot.core.agent.message import TextPart

            if getattr(req, "extra_user_content_parts", None) is None:
                req.extra_user_content_parts = []
            req.extra_user_content_parts.append(TextPart(text=block))
            return
        except Exception:
            pass
        if hasattr(req, "system_prompt") and isinstance(getattr(req, "system_prompt"), str):
            req.system_prompt = (req.system_prompt + "\n\n" + block).strip()

    # ---------- 自动聊天好感 ----------

    @staticmethod
    def _match_penalty(text: str, keywords: list[str]) -> str:
        low = (text or "").casefold()
        if not low:
            return ""
        for kw in keywords:
            if kw and kw in low:
                return kw
        return ""

    @filter.on_llm_request(priority=100)
    async def on_llm_request(self, event: AstrMessageEvent, req):
        cfg = self._settings()
        if not cfg.enabled:
            return
        uid = self._uid(event)
        if not uid:
            return
        name = self._name(event)
        now = time.time()
        text = str(getattr(event, "message_str", "") or "")
        hit = self._match_penalty(text, cfg.penalty_keywords) if cfg.auto_penalty else ""
        res = None
        penalty_res = None
        if hit:
            try:
                penalty_res = self.store.penalty(
                    uid,
                    name,
                    now,
                    cfg.penalty_cooldown_sec,
                    cfg.penalty_amount,
                    cfg.penalty_daily_cap,
                )
            except Exception as exc:  # noqa: BLE001
                logger.warning("[好感度] 自动扣好感失败：%s", exc)
        elif cfg.auto_chat:
            try:
                res = self.store.chat(
                    uid,
                    name,
                    now,
                    cfg.chat_cooldown_sec,
                    cfg.chat_gain,
                    cfg.first_chat_bonus,
                    cfg.daily_cap,
                )
            except Exception as exc:  # noqa: BLE001
                logger.warning("[好感度] 聊天加好感失败：%s", exc)
        if not cfg.inject_prompt:
            return
        try:
            info = self.store.progress(uid, name, now)
            self._inject(req, self._prompt_block(info, res, penalty_res))
        except Exception as exc:  # noqa: BLE001
            logger.warning("[好感度] 提示注入失败：%s", exc)

    # ---------- 命令入口 ----------

    @filter.command("好感度", alias=VIEW_ALIASES)
    async def cmd_view(self, event: AstrMessageEvent):
        async for line in self._impl_view(event):
            yield line

    @filter.command("签到", alias=SIGN_ALIASES)
    async def cmd_signin(self, event: AstrMessageEvent):
        async for line in self._impl_signin(event):
            yield line

    @filter.command("贴贴", alias=INTERACT_ALIASES)
    async def cmd_interact(self, event: AstrMessageEvent):
        async for line in self._impl_interact(event):
            yield line

    @filter.command("送礼", alias=GIFT_ALIASES)
    async def cmd_gift(self, event: AstrMessageEvent):
        async for line in self._impl_gift(event):
            yield line

    @filter.command("好感榜", alias=TOP_ALIASES)
    async def cmd_top(self, event: AstrMessageEvent):
        async for line in self._impl_top(event):
            yield line

    @filter.command("好感帮助", alias=HELP_ALIASES)
    async def cmd_help(self, event: AstrMessageEvent):
        async for line in self._impl_help(event):
            yield line

    @filter.command("好感重置", alias=RESET_ALIASES)
    async def cmd_reset(self, event: AstrMessageEvent):
        async for line in self._impl_reset(event):
            yield line

    @filter.command("减好感", alias=DEDUCT_ALIASES)
    async def cmd_deduct(self, event: AstrMessageEvent):
        async for line in self._impl_deduct(event):
            yield line

    @filter.regex(GLUED_DEDUCT_RE.pattern)
    async def cmd_deduct_glued(self, event: AstrMessageEvent):
        text = str(getattr(event, "message_str", "") or "").strip()
        match = GLUED_DEDUCT_RE.match(text)
        if not match:
            return
        raw = match.group(1)
        target = (match.group(2) or "").strip()
        if target:
            raw = f"{raw} {target}"
        event.stop_event()
        async for line in self._impl_deduct(event, raw):
            yield line

    @filter.command("加好感", alias=ADD_ALIASES)
    async def cmd_add(self, event: AstrMessageEvent):
        async for line in self._impl_add(event):
            yield line

    @filter.regex(GLUED_ADD_RE.pattern)
    async def cmd_add_glued(self, event: AstrMessageEvent):
        text = str(getattr(event, "message_str", "") or "").strip()
        match = GLUED_ADD_RE.match(text)
        if not match:
            return
        raw = match.group(1)
        target = (match.group(2) or "").strip()
        if target:
            raw = f"{raw} {target}"
        event.stop_event()
        async for line in self._impl_add(event, raw):
            yield line

    # ---------- 命令实现 ----------

    async def _impl_view(self, event: AstrMessageEvent):
        cfg = self._settings()
        if not cfg.enabled:
            yield event.plain_result("好感度功能关掉了")
            return
        raw = self._args(event, "好感度", VIEW_ALIASES)
        uid, name, err = self._resolve_target(event, raw, allow_self=True)
        if err:
            yield event.plain_result(err)
            return
        info = self.store.progress(uid, name)
        yield event.plain_result(self._view_text(info, cfg.daily_cap))

    async def _impl_signin(self, event: AstrMessageEvent):
        cfg = self._settings()
        if not cfg.enabled:
            yield event.plain_result("好感度功能关掉了")
            return
        uid = self._uid(event)
        if not uid:
            yield event.plain_result("找不到发送者信息")
            return
        name = self._name(event)
        now = time.time()
        res = self.store.signin(
            uid,
            name,
            now,
            cfg.signin_base,
            cfg.signin_streak_bonus_max,
            cfg.daily_cap,
        )
        if not res.get("ok"):
            if res.get("reason") == "already":
                info = self.store.progress(uid, name, now)
                yield event.plain_result(
                    f"今天已经签到过了，连续签到 {res.get('streak', 0)} 天。"
                    f"当前好感度 {info['points']} 分（Lv.{info['level']}「{info['title']}」）"
                )
            else:
                yield event.plain_result("签到失败了，稍后再试试")
            return
        info = self.store.progress(uid, name, now)
        text = f"签到成功！好感度 +{res['gain']}（连续签到 {res['streak']} 天，连签加成 +{res.get('bonus', 0)}）"
        if res.get("capped"):
            text += "\n今天的好感度已经到上限啦，明天再来吧"
        if res.get("level_up"):
            text += f"\n升级啦！现在是 Lv.{info['level']}「{info['title']}」"
        text += f"\n当前好感度：{info['points']} 分"
        yield event.plain_result(text)

    async def _impl_interact(self, event: AstrMessageEvent):
        cfg = self._settings()
        if not cfg.enabled:
            yield event.plain_result("好感度功能关掉了")
            return
        uid = self._uid(event)
        if not uid:
            yield event.plain_result("找不到发送者信息")
            return
        name = self._name(event)
        now = time.time()
        res = self.store.interact(
            uid,
            name,
            now,
            cfg.interact_cooldown_sec,
            cfg.interact_gain_min,
            cfg.interact_gain_max,
            cfg.daily_cap,
            self.rng,
        )
        if not res.get("ok"):
            if res.get("reason") == "cooldown":
                yield event.plain_result(f"别急嘛，{self._wait_text(res.get('wait', 1))}后再来贴贴")
            elif res.get("reason") == "capped":
                yield event.plain_result("今天的好感度已经到上限了，明天再贴贴吧")
            else:
                yield event.plain_result("现在贴不了，稍后再试")
            return
        info = self.store.progress(uid, name, now)
        text = interact_line(res["level_after"], self.rng)
        text += f"\n好感度 +{res['gain']}（共 {info['points']} 分）"
        if res.get("capped"):
            text += "，今天的好感度已经到上限啦"
        if res.get("level_up"):
            text += f"\n升级啦！Lv.{info['level']}「{info['title']}」"
        yield event.plain_result(text)

    async def _impl_gift(self, event: AstrMessageEvent):
        cfg = self._settings()
        if not cfg.enabled:
            yield event.plain_result("好感度功能关掉了")
            return
        uid = self._uid(event)
        if not uid:
            yield event.plain_result("找不到发送者信息")
            return
        name = self._name(event)
        raw = self._args(event, "送礼", GIFT_ALIASES)
        if not raw:
            yield event.plain_result(
                "可以送的礼物：\n" + self._gift_catalog() + "\n用法：/送礼 奶茶（每种礼物每天可送一次）"
            )
            return
        key = resolve_gift(raw)
        if not key:
            yield event.plain_result("没有「" + raw + "」这个礼物哦。可以送：\n" + self._gift_catalog())
            return
        now = time.time()
        res = self.store.gift(uid, name, key, now, cfg.daily_cap)
        if not res.get("ok"):
            if res.get("reason") == "already":
                yield event.plain_result(f"今天已经送过{GIFTS[key]['name']}啦，明天再来吧")
            elif res.get("reason") == "capped":
                yield event.plain_result("今天的好感度已经到上限了，礼物先留着吧")
            else:
                yield event.plain_result("送礼失败了，稍后再试")
            return
        info = self.store.progress(uid, name, now)
        text = gift_line(res["level_after"], key, self.rng)
        text += f"\n好感度 +{res['gain']}（共 {info['points']} 分）"
        if res.get("capped"):
            text += "，今天已达上限"
        if res.get("level_up"):
            text += f"\n升级啦！Lv.{info['level']}「{info['title']}」"
        yield event.plain_result(text)

    async def _impl_top(self, event: AstrMessageEvent):
        cfg = self._settings()
        if not cfg.enabled:
            yield event.plain_result("好感度功能关掉了")
            return
        rows = self.store.top(cfg.top_limit)
        if not rows:
            yield event.plain_result("好感榜还是空的，多和大家聊聊天吧")
            return
        lines = ["【好感榜】"]
        medals = {0: "🥇", 1: "🥈", 2: "🥉"}
        for i, row in enumerate(rows):
            prefix = medals.get(i, f"{i + 1}.")
            lines.append(f"{prefix} {row['name']} — {row['points']} 分（Lv.{row['level']}「{row['title']}」）")
        yield event.plain_result("\n".join(lines))

    async def _impl_help(self, event: AstrMessageEvent):
        yield event.plain_result(
            "【好感度帮助】\n"
            "/好感度 [@人/QQ号/昵称] — 查看好感度，不带参数看自己\n"
            "/签到 — 每天签到，连续签到有加成\n"
            "/贴贴 — 和机器人贴贴，有冷却时间\n"
            "/送礼 <礼物> — 送礼物加好感，每种礼物每天一次\n"
            "/好感榜 — 看看大家的好感排名\n"
            "/好感重置 @人|全部 确认 — 管理员重置好感度\n"
            "/加好感 <分数> [@人/QQ号/昵称] — 管理员增加好感度（也支持 /加好感度100 这种连写）\n"
            "/减好感 <分数> [@人/QQ号/昵称] — 管理员扣除好感度（可扣成负数；也支持 /减好感度100 这种连写）\n"
            "/好感帮助 — 显示这段说明\n\n"
            "日常聊天、签到、贴贴、送礼都会慢慢积累好感度；说难听的话会扣好感度。等级越高，机器人会越亲近。\n"
            "礼物：" + self._gift_catalog()
        )

    async def _impl_deduct(self, event: AstrMessageEvent, raw_override: str | None = None):
        cfg = self._settings()
        if not cfg.enabled:
            yield event.plain_result("好感度功能关掉了")
            return
        if not self._is_admin(event):
            yield event.plain_result("只有管理员能调整好感度")
            return
        raw = raw_override if raw_override is not None else self._args(event, "减好感", DEDUCT_ALIASES)
        parts = raw.split(None, 1)
        if not parts:
            yield event.plain_result("用法：/减好感 <分数> [@人/QQ号/昵称]\n例：/减好感 5 或 /减好感 5 20002")
            return
        try:
            points = int(parts[0])
        except Exception:
            yield event.plain_result("分数要写正整数，比如 /减好感 5")
            return
        if points <= 0:
            yield event.plain_result("扣除的分数要大于 0")
            return
        target_raw = parts[1].strip() if len(parts) > 1 else ""
        uid, name, err = self._resolve_target(event, target_raw, allow_self=True)
        if err:
            yield event.plain_result(err)
            return
        now = time.time()
        res = self.store.adjust(uid, name, -points, now)
        info = self.store.progress(uid, name, now)
        display = info.get("name") or name or uid
        text = (
            f"已扣除 {display} {points} 分好感度，"
            f"当前 {info['points']} 分（Lv.{info['level']}「{info['title']}」）"
        )
        if res.get("level_down"):
            text += f"\n关系等级下降到了 Lv.{info['level']}「{info['title']}」"
        yield event.plain_result(text)

    async def _impl_add(self, event: AstrMessageEvent, raw_override: str | None = None):
        cfg = self._settings()
        if not cfg.enabled:
            yield event.plain_result("好感度功能关掉了")
            return
        if not self._is_admin(event):
            yield event.plain_result("只有管理员能调整好感度")
            return
        raw = raw_override if raw_override is not None else self._args(event, "加好感", ADD_ALIASES)
        parts = raw.split(None, 1)
        if not parts:
            yield event.plain_result("用法：/加好感 <分数> [@人/QQ号/昵称]\n例：/加好感 5 或 /加好感 5 20002")
            return
        try:
            points = int(parts[0])
        except Exception:
            yield event.plain_result("分数要写正整数，比如 /加好感 5")
            return
        if points <= 0:
            yield event.plain_result("增加的分数要大于 0")
            return
        target_raw = parts[1].strip() if len(parts) > 1 else ""
        uid, name, err = self._resolve_target(event, target_raw, allow_self=True)
        if err:
            yield event.plain_result(err)
            return
        now = time.time()
        res = self.store.adjust(uid, name, points, now)
        info = self.store.progress(uid, name, now)
        display = info.get("name") or name or uid
        text = (
            f"已增加 {display} {points} 分好感度，"
            f"当前 {info['points']} 分（Lv.{info['level']}「{info['title']}」）"
        )
        if res.get("level_up"):
            text += f"\n关系等级提升到了 Lv.{info['level']}「{info['title']}」"
        yield event.plain_result(text)

    async def _impl_reset(self, event: AstrMessageEvent):
        cfg = self._settings()
        if not cfg.enabled:
            yield event.plain_result("好感度功能关掉了")
            return
        if not self._is_admin(event):
            yield event.plain_result("只有管理员能重置好感度")
            return
        raw = self._args(event, "好感重置", RESET_ALIASES)
        low = raw.strip().lower()
        if low.startswith("全部") or low.startswith("all"):
            if "确认" not in low and "confirm" not in low:
                yield event.plain_result("清空全部好感度需要确认：/好感重置 全部 确认")
                return
            count = self.store.reset_all()
            yield event.plain_result(f"已清空全部好感度（{count} 位）")
            return
        if not raw:
            if self._reply_target(event) is None and self._at_target(event) is None:
                yield event.plain_result("用法：/好感重置 @某人 或 QQ号；重置全部请发 /好感重置 全部 确认")
                return
        uid, name, err = self._resolve_target(event, raw, allow_self=False)
        if err:
            yield event.plain_result(err)
            return
        removed = self.store.reset(uid)
        if not removed:
            yield event.plain_result(f"没有找到 {name or uid} 的好感度记录")
            return
        display = name or (self.store.progress(uid, "", time.time()).get("name") or uid)
        yield event.plain_result(f"已重置 {display}（{uid}）的好感度")

    async def terminate(self):
        try:
            self.store.save()
        except Exception:
            pass

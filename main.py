"""好感度：日常聊天、签到、互动、送礼，慢慢攒出来的关系。"""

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
    INTERACTIONS,
    gift_line,
    interact_line,
    progress_bar,
    relationship_tone,
    resolve_gift,
    resolve_interaction,
)
from .affection.history import import_history
from .affection.impression import load_impression
from .affection.mood import MoodEngine
from .affection.store import AffectionStore

PLUGIN_NAME = "astrbot_plugin_affection"
PLUGIN_AUTHOR = "大肥鱼"
PLUGIN_DESC = "会自己感受、按关系撒娇或亮出语言尖刀，能和贴贴抱抱等互动词互动，还能读取印象插件并与它联动的插件"
PLUGIN_VERSION = "1.9.1"

VIEW_ALIASES = {"好感", "affection", "aff"}
SIGN_ALIASES = {"sign", "checkin", "qiandao"}
INTERACT_ALIASES = {
    word
    for item in INTERACTIONS.values()
    for word in ({item["name"]} | set(item["aliases"]))
} - {"贴贴"}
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


def _cmd_pattern(command: str, aliases: set[str]) -> re.Pattern[str]:
    """匹配带不带 / 的命令；只匹配命令本身或命令加空格参数，避免误伤普通聊天。"""
    words = sorted({command, *aliases}, key=len, reverse=True)
    joined = "|".join(re.escape(w) for w in words)
    return re.compile(rf"(?i)^/?\s*(?:{joined})(?:\s+(.*))?$")


VIEW_RE = _cmd_pattern("好感度", VIEW_ALIASES)
SIGN_RE = _cmd_pattern("签到", SIGN_ALIASES)
INTERACT_RE = _cmd_pattern("贴贴", INTERACT_ALIASES)
GIFT_RE = _cmd_pattern("送礼", GIFT_ALIASES)
TOP_RE = _cmd_pattern("好感榜", TOP_ALIASES)
HELP_RE = _cmd_pattern("好感帮助", HELP_ALIASES)
RESET_RE = _cmd_pattern("好感重置", RESET_ALIASES)
ADD_RE = _cmd_pattern("加好感", ADD_ALIASES)
DEDUCT_RE = _cmd_pattern("减好感", DEDUCT_ALIASES)


def _data_root(name: str) -> Path:
    errors = []
    try:
        from astrbot.api.star import StarTools

        path = Path(StarTools.get_data_dir(name))
        path.mkdir(parents=True, exist_ok=True)
        return path
    except Exception as exc:
        errors.append(str(exc))
    try:
        from astrbot.core.utils.astrbot_path import get_astrbot_data_path

        path = Path(get_astrbot_data_path()) / "plugin_data" / name
        path.mkdir(parents=True, exist_ok=True)
        return path
    except Exception as exc:
        errors.append(str(exc))
    raise RuntimeError("无法获取 AstrBot 插件数据目录：" + "；".join(errors))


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
        self.mood = MoodEngine(self.data_dir / "mood.json")
        self.rng = random.Random()
        self.history_import = self._import_history_once()

    def _import_history_once(self) -> dict:
        """首次安装时从本地历史聊天里初始化好感度；只读数据库，不碰上下文。"""
        try:
            cfg = self._settings()
            if not getattr(cfg, "history_import_enabled", True):
                return {"ok": True, "skipped": "disabled", "users": 0, "messages": 0}
            result = import_history(
                self.store,
                self.data_dir,
                days=getattr(cfg, "history_import_days", 7),
                max_points=getattr(cfg, "history_import_max_points", 100),
            )
            if result.get("status") == "imported":
                logger.info(
                    "[好感度] 首次安装：从近 %s 天聊天记录初始化了 %s 位用户（%s 条消息）",
                    getattr(cfg, "history_import_days", 7),
                    result.get("users", 0),
                    result.get("messages", 0),
                )
            elif result.get("skipped") not in {None, "already_imported", "existing_data"}:
                logger.info("[好感度] 历史导入跳过：%s", result.get("skipped"))
            return result
        except Exception as exc:  # noqa: BLE001
            logger.warning("[好感度] 首次历史导入失败（不影响正常使用）：%s", exc)
            return {"ok": False, "skipped": "error", "error": str(exc), "users": 0, "messages": 0}

    # ---------- 配置 ----------

    def _raw(self, key: str, default=None):
        try:
            value = self.config.get(key, default)
        except Exception:
            value = default
        return default if value is None else value

    def _settings(self) -> SimpleNamespace:
        return SimpleNamespace(
            enabled=_as_bool(self._raw("enabled", True), True),
            signin_base=_as_int(self._raw("signin_base", 2), 2, 0),
            signin_streak_bonus_max=_as_int(self._raw("signin_streak_bonus_max", 4), 4, 0),
            interact_cooldown_sec=_as_int(self._raw("interact_cooldown_sec", 1800), 1800, 0),
            interact_gain_min=_as_int(self._raw("interact_gain_min", 1), 1, 1),
            interact_gain_max=_as_int(self._raw("interact_gain_max", 2), 2, 1),
            inject_prompt=_as_bool(self._raw("inject_prompt", True), True),
            top_limit=_as_int(self._raw("top_limit", 10), 10, 1),
            auto_mood=_as_bool(self._raw("auto_mood", True), True),
            mood_scale=_as_int(self._raw("mood_scale", 10), 10, 1),
            agent_tools=_as_bool(self._raw("agent_tools", True), True),
            link_impression=_as_bool(self._raw("link_impression", True), True),
            history_import_enabled=_as_bool(self._raw("history_import_enabled", True), True),
            history_import_days=min(365, _as_int(self._raw("history_import_days", 7), 7, 1)),
            history_import_max_points=min(
                1000, _as_int(self._raw("history_import_max_points", 100), 100, 1)
            ),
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
    def _get_extra(event: AstrMessageEvent, key: str, default=None):
        fn = getattr(event, "get_extra", None)
        if callable(fn):
            try:
                return fn(key, default)
            except TypeError:
                try:
                    return fn(key)
                except Exception:
                    pass
            except Exception:
                pass
        return getattr(event, key, default)

    @staticmethod
    def _set_extra(event: AstrMessageEvent, key: str, value) -> None:
        fn = getattr(event, "set_extra", None)
        if callable(fn):
            try:
                fn(key, value)
                return
            except Exception:
                pass
        try:
            setattr(event, key, value)
        except Exception:
            pass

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
    def _response_text(response) -> str:
        raw = ""
        rc = getattr(response, "result_chain", None)
        chain = getattr(rc, "chain", None) if rc else None
        if chain:
            parts = []
            for comp in chain:
                name = type(comp).__name__.lower()
                if name == "plain" or hasattr(comp, "text"):
                    txt = str(getattr(comp, "text", "") or "")
                    if txt:
                        parts.append(txt)
            raw = "\n".join(parts)
        if not raw:
            raw = (
                getattr(response, "completion_text", "")
                or getattr(response, "_completion_text", "")
                or ""
            )
        return str(raw).strip()

    @staticmethod
    def _view_text(
        info: dict,
        mood: dict | None = None,
        impression: dict | None = None,
    ) -> str:
        lines = [
            f"【好感度】{info['name']}",
            f"Lv.{info['level']}「{info['title']}」· {info['points']} 分",
            f"{progress_bar(info['progress'])} {int(round(info['progress'] * 100))}%",
        ]
        if mood and mood.get("label"):
            lines.append(f"机器人当前心情：{mood['label']}")
        if impression and (impression.get("summary") or impression.get("tags")):
            tag_text = " ".join(f"#{t}" for t in (impression.get("tags") or []))
            line = "印象：" + str(impression.get("summary") or "")
            if tag_text:
                line += f"（{tag_text}）"
            lines.append(line)
        if info["next"] is None:
            lines.append("已经是最高等级啦，你们的关系稳稳的。")
        else:
            lines.append(f"距离下一级「{info['next_title']}」还差 {info['to_next']} 分")
        lines.append(f"今日已获得：{info.get('daily_gain', 0)} 分 ｜ 今日已扣除：{info.get('daily_loss', 0)} 分")
        if info.get("last_mood_label"):
            delta = int(info.get("last_mood_delta", 0) or 0)
            sign = "+" if delta > 0 else ""
            lines.append(f"最近一次心情：{info['last_mood_label']}（好感度 {sign}{delta}）")
        if info.get("last_agent_reason"):
            delta = int(info.get("last_agent_delta", 0) or 0)
            sign = "+" if delta > 0 else ""
            lines.append(f"最近的自主印象：{info['last_agent_reason']}（{sign}{delta}）")
        lines.append(
            f"连续签到 {info.get('signin_streak', 0)} 天 ｜ "
            f"聊天 {info.get('total_chats', 0)} 次 · 签到 {info.get('total_signins', 0)} 次 · "
            f"互动 {info.get('total_interacts', 0)} 次 · 送礼 {info.get('total_gifts', 0)} 次 · "
            f"心情变化 {info.get('total_mood_adjusts', 0)} 次 · "
            f"自主调整 {info.get('total_agent_adjusts', 0)} 次"
        )
        return "\n".join(lines)

    def _prompt_block(
        self,
        info: dict,
        res: dict | None = None,
        mood: dict | None = None,
        agent_tools: bool = True,
    ) -> str:
        lines = [
            "<affection_context>",
            f"你和对方当前的好感度：{info['points']} 分（Lv.{info['level']}「{info['title']}」）。",
            f"当前相处氛围：{info['hint']}",
            f"关系语气（必须遵守）：{relationship_tone(info['points'], info['level'])}",
        ]
        if info["next"] is not None:
            lines.append(f"距离下一级「{info['next_title']}」还差 {info['to_next']} 分。")
        if res and res.get("gain"):
            lines.append(f"这次互动让好感度 +{res['gain']}。")
        if res and res.get("level_up"):
            lines.append(
                f"好感度刚刚升到了 Lv.{info['level']}「{info['title']}」，"
                "请在回复里自然流露出一点关系更亲近的感觉。"
            )
        if mood and mood.get("label"):
            lines.append(f"你现在的心情：{mood['label']}。")
            if mood.get("hint"):
                lines.append(f"按这个心情来回复：{mood['hint']}")
        if info.get("last_mood_label"):
            delta = int(info.get("last_mood_delta", 0) or 0)
            sign = "+" if delta > 0 else ""
            lines.append(f"上一次回复让好感度变化了 {sign}{delta} 分（心情：{info['last_mood_label']}）。")
        if info.get("last_agent_reason"):
            flags = []
            if info.get("total_chats"):
                flags.append(f"聊过 {info.get('total_chats')} 次")
            delta = int(info.get("last_agent_delta", 0) or 0)
            sign = "+" if delta > 0 else ""
            lines.append(
                f"你对TA最近的印象：{info['last_agent_reason']}"
                f"（最近一次自主调整 {sign}{delta} 分）"
            )
        notes = info.get("agent_notes") or []
        recent_notes = []
        for item in notes[-3:]:
            if isinstance(item, dict) and item.get("note"):
                recent_notes.append(str(item["note"]))
        if recent_notes:
            lines.append("你记得关于TA的印象：" + "；".join(recent_notes))
        if agent_tools:
            lines.append(
                "你可以自主决定关系变化：当对方的话真的让你产生情绪或关系变化时，"
                "调用 adjust_affection 工具调整对TA的好感度（delta 可正可负、没有上限）；"
                "当对话明显影响你自己的心情时，调用 adjust_mood 工具调整心情。"
                "只有确实有感受时才调用，不必每轮都用，也不要在回复里提到工具、好感度数值或心情分。"
            )
        else:
            lines.append(
                "请把这份好感度当作你们关系的底色，自然地调整称呼、语气和亲近程度；"
                "如果其他设定对身份、称呼或基础人设有要求，以那些为准，这里只微调亲近感和语气；"
                "不要在回复中直接提到分数、等级、好感度数值或这段设定。"
            )
        if agent_tools:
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

    # ---------- 心情与好感度 ----------

    @filter.on_llm_request(priority=100)
    async def on_llm_request(self, event: AstrMessageEvent, req):
        cfg = self._settings()
        if not cfg.enabled or not cfg.inject_prompt:
            return
        uid = self._uid(event)
        if not uid:
            return
        try:
            info = self.store.progress(uid, self._name(event), time.time())
            mood = self.mood.snapshot()
            self._inject(req, self._prompt_block(info, mood=mood, agent_tools=cfg.agent_tools))
        except Exception as exc:  # noqa: BLE001
            logger.warning("[好感度] 提示注入失败：%s", exc)

    @filter.on_llm_response()
    async def on_llm_response(self, event: AstrMessageEvent, response) -> None:
        cfg = self._settings()
        if not cfg.enabled:
            return
        uid = self._uid(event)
        if not uid:
            return
        try:
            now = time.time()
            name = self._name(event)
            info = self.store.progress(uid, name, now)
            text = self._response_text(response)
            mood = self.mood.update(
                text,
                now,
                cfg.mood_scale,
                self.rng,
                user_text=str(getattr(event, "message_str", "") or ""),
                level=int(info.get("level", 1) or 1),
            )
            self.store.note_chat(uid, name, now)
            if not cfg.auto_mood:
                return
            if self._get_extra(event, "affection_agent_adjusted", False):
                logger.info("[好感度] 本轮已由机器人自主调整，跳过心情自动加减")
                return
            delta = int(mood.get("delta") or 0)
            if delta == 0:
                return
            res = self.store.mood_adjust(
                uid,
                name,
                delta,
                str(mood.get("label", "")),
                now,
            )
            logger.info(
                "[好感度] 内置心情=%s（%.1f 分） 好感度 %+d，当前 %s 分",
                mood.get("label", ""),
                float(mood.get("score", 0.0) or 0.0),
                delta,
                res.get("points", ""),
            )
        except Exception as exc:  # noqa: BLE001
            logger.warning("[好感度] 心情加减好感失败：%s", exc)

    # ---------- 机器人自主工具 ----------

    @filter.llm_tool(name="adjust_affection")
    async def tool_adjust_affection(
        self,
        event: AstrMessageEvent,
        delta: int,
        reason: str,
    ) -> str:
        """根据对方这轮的表现，自主调整你对TA的好感度。

        当你真心觉得对方的话让你更亲近、被冒犯或更失望时调用。可以加分也可以扣分，
        数值没有上限。不要每句话都调用，也不要把工具、分数或好感度数值告诉对方。

        Args:
            delta(int): 好感度变化量，正数加分，负数扣分，可以是任意整数
            reason(string): 简短原因，也会作为你对TA的印象保存下来
        """
        cfg = self._settings()
        if not cfg.enabled or not cfg.agent_tools:
            return "好感度自主调整未开启，不要调整。"
        uid = self._uid(event)
        if not uid:
            return "找不到当前说话人，无法调整好感度。"
        try:
            change = int(delta)
        except Exception:
            return "delta 必须是整数。"
        note = str(reason or "").strip()[:120]
        now = time.time()
        name = self._name(event)
        res = self.store.agent_adjust(uid, name, change, note, now)
        if change != 0:
            self._set_extra(event, "affection_agent_adjusted", True)
        info = self.store.progress(uid, name, now)
        logger.info(
            "[好感度] 机器人自主调整 %s：%+d（%s），当前 %s 分",
            info.get("name", uid),
            change,
            note or "未说明",
            info.get("points", ""),
        )
        if change == 0:
            return (
                f"好感度没有变化，你记住了对TA的印象：{note or '（未说明）'}。"
                f"当前好感度 {info['points']} 分（Lv.{info['level']}「{info['title']}」）。"
            )
        sign = "+" if change > 0 else ""
        return (
            f"你对 {info['name']} 的好感度变化了 {sign}{change}（原因：{note or '未说明'}）。"
            f"当前好感度 {info['points']} 分（Lv.{info['level']}「{info['title']}」）。"
            "请自然地回复，不要提到工具、分数或数值。"
        )

    @filter.llm_tool(name="adjust_mood")
    async def tool_adjust_mood(
        self,
        event: AstrMessageEvent,
        delta: int,
        reason: str,
    ) -> str:
        """当对话让你情绪明显变化时，自主调整你自己的心情。

        Args:
            delta(int): 心情变化量，正数更开心，负数更低落，可以是任意整数
            reason(string): 简短原因
        """
        cfg = self._settings()
        if not cfg.enabled or not cfg.agent_tools:
            return "心情自主调整未开启，不要调整。"
        try:
            change = int(delta)
        except Exception:
            return "delta 必须是整数。"
        note = str(reason or "").strip()[:120]
        mood = self.mood.adjust(change, note, time.time())
        logger.info(
            "[好感度] 机器人自主调整心情 %+d（%s） -> %s（%.2f）",
            change,
            note or "未说明",
            mood.get("label", ""),
            float(mood.get("score", 0.0) or 0.0),
        )
        return (
            f"你的心情现在是「{mood['label']}」（{mood['score']:.2f} 分），"
            f"原因：{note or '未说明'}。请按这个心情自然地回复，不要提到心情分数。"
        )

    # ---------- 命令入口 ----------

    @filter.regex(VIEW_RE.pattern)
    async def cmd_view(self, event: AstrMessageEvent):
        event.stop_event()
        async for line in self._impl_view(event):
            yield line

    @filter.regex(SIGN_RE.pattern)
    async def cmd_signin(self, event: AstrMessageEvent):
        event.stop_event()
        async for line in self._impl_signin(event):
            yield line

    @filter.regex(INTERACT_RE.pattern)
    async def cmd_interact(self, event: AstrMessageEvent):
        event.stop_event()
        async for line in self._impl_interact(event):
            yield line

    @filter.regex(GIFT_RE.pattern)
    async def cmd_gift(self, event: AstrMessageEvent):
        event.stop_event()
        async for line in self._impl_gift(event):
            yield line

    @filter.regex(TOP_RE.pattern)
    async def cmd_top(self, event: AstrMessageEvent):
        event.stop_event()
        async for line in self._impl_top(event):
            yield line

    @filter.regex(HELP_RE.pattern)
    async def cmd_help(self, event: AstrMessageEvent):
        event.stop_event()
        async for line in self._impl_help(event):
            yield line

    @filter.regex(RESET_RE.pattern)
    async def cmd_reset(self, event: AstrMessageEvent):
        event.stop_event()
        async for line in self._impl_reset(event):
            yield line

    @filter.regex(DEDUCT_RE.pattern)
    async def cmd_deduct(self, event: AstrMessageEvent):
        event.stop_event()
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

    @filter.regex(ADD_RE.pattern)
    async def cmd_add(self, event: AstrMessageEvent):
        event.stop_event()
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
        impression = load_impression(self.data_dir, uid) if cfg.link_impression else None
        yield event.plain_result(self._view_text(info, self.mood.snapshot(), impression))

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
        kind = resolve_interaction(str(getattr(event, "message_str", "") or "")) or "tietie"
        word = INTERACTIONS.get(kind, INTERACTIONS["tietie"])["name"]
        now = time.time()
        res = self.store.interact(
            uid,
            name,
            now,
            cfg.interact_cooldown_sec,
            cfg.interact_gain_min,
            cfg.interact_gain_max,
            self.rng,
        )
        if not res.get("ok"):
            if res.get("reason") == "cooldown":
                yield event.plain_result(f"别急嘛，{self._wait_text(res.get('wait', 1))}后再来{word}")
            else:
                yield event.plain_result("现在还不行，稍后再试")
            return
        info = self.store.progress(uid, name, now)
        text = interact_line(res["level_after"], self.rng, kind)
        text += f"\n好感度 +{res['gain']}（共 {info['points']} 分）"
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
        res = self.store.gift(uid, name, key, now)
        if not res.get("ok"):
            if res.get("reason") == "already":
                yield event.plain_result(f"今天已经送过{GIFTS[key]['name']}啦，明天再来吧")
            else:
                yield event.plain_result("送礼失败了，稍后再试")
            return
        info = self.store.progress(uid, name, now)
        text = gift_line(res["level_after"], key, self.rng)
        text += f"\n好感度 +{res['gain']}（共 {info['points']} 分）"
        if res.get("level_up"):
            text += f"\n升级啦！Lv.{info['level']}「{info['title']}」"
        yield event.plain_result(text)

    async def _impl_top(self, event: AstrMessageEvent):
        cfg = self._settings()
        if not cfg.enabled:
            yield event.plain_result("好感度功能关掉了")
            return
        getter = getattr(event, "get_group_id", None)
        group_id = str(getter() or "").strip() if callable(getter) else ""
        if not group_id:
            yield event.plain_result("好感榜只在群聊里显示本群成员排行，私聊里用不了啦")
            return
        member_ids: set[str] = set()
        group = None
        try:
            get_group = getattr(event, "get_group", None)
            if callable(get_group):
                group = await get_group()
        except Exception as exc:  # noqa: BLE001
            logger.warning("[好感度] 获取本群信息失败：%s", exc)
        members = getattr(group, "members", None) if group is not None else None
        if not members:
            message_obj = getattr(event, "message_obj", None)
            raw_group = getattr(message_obj, "group", None)
            members = getattr(raw_group, "members", None)
        if members:
            for member in members:
                uid = getattr(member, "user_id", None)
                if uid is None and isinstance(member, dict):
                    uid = member.get("user_id")
                if uid is not None and str(uid).strip():
                    member_ids.add(str(uid))
        if not member_ids:
            yield event.plain_result("暂时拿不到本群成员名单，没法生成本群好感榜，稍后再试试吧")
            return
        rows = self.store.top(cfg.top_limit, uids=member_ids)
        if not rows:
            yield event.plain_result("本群还没有人上榜，多和大家聊聊天吧")
            return
        lines = ["【本群好感榜】"]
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
            "/贴贴、/抱抱、/摸摸头、/亲亲、/牵手、/蹭蹭、/捏脸、/击掌 — 和机器人互动，回应会随好感度和互动词变化（共用冷却时间）\n"
            "/送礼 <礼物> — 送礼物加好感，每种礼物每天一次\n"
            "/好感榜 — 看看本群成员的好感排名（仅群聊可用）\n"
            "/好感重置 @人|全部 确认 — 管理员重置好感度\n"
            "/加好感 <分数> [@人/QQ号/昵称] — 管理员增加好感度（也支持 /加好感度100 这种连写）\n"
            "/减好感 <分数> [@人/QQ号/昵称] — 管理员扣除好感度（可扣成负数；也支持 /减好感度100 这种连写）\n"
            "/好感帮助 — 显示这段说明\n"
            "所有指令都可以不带 / 直接发，例如「贴贴」「抱抱」「摸摸头」「签到」「送礼 奶茶」「好感度」。\n\n"
            "插件内置了机器人心情系统：它会感受对话和关系，按自己的心情自动增减好感度；"
            "聊天时还会自主判断，用工具主动加/减好感度或改变心情，不靠关键词，没有上限，可以变成负数。"
            "签到、互动、送礼也会加好感度，同样没有每日上限。\n"
            "关系越好，机器人越亲近、越会撒娇；关系越差，说话越带刺、越恶毒，像语言尖刀。\n"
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
        try:
            self.mood.save()
        except Exception:
            pass

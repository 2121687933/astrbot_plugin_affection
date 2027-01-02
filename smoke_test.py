"""冒烟测试：造一套 astrbot 桩，真导入插件跑逻辑，不需要装 AstrBot。"""

from __future__ import annotations

import asyncio
import importlib
import json
import random
import sqlite3
import sys
import tempfile
import time as _time
import types
from datetime import datetime, timedelta, timezone
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[union-attr]

HERE = Path(__file__).resolve().parent
PLUGIN_NAME = "astrbot_plugin_affection"

PASS = 0
FAIL = 0


def check(name: str, ok: bool, detail: str = "") -> None:
    global PASS, FAIL
    if ok:
        PASS += 1
        print(f"[OK] {name}")
    else:
        FAIL += 1
        print(f"[X ] {name} -> {detail}")


def build_stubs(tmp_root: Path):
    mods: dict[str, object] = {}

    pkg = types.ModuleType("astrbot")
    pkg.__path__ = []
    api = types.ModuleType("astrbot.api")
    api.__path__ = []
    core = types.ModuleType("astrbot.core")
    core.__path__ = []
    core_utils = types.ModuleType("astrbot.core.utils")
    core_utils.__path__ = []
    core_msg = types.ModuleType("astrbot.core.message")
    core_msg.__path__ = []
    core_agent = types.ModuleType("astrbot.core.agent")
    core_agent.__path__ = []

    logger_mod = types.ModuleType("astrbot.api.logger")
    logger_mod.info = lambda *a, **k: None
    logger_mod.warning = lambda *a, **k: None
    logger_mod.error = lambda *a, **k: None
    logger_mod.debug = lambda *a, **k: None
    logger_mod.logger = logger_mod

    comp_mod = types.ModuleType("astrbot.api.message_components")

    class Plain:
        type = "plain"

        def __init__(self, text=""):
            self.text = text

    class At:
        type = "at"

        def __init__(self, qq="", name=""):
            self.qq = qq
            self.name = name

    class Reply:
        type = "reply"

        def __init__(self, id="", sender_id="", sender_nickname=""):
            self.id = id
            self.sender_id = sender_id
            self.sender_nickname = sender_nickname
            self.chain = []
            self.message_str = ""

    comp_mod.Plain = Plain
    comp_mod.At = At
    comp_mod.Reply = Reply

    event_mod = types.ModuleType("astrbot.api.event")
    COMMANDS: list[str] = []
    LLM_FILTERS: list = []
    RESPONSE_FILTERS: list = []
    REGEX_FILTERS: list = []
    LLM_TOOLS: list[str] = []

    class Result:
        def __init__(self, chain):
            self.chain = list(chain or [])

    class AstrMessageEvent:
        def __init__(
            self,
            message_str="",
            umo="aiocqhttp:group:1000",
            components=None,
            admin=False,
            sender="1000",
            sender_name="",
            group_id="1000",
            group_members=None,
        ):
            self.message_str = message_str
            self.unified_msg_origin = umo
            self._admin = admin
            self._sender = sender
            self._sender_name = sender_name or sender
            self._group_id = str(group_id or "")
            self._group_members = (
                list(group_members) if group_members is not None else ["10001", "20002"]
            )
            self.message_obj = types.SimpleNamespace(message=list(components or []))
            self.sent_chains = []
            self.stopped = False
            self._extras: dict = {}

        def stop_event(self):
            self.stopped = True

        def get_group_id(self):
            return self._group_id

        async def get_group(self, group_id=None):
            gid = str(group_id or self._group_id or "")
            if not gid:
                return None
            return types.SimpleNamespace(
                group_id=gid,
                members=[types.SimpleNamespace(user_id=str(uid)) for uid in self._group_members],
            )

        def set_extra(self, key, value):
            self._extras[key] = value

        def get_extra(self, key, default=None):
            return self._extras.get(key, default)

        def is_admin(self):
            return self._admin

        def get_sender_id(self):
            return self._sender

        def get_sender_name(self):
            return self._sender_name

        def plain_result(self, text):
            return Result([Plain(text)])

        def chain_result(self, chain):
            return Result(chain)

        async def send(self, chain):
            self.sent_chains.append(chain)

    class _Filter:
        def command(self, name, *args, alias=None, **kwargs):
            def deco(func):
                COMMANDS.append(name)
                for item in alias or []:
                    COMMANDS.append(item)
                return func

            return deco

        def on_llm_request(self, priority=100):
            def deco(func):
                LLM_FILTERS.append(func)
                return func

            return deco

        def on_llm_response(self, priority=100):
            def deco(func):
                RESPONSE_FILTERS.append(func)
                return func

            return deco

        def regex(self, pattern, *args, **kwargs):
            def deco(func):
                REGEX_FILTERS.append((pattern, func))
                return func

            return deco

        def llm_tool(self, name=None, *args, **kwargs):
            def deco(func):
                LLM_TOOLS.append(name or getattr(func, "__name__", ""))
                return func

            return deco

    event_mod.AstrMessageEvent = AstrMessageEvent
    event_mod.filter = _Filter()

    star_mod = types.ModuleType("astrbot.api.star")
    REGISTERED: list = []

    class Star:
        def __init__(self, context=None):
            self.context = context

    class Context:
        def __init__(self):
            self.sent = []

        async def send_message(self, umo, chain):
            self.sent.append((umo, chain))

    class StarTools:
        @staticmethod
        def get_data_dir(name):
            target = tmp_root / "plugin_data" / name
            target.mkdir(parents=True, exist_ok=True)
            return str(target)

    def register(*args, **kwargs):
        def deco(cls):
            REGISTERED.append((args, kwargs, cls))
            return cls

        return deco

    star_mod.Star = Star
    star_mod.Context = Context
    star_mod.StarTools = StarTools
    star_mod.register = register

    path_mod = types.ModuleType("astrbot.core.utils.astrbot_path")
    path_mod.get_astrbot_data_path = lambda: str(tmp_root)

    agent_msg_mod = types.ModuleType("astrbot.core.agent.message")

    class TextPart:
        def __init__(self, text=""):
            self.text = text

    agent_msg_mod.TextPart = TextPart

    for name, mod in {
        "astrbot": pkg,
        "astrbot.api": api,
        "astrbot.api.logger": logger_mod,
        "astrbot.api.message_components": comp_mod,
        "astrbot.api.event": event_mod,
        "astrbot.api.star": star_mod,
        "astrbot.core": core,
        "astrbot.core.utils": core_utils,
        "astrbot.core.utils.astrbot_path": path_mod,
        "astrbot.core.message": core_msg,
        "astrbot.core.agent": core_agent,
        "astrbot.core.agent.message": agent_msg_mod,
    }.items():
        sys.modules[name] = mod
        mods[name] = mod

    setattr(pkg, "api", api)
    mods["COMMANDS"] = COMMANDS
    mods["LLM_FILTERS"] = LLM_FILTERS
    mods["RESPONSE_FILTERS"] = RESPONSE_FILTERS
    mods["REGEX_FILTERS"] = REGEX_FILTERS
    mods["LLM_TOOLS"] = LLM_TOOLS
    mods["REGISTERED"] = REGISTERED
    mods["AstrMessageEvent"] = AstrMessageEvent
    mods["Result"] = Result
    mods["Plain"] = Plain
    mods["At"] = At
    mods["Reply"] = Reply
    mods["TextPart"] = TextPart
    return mods


async def collect_text(gen) -> str:
    parts = []
    async for item in gen:
        for comp in getattr(item, "chain", []) or []:
            if getattr(comp, "type", "") == "plain":
                parts.append(str(getattr(comp, "text", "") or ""))
    return "".join(parts)


async def main_async() -> int:
    with tempfile.TemporaryDirectory() as td:
        mods = build_stubs(Path(td))
        sys.path.insert(0, str(HERE.parent))
        module = importlib.import_module(f"{PLUGIN_NAME}.main")

        # ---------- 注册 ----------
        registered = mods["REGISTERED"]
        check("register 被调用", len(registered) == 1, str(len(registered)))
        if registered:
            args, _kwargs, cls = registered[0]
            check("插件名正确", args[0] == PLUGIN_NAME, str(args[0]))
            check("版本号正确", args[3] == "1.9.1", str(args[3]))
            check("插件类名正确", cls.__name__ == "AffectionPlugin", cls.__name__)

        commands = set(mods["COMMANDS"])
        expected = {
            "好感度", "好感", "affection", "aff",
            "签到", "sign", "checkin", "qiandao",
            "贴贴", "贴", "tietie", "hug",
            "抱抱", "抱一下", "要抱抱",
            "摸摸头", "摸头", "rua",
            "亲亲", "亲一口", "mua",
            "牵手", "手牵手",
            "蹭蹭", "蹭一蹭",
            "捏脸", "捏捏脸",
            "击掌", "拍手",
            "送礼", "礼物", "gift", "songli",
            "好感榜", "affectiontop", "好感排行",
            "好感帮助", "affectionhelp", "好感说明",
            "好感重置", "affectionreset", "重置好感",
            "减好感", "扣好感", "减好感度", "affectionminus", "affminus",
            "加好感", "加好感度", "增加好感", "affectionplus", "affplus",
        }
        patterns = [item[0] for item in mods["REGEX_FILTERS"]]
        import re as _re

        check("不再依赖 / 命令过滤", commands == set(), str(commands))
        check("命令正则全部注册", len(patterns) == 11, str(len(patterns)))
        check(
            "命令和别名都被正则覆盖",
            all(any(_re.search(_re.escape(item), p) for p in patterns) for item in expected),
            str([item for item in expected if not any(_re.search(_re.escape(item), p) for p in patterns)]),
        )
        check("on_llm_request 过滤器注册", len(mods["LLM_FILTERS"]) == 1, str(len(mods["LLM_FILTERS"])))
        check("on_llm_response 过滤器注册", len(mods["RESPONSE_FILTERS"]) == 1, str(len(mods["RESPONSE_FILTERS"])))
        check(
            "机器人自主工具注册",
            set(mods["LLM_TOOLS"]) >= {"adjust_affection", "adjust_mood"},
            str(mods["LLM_TOOLS"]),
        )
        if len(patterns) >= 11:
            view_pattern = next((p for p in patterns if "好感度" in p), "")
            interact_pattern = next((p for p in patterns if "贴贴" in p), "")
            sign_pattern = next((p for p in patterns if "签到" in p), "")
            deduct_pattern = next((p for p in patterns if "减好感" in p and r"(\d+)" in p), "")
            add_pattern = next((p for p in patterns if "加好感" in p and r"(\d+)" in p), "")
            check("贴贴不带斜杠也能匹配", bool(_re.match(interact_pattern, "贴贴")))
            check("贴贴带斜杠也匹配", bool(_re.match(interact_pattern, "/贴贴")))
            check("普通句子不会误触贴贴", not bool(_re.match(interact_pattern, "今天想贴贴")))
            check(
                "新互动词都能匹配",
                all(bool(_re.match(interact_pattern, word)) for word in ("抱抱", "/摸摸头", "亲一口", "牵手", "蹭蹭", "捏脸", "击掌", "mua", "rua")),
            )
            check("普通句子不会误触抱抱", not bool(_re.match(interact_pattern, "今天想抱抱")))
            check("签到不带斜杠也能匹配", bool(_re.match(sign_pattern, "签到")))
            check("子串不会误触命令", not bool(_re.match(sign_pattern, "签到是什么")))
            check("好感度不带斜杠也能匹配", bool(_re.match(view_pattern, "好感度")) and bool(_re.match(view_pattern, "好感度 20002")))
            check("粘连正则能匹配减好感度100", bool(_re.match(deduct_pattern, "减好感度100 3885005166")))
            check("粘连正则不抢带空格命令", not bool(_re.match(deduct_pattern, "减好感 100 3885005166")))
            check("粘连正则能匹配加好感度100", bool(_re.match(add_pattern, "加好感度100 3885005166")))
            check("加好感正则不抢带空格命令", not bool(_re.match(add_pattern, "加好感 100 3885005166")))

        Context = mods["astrbot.api.star"].Context
        AstrMessageEvent = mods["AstrMessageEvent"]
        At = mods["At"]
        Reply = mods["Reply"]
        TextPart = mods["TextPart"]

        cfg = {
            "enabled": True,
            "auto_mood": True,
            "agent_tools": True,
            "mood_scale": 10,
            "signin_base": 2,
            "signin_streak_bonus_max": 4,
            "interact_cooldown_sec": 1800,
            "interact_gain_min": 1,
            "interact_gain_max": 1,
            "inject_prompt": True,
        }
        plugin = module.AffectionPlugin(Context(), dict(cfg))
        check("实例化成功", plugin is not None)
        check("数据目录存在", Path(plugin.data_dir).is_dir())
        check("初始存档为空", plugin.store.top(10) == [])

        # ---------- LLM 请求：只注入提示，不再自动加减 ----------
        ev = AstrMessageEvent(message_str="你好呀", sender="10001", sender_name="小鱼")
        req = types.SimpleNamespace(extra_user_content_parts=[])
        await plugin.on_llm_request(ev, req)
        check("普通聊天不再自动加好感", plugin.store.progress("10001")["points"] == 0, str(plugin.store.progress("10001")["points"]))
        check("注入了好感度上下文", len(req.extra_user_content_parts) == 1 and isinstance(req.extra_user_content_parts[0], TextPart))
        block = req.extra_user_content_parts[0].text if req.extra_user_content_parts else ""
        check("上下文包含等级和氛围", "Lv.1" in block and "陌生" in block and "</affection_context>" in block, block)
        check("上下文提示不要暴露分数", "不要" in block and "分数" in block)

        req2 = types.SimpleNamespace(extra_user_content_parts=[])
        await plugin.on_llm_request(ev, req2)
        check("重复聊天仍不加分但继续注入", plugin.store.progress("10001")["points"] == 0 and len(req2.extra_user_content_parts) == 1)

        plugin.config["inject_prompt"] = False
        req4 = types.SimpleNamespace(extra_user_content_parts=[])
        await plugin.on_llm_request(ev, req4)
        check("关闭注入后不再追加", req4.extra_user_content_parts == [])
        plugin.config["inject_prompt"] = True

        # ---------- 内置心情驱动自动加减 ----------
        fish_path = Path(plugin.data_dir).parent / "astrbot_plugin_fish_heart" / "state.json"
        check("不读取鱼的心存档", not fish_path.exists(), str(fish_path))
        check(
            "内置心情存档在插件自己目录",
            Path(plugin.mood.path).parent == Path(plugin.data_dir),
            str(plugin.mood.path),
        )

        resp = types.SimpleNamespace(result_chain=None, completion_text="今天好开心呀，太好了")
        ev_pos = AstrMessageEvent(message_str="嗨", sender="10003", sender_name="小美")
        plugin.mood.set_score(80)
        plugin.rng = random.Random(7)
        await plugin.on_llm_response(ev_pos, resp)
        pos_points = plugin.store.progress("10003")["points"]
        check("好心情自动加好感", pos_points > 0, str(pos_points))
        await plugin.on_llm_response(ev_pos, resp)
        check(
            "连续回复按心情继续加分（无冷却/无上限）",
            plugin.store.progress("10003")["points"] > pos_points,
            str(plugin.store.progress("10003")["points"]),
        )
        pos_points = plugin.store.progress("10003")["points"]
        req_pos = types.SimpleNamespace(extra_user_content_parts=[])
        await plugin.on_llm_request(ev_pos, req_pos)
        block_pos = req_pos.extra_user_content_parts[0].text if req_pos.extra_user_content_parts else ""
        check(
            "上下文带心情提示和上次变化",
            "你现在的心情" in block_pos and "按这个心情来回复" in block_pos and "上一次回复" in block_pos,
            block_pos,
        )
        before_off = plugin.store.progress("10003")["points"]
        plugin.config["auto_mood"] = False
        await plugin.on_llm_response(ev_pos, resp)
        check("关闭心情自动加减后好感不变", plugin.store.progress("10003")["points"] == before_off)
        check("关闭自动加减时心情仍会波动", Path(plugin.mood.path).is_file())
        plugin.config["auto_mood"] = True

        ev_neg = AstrMessageEvent(message_str="滚开，烦死了", sender="10004", sender_name="小坏")
        plugin.mood.set_score(-80)
        plugin.rng = random.Random(7)
        await plugin.on_llm_response(
            ev_neg,
            types.SimpleNamespace(result_chain=None, completion_text="哼，不想理你，讨厌"),
        )
        neg_points = plugin.store.progress("10004")["points"]
        check("坏心情自动扣好感并可成负数", neg_points < 0, str(neg_points))
        req_neg = types.SimpleNamespace(extra_user_content_parts=[])
        await plugin.on_llm_request(ev_neg, req_neg)
        check("关键词不再触发自动扣分", plugin.store.progress("10004")["points"] == neg_points)
        check("坏心情仍注入上下文", len(req_neg.extra_user_content_parts) == 1)
        check("心情状态已写盘", Path(plugin.mood.path).is_file(), str(plugin.mood.path))
        check(
            "心情变化记录在存档里",
            plugin.store.progress("10004")["last_mood_delta"] == neg_points
            and plugin.store.progress("10004")["total_mood_adjusts"] == 1,
            str(plugin.store.progress("10004")),
        )

        # ---------- 管理员减好感 ----------
        text = await collect_text(plugin.cmd_deduct(AstrMessageEvent(message_str="/减好感 3 81001", sender="80001", admin=False)))
        check("非管理员不能减好感", "只有管理员" in text, text)
        text = await collect_text(plugin.cmd_deduct(AstrMessageEvent(message_str="/减好感 abc", sender="80001", admin=True)))
        check("减好感分数校验", "正整数" in text, text)
        text = await collect_text(plugin.cmd_deduct(AstrMessageEvent(message_str="/减好感 3 81001", sender="80001", admin=True)))
        check("管理员可按 QQ 号减好感", "已扣除" in text and "Lv.-1" in text and "别扭" in text, text)
        text = await collect_text(plugin.cmd_deduct(AstrMessageEvent(message_str="/扣好感 100 81001", sender="80001", admin=True)))
        check("减好感可扣成负数并提示降级", "已扣除" in text and "Lv.-3" in text and "讨厌" in text and "下降到了" in text, text)
        ev_glued = AstrMessageEvent(message_str="/减好感度100 81002", sender="80001", admin=True)
        text = await collect_text(plugin.cmd_deduct_glued(ev_glued))
        check(
            "无空格减好感度100可用并停止事件",
            "已扣除" in text and "81002" in text and ev_glued.stopped
            and plugin.store.progress("81002")["points"] == -100,
            text,
        )
        text = await collect_text(plugin.cmd_deduct_glued(AstrMessageEvent(message_str="扣好感度50 81002", sender="80001", admin=True)))
        check("无空格扣好感度50也可用", "已扣除" in text and plugin.store.progress("81002")["points"] == -150, text)
        text = await collect_text(plugin.cmd_deduct_glued(AstrMessageEvent(message_str="/减好感 5 81002", sender="80001", admin=True)))
        check("带空格的命令不被粘连正则重复处理", text == "", text)
        text = await collect_text(plugin.cmd_add(AstrMessageEvent(message_str="/加好感 5 82001", sender="80001", admin=False)))
        check("非管理员不能加好感", "只有管理员" in text, text)
        text = await collect_text(plugin.cmd_add(AstrMessageEvent(message_str="/加好感 abc", sender="80001", admin=True)))
        check("加好感分数校验", "正整数" in text, text)
        text = await collect_text(plugin.cmd_add(AstrMessageEvent(message_str="/加好感 20 82001", sender="80001", admin=True)))
        check(
            "管理员可增加好感并提示升级",
            "已增加" in text and "面熟" in text and "提升到了" in text
            and plugin.store.progress("82001")["points"] == 20,
            text,
        )
        ev_glued_add = AstrMessageEvent(message_str="/加好感度100 82002", sender="80001", admin=True)
        text = await collect_text(plugin.cmd_add_glued(ev_glued_add))
        check(
            "无空格加好感度100可用并停止事件",
            "已增加" in text and ev_glued_add.stopped
            and plugin.store.progress("82002")["points"] == 100,
            text,
        )
        text = await collect_text(plugin.cmd_add_glued(AstrMessageEvent(message_str="增加好感50 82002", sender="80001", admin=True)))
        check("无空格增加好感50也可用", "已增加" in text and plugin.store.progress("82002")["points"] == 150, text)
        text = await collect_text(plugin.cmd_add_glued(AstrMessageEvent(message_str="/加好感 5 82002", sender="80001", admin=True)))
        check("带空格的加好感命令不被粘连正则重复处理", text == "", text)
        text = await collect_text(plugin.cmd_view(AstrMessageEvent(message_str="/好感度 81001", sender="81001")))
        check("负数在好感度页面正常显示", "Lv.-3" in text and "讨厌" in text and "-103 分" in text, text)
        text = await collect_text(plugin.cmd_help(AstrMessageEvent(message_str="/好感帮助", sender="10001")))
        check("帮助包含加减好感命令", "/减好感" in text and "/加好感" in text and "/好人卡" not in text, text)

        # ---------- 机器人自主工具 ----------
        ev_agent = AstrMessageEvent(message_str="谢谢你一直陪着我", sender="91001", sender_name="阿伴")
        text = await plugin.tool_adjust_affection(ev_agent, 25, "聊得很开心")
        check(
            "机器人可自主加好感且无上限",
            "好感度变化了 +25" in text and plugin.store.progress("91001")["points"] == 25,
            text,
        )
        check("自主调整会标记本轮事件", plugin._get_extra(ev_agent, "affection_agent_adjusted", False) is True)
        req_agent = types.SimpleNamespace(extra_user_content_parts=[])
        await plugin.on_llm_request(ev_agent, req_agent)
        block_agent = req_agent.extra_user_content_parts[0].text if req_agent.extra_user_content_parts else ""
        check(
            "上下文包含自主印象和工具指引",
            "你对TA最近的印象" in block_agent and "聊得很开心" in block_agent
            and "adjust_affection" in block_agent and "你记得关于TA的印象" in block_agent,
            block_agent,
        )
        points_before = plugin.store.progress("91001")["points"]
        plugin.rng = random.Random(11)
        await plugin.on_llm_response(ev_agent, types.SimpleNamespace(result_chain=None, completion_text="今天好开心呀，太好了"))
        check(
            "自主调整的同一轮跳过心情自动加减",
            plugin.store.progress("91001")["points"] == points_before,
            str(plugin.store.progress("91001")["points"]),
        )
        ev_agent2 = AstrMessageEvent(message_str="我再也不想和你说话了", sender="91001", sender_name="阿伴")
        text = await plugin.tool_adjust_affection(ev_agent2, -500, "很失望")
        check(
            "机器人可自主大额扣成负数",
            "好感度变化了 -500" in text and plugin.store.progress("91001")["points"] == -475,
            text,
        )
        text = await plugin.tool_adjust_affection(ev_agent2, 0, "先记一笔观察")
        check(
            "delta 为 0 时只保存印象",
            "好感度没有变化" in text and plugin.store.progress("91001")["points"] == -475
            and plugin.store.progress("91001")["last_agent_reason"] == "先记一笔观察",
            text,
        )
        plugin.mood.set_score(0)
        text = await plugin.tool_adjust_mood(ev_agent2, 50, "被夸得有点开心")
        mood_now = plugin.mood.snapshot()
        check(
            "机器人可自主调整心情",
            "开心" in text and mood_now["score"] == 50 and mood_now["reason"] == "被夸得有点开心",
            text,
        )
        plugin.config["agent_tools"] = False
        text = await plugin.tool_adjust_affection(ev_agent2, 10, "试试")
        check("关闭自主工具后不再调整", "未开启" in text, text)
        plugin.config["agent_tools"] = True

        plugin.config["enabled"] = False
        req6 = types.SimpleNamespace(extra_user_content_parts=[])
        await plugin.on_llm_request(ev, req6)
        check("插件关闭时不注入", req6.extra_user_content_parts == [])
        plugin.config["enabled"] = True

        # ---------- 查看 ----------
        text = await collect_text(plugin.cmd_view(AstrMessageEvent(message_str="/好感度", sender="10001", sender_name="小鱼")))
        check("查看自己显示分数和头衔", "小鱼" in text and "Lv.1" in text and "0 分" in text and "进度" not in text, text)
        check("查看自己显示进度条和今日", "▱" in text and "今日已获得" in text and "连续签到" in text, text)

        impression_dir = Path(plugin.data_dir).parent / "astrbot_plugin_impression"
        impression_dir.mkdir(parents=True, exist_ok=True)
        (impression_dir / "impressions.json").write_text(
            json.dumps(
                {
                    "version": 1,
                    "users": {
                        "10001": {
                            "name": "小鱼",
                            "summary": "喜欢猫，说话温柔",
                            "tags": ["猫", "温柔"],
                            "updated_at": 100,
                        }
                    },
                },
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )
        text = await collect_text(
            plugin.cmd_view(AstrMessageEvent(message_str="好感度", sender="10001", sender_name="小鱼"))
        )
        check("好感度面板联动展示印象", "印象：喜欢猫，说话温柔（#猫 #温柔）" in text, text)
        plugin.config["link_impression"] = False
        text = await collect_text(
            plugin.cmd_view(AstrMessageEvent(message_str="好感度", sender="10001", sender_name="小鱼"))
        )
        check("关闭印象联动后不展示", "印象：喜欢猫" not in text, text)
        plugin.config["link_impression"] = True

        text = await collect_text(plugin.cmd_view(AstrMessageEvent(message_str="/好感度 小美", sender="10002", sender_name="阿明")))
        check("按昵称查找已存档用户", "小美" in text and f"{pos_points} 分" in text, text)

        text = await collect_text(
            plugin.cmd_view(AstrMessageEvent(message_str="好感度", sender="10002", sender_name="阿明", components=[At("20002", "阿明")]))
        )
        check("@ 指定目标", "阿明" in text and "0 分" in text, text)

        text = await collect_text(
            plugin.cmd_view(AstrMessageEvent(message_str="好感度", sender="10002", sender_name="阿明", components=[Reply(sender_id="10003", sender_nickname="小美")]))
        )
        check("回复消息可查看对方", "小美" in text and f"{pos_points} 分" in text, text)

        text = await collect_text(plugin.cmd_view(AstrMessageEvent(message_str="/好感度 20002", sender="10002")))
        check("按 QQ 号查看", "20002" in text and "0 分" in text, text)

        text = await collect_text(plugin.cmd_view(AstrMessageEvent(message_str="/aff 我", sender="10001", sender_name="小鱼")))
        check("英文别名可用", "0 分" in text, text)

        text = await collect_text(plugin.cmd_view(AstrMessageEvent(message_str="/好感度 不存在的人", sender="10001")))
        check("找不到目标有提示", "没有找到" in text, text)

        # ---------- 签到 ----------
        text = await collect_text(plugin.cmd_signin(AstrMessageEvent(message_str="/签到", sender="10001", sender_name="小鱼")))
        check("签到成功并加分", "签到成功" in text and "好感度 +2" in text and "连续签到 1 天" in text and "2 分" in text, text)
        text = await collect_text(plugin.cmd_signin(AstrMessageEvent(message_str="/checkin", sender="10001", sender_name="小鱼")))
        check("重复签到被拦住", "已经签到过了" in text, text)

        # ---------- 贴贴 ----------
        before = plugin.store.progress("10001")["points"]
        text = await collect_text(plugin.cmd_interact(AstrMessageEvent(message_str="/贴贴", sender="10001", sender_name="小鱼")))
        after = plugin.store.progress("10001")["points"]
        check("贴贴成功加分", after == before + 1 and "好感度 +1" in text, text)
        text = await collect_text(plugin.cmd_interact(AstrMessageEvent(message_str="/贴贴", sender="10001", sender_name="小鱼")))
        check("贴贴冷却提示", "再来贴贴" in text and "别急" in text, text)
        text = await collect_text(plugin.cmd_interact(AstrMessageEvent(message_str="/抱抱", sender="10003", sender_name="阿抱")))
        check("抱抱成功并按互动词回应", "好感度 +1" in text and "贴贴" not in text and "再来" not in text, text)
        text = await collect_text(plugin.cmd_interact(AstrMessageEvent(message_str="摸摸头", sender="10003", sender_name="阿抱")))
        check("互动共用冷却且提示对应互动词", "再来摸摸头" in text and "别急" in text, text)

        # ---------- 送礼 ----------
        text = await collect_text(plugin.cmd_gift(AstrMessageEvent(message_str="/送礼 奶茶", sender="10001", sender_name="小鱼")))
        check("送礼成功", "好感度 +3" in text and "奶茶" in text, text)
        text = await collect_text(plugin.cmd_gift(AstrMessageEvent(message_str="/送礼 奶茶", sender="10001", sender_name="小鱼")))
        check("同种礼物当天限一次", "已经送过奶茶" in text, text)
        text = await collect_text(plugin.cmd_gift(AstrMessageEvent(message_str="/送礼", sender="10001", sender_name="小鱼")))
        check("不带参数列出礼物", "一束花" in text and "手写信" in text and "/送礼 奶茶" in text, text)
        text = await collect_text(plugin.cmd_gift(AstrMessageEvent(message_str="/送礼 大白菜", sender="10001", sender_name="小鱼")))
        check("未知礼物有提示", "没有「大白菜」" in text, text)

        # ---------- 排行榜与帮助 ----------
        text = await collect_text(plugin.cmd_gift(AstrMessageEvent(message_str="/礼物 手写信", sender="20002", sender_name="阿明")))
        check("给第二个人送礼建档", plugin.store.progress("20002")["points"] == 5, text)
        plugin.store.adjust("30002", "局外人", 9999, _time.time())
        text = await collect_text(
            plugin.cmd_top(
                AstrMessageEvent(
                    message_str="/好感榜",
                    sender="10001",
                    group_id="1000",
                    group_members=["10001", "20002"],
                )
            )
        )
        check("排行榜只包含本群成员", "小鱼" in text and "阿明" in text and "局外人" not in text and "本群好感榜" in text, text)
        check("排行榜按分数排序", text.find("小鱼") < text.find("阿明"), text)
        text = await collect_text(
            plugin.cmd_top(AstrMessageEvent(message_str="/好感榜", sender="10001", group_id=""))
        )
        check("私聊不能使用本群好感榜", "群聊" in text and "好感榜" in text, text)
        text = await collect_text(
            plugin.cmd_top(
                AstrMessageEvent(
                    message_str="/好感榜",
                    sender="10001",
                    group_id="1000",
                    group_members=[],
                )
            )
        )
        check("拿不到群成员名单时给出提示", "成员名单" in text, text)
        text = await collect_text(plugin.cmd_help(AstrMessageEvent(message_str="/好感帮助", sender="10001")))
        check("帮助包含命令和礼物", "/签到" in text and "/送礼" in text and "/抱抱" in text and "/摸摸头" in text and "🎁" not in text and "一束花" in text, text)

        # ---------- 重置 ----------
        text = await collect_text(plugin.cmd_reset(AstrMessageEvent(message_str="/好感重置", sender="10001", admin=False, components=[At("20002", "阿明")])))
        check("非管理员不能重置", "只有管理员" in text, text)
        text = await collect_text(plugin.cmd_reset(AstrMessageEvent(message_str="好感重置", sender="90001", admin=True, components=[At("20002", "阿明")])))
        check("管理员重置指定用户", "已重置" in text and "阿明" in text and plugin.store.get("20002") is None, text)
        text = await collect_text(plugin.cmd_reset(AstrMessageEvent(message_str="/好感重置 20002", sender="90001", admin=True)))
        check("重置不存在的记录", "没有找到" in text, text)
        text = await collect_text(plugin.cmd_reset(AstrMessageEvent(message_str="/好感重置 全部", sender="90001", admin=True)))
        check("清空全部需要确认", "需要确认" in text and len(plugin.store.top(10)) > 0, text)
        text = await collect_text(plugin.cmd_reset(AstrMessageEvent(message_str="/好感重置 全部 确认", sender="90001", admin=True)))
        check("确认后清空全部", "已清空全部" in text and plugin.store.top(10) == [], text)

        # ---------- 关闭开关 ----------
        plugin.config["enabled"] = False
        text = await collect_text(plugin.cmd_view(AstrMessageEvent(message_str="/好感度", sender="10001")))
        check("关闭后命令提示已关闭", "关掉了" in text, text)
        plugin.config["enabled"] = True

        # ---------- 升级提示 ----------
        cfg2 = {
            "signin_base": 20,
            "signin_streak_bonus_max": 0,
        }
        plugin2 = module.AffectionPlugin(Context(), dict(cfg2))
        ev_up = AstrMessageEvent(message_str="嗨", sender="30003", sender_name="小升")
        await collect_text(plugin2.cmd_signin(ev_up))
        r2 = types.SimpleNamespace(extra_user_content_parts=[])
        await plugin2.on_llm_request(ev_up, r2)
        block2 = r2.extra_user_content_parts[0].text if r2.extra_user_content_parts else ""
        check("升级后上下文显示新等级", "Lv.2" in block2 and "面熟" in block2, block2)

        # ---------- 配置容错与保存 ----------
        plugin3 = module.AffectionPlugin(Context(), {"enabled": "yes", "mood_scale": "abc"})
        s = plugin3._settings()
        check("配置容错", s.enabled is True and s.mood_scale == 10 and s.agent_tools is True, str(s))
        await plugin.terminate()
        check("存档文件已写入", Path(plugin.store.path).is_file())
        check("心情文件已写入", Path(plugin.mood.path).is_file())

        # ---------- 首次安装：从本地历史聊天初始化好感度 ----------
        db_path = Path(td) / "data_v4.db"
        con = sqlite3.connect(str(db_path))
        con.execute(
            "CREATE TABLE platform_message_history ("
            "created_at TEXT, sender_id TEXT, sender_name TEXT, content TEXT)"
        )
        recent = (datetime.now(timezone.utc) - timedelta(days=1)).strftime("%Y-%m-%d %H:%M:%S")
        old = (datetime.now(timezone.utc) - timedelta(days=30)).strftime("%Y-%m-%d %H:%M:%S")
        rows = [
            (recent, "18888", "小鱼历史", json.dumps([{"type": "text", "data": {"text": "[2026-12-21 周二 18:10:03] 小鱼历史(ID:18888): 今天好开心呀，谢谢你！"}}], ensure_ascii=False)),
            (recent, "18888", "小鱼历史", json.dumps([{"type": "text", "data": {"text": "[2026-12-21 周二 18:11:03] 小鱼历史(ID:18888): 和你聊天真开心好耶"}}], ensure_ascii=False)),
            (recent, "18888", "小鱼历史", json.dumps([{"type": "text", "data": {"text": "[2026-12-21 周二 18:12:03] 小鱼历史(ID:18888): /签到"}}], ensure_ascii=False)),
            (recent, "3646632824", "AstrBot", json.dumps([{"type": "text", "data": {"text": "[2026-12-21 周二 18:12:30] AstrBot(ID:3646632824): 你好呀"}}], ensure_ascii=False)),
            (old, "17777", "很久以前", json.dumps([{"type": "text", "data": {"text": "[2026-11-20 周四 18:12:03] 很久以前(ID:17777): 今天好开心好耶"}}], ensure_ascii=False)),
        ]
        con.executemany("INSERT INTO platform_message_history VALUES (?,?,?,?)", rows)
        con.commit()
        con.close()

        for fname in ("affection.json", "mood.json", "history_import.json"):
            try:
                (Path(plugin.data_dir) / fname).unlink()
            except FileNotFoundError:
                pass
        plugin4 = module.AffectionPlugin(Context(), dict(cfg))
        hist = getattr(plugin4, "history_import", {})
        check("首次安装执行历史导入", hist.get("status") == "imported" and hist.get("users", 0) == 1, str(hist))
        seeded = plugin4.store.progress("18888", now=_time.time())
        check("历史导入写入正面好感度", seeded["points"] > 0, str(seeded))
        check("历史导入跳过机器人、命令和过期消息", plugin4.store.get("3646632824") is None and plugin4.store.get("17777") is None, str(plugin4.store.top(10)))
        ev_hist = AstrMessageEvent(message_str="你好", sender="18888", sender_name="小鱼历史")
        req_hist = types.SimpleNamespace(extra_user_content_parts=[])
        await plugin4.on_llm_request(ev_hist, req_hist)
        block_hist = req_hist.extra_user_content_parts[0].text if req_hist.extra_user_content_parts else ""
        check("历史导入后上下文只有当前数据", len(req_hist.extra_user_content_parts) == 1 and "今天好开心呀" not in block_hist, block_hist)
        plugin5 = module.AffectionPlugin(Context(), dict(cfg))
        hist5 = getattr(plugin5, "history_import", {})
        check("历史导入只执行一次", hist5.get("skipped") == "already_imported" and plugin5.store.progress("18888")["points"] == seeded["points"], str(hist5))

        print()
        print(f"结果：{PASS} 通过，{FAIL} 失败")
        return 0 if FAIL == 0 else 1


def main() -> int:
    return asyncio.run(main_async())


if __name__ == "__main__":
    raise SystemExit(main())

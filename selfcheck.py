"""好感度插件离线自检：不依赖 AstrBot。"""

from __future__ import annotations

import json
import random
import sqlite3
import sys
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

from affection.cards import (  # noqa: E402
    GIFTS,
    INTERACTIONS,
    INTERACT_ORDER,
    gift_line,
    interact_line,
    level_info,
    progress_bar,
    relationship_tone,
    resolve_gift,
    resolve_interaction,
)
from affection.history import (  # noqa: E402
    analyze_history,
    compute_points,
    extract_message_text,
    import_history,
)
from affection.impression import load_impression  # noqa: E402
from affection.mood import (  # noqa: E402
    MoodEngine,
    mood_delta,
    mood_label,
    tone_score,
)
from affection.store import AffectionStore  # noqa: E402

PASS = 0
FAIL = 0


def check(name: str, cond: bool, detail: str = "") -> None:
    global PASS, FAIL
    if cond:
        PASS += 1
        print(f"  OK  {name}")
    else:
        FAIL += 1
        print(f"  FAIL {name}" + (f" — {detail}" if detail else ""))


def fresh(tmp: Path, name: str = "affection.json") -> AffectionStore:
    return AffectionStore(tmp / name)


def main() -> int:
    NOW = 1_800_000_000.0
    DAY = 86400.0

    # ---------- 等级 ----------
    a = level_info(0)
    check("0 分是 Lv.1 陌生", a["level"] == 1 and a["title"] == "陌生" and a["next"] == 15)
    check("0 分进度为 0", a["progress"] == 0 and a["to_next"] == 15)
    check("14 分仍是 Lv.1", level_info(14)["level"] == 1)
    b = level_info(15)
    check("15 分升到 Lv.2 面熟", b["level"] == 2 and b["title"] == "面熟")
    check("15 分进度归零", b["progress"] == 0 and b["to_next"] == 25)
    lv9 = level_info(650)
    check("650 分是 Lv.9 命中注定，下一级此生唯一", lv9["level"] == 9 and lv9["title"] == "命中注定" and lv9["next"] == 900 and lv9["next_title"] == "此生唯一", str(lv9))
    lv10 = level_info(900)
    check("900 分升到 Lv.10 此生唯一", lv10["level"] == 10 and lv10["title"] == "此生唯一" and lv10["next"] == 1250, str(lv10))
    lv11 = level_info(1250)
    check("1250 分升到 Lv.11 灵魂伴侣", lv11["level"] == 11 and lv11["title"] == "灵魂伴侣" and lv11["next"] == 1700, str(lv11))
    top = level_info(1700)
    check("1700 分是最高级永恒羁绊", top["level"] == 12 and top["title"] == "永恒羁绊" and top["next"] is None, str(top))
    check("最高级进度为 100%", top["progress"] == 1.0 and top["to_next"] == 0)
    neg1 = level_info(-5)
    check(
        "负分 -5 是 Lv.-1 别扭，下一级 陌生",
        neg1["level"] == -1 and neg1["title"] == "别扭" and neg1["next"] == 0 and neg1["next_title"] == "陌生" and neg1["to_next"] == 5,
        str(neg1),
    )
    check("负分 -15 仍是别扭", level_info(-15)["level"] == -1 and level_info(-15)["title"] == "别扭")
    neg2 = level_info(-20)
    check("负分 -20 降到 Lv.-2 冷淡", neg2["level"] == -2 and neg2["title"] == "冷淡", str(neg2))
    neg3 = level_info(-150)
    check("负分 -150 是 Lv.-3 讨厌", neg3["level"] == -3 and neg3["title"] == "讨厌", str(neg3))
    neg4 = level_info(-151)
    check("负分 -151 是 Lv.-4 仇视", neg4["level"] == -4 and neg4["title"] == "仇视", str(neg4))
    neg5 = level_info(-800)
    check("负分 -800 降到 Lv.-5 憎恨", neg5["level"] == -5 and neg5["title"] == "憎恨" and neg5["next"] == -400, str(neg5))
    check("负分 -500 是 Lv.-5 憎恨", level_info(-500)["level"] == -5 and level_info(-500)["title"] == "憎恨")
    check("负分 -801 是 Lv.-6 不共戴天", level_info(-801)["level"] == -6 and level_info(-801)["title"] == "不共戴天")
    neg6 = level_info(-1600)
    check("负分 -1600 降到 Lv.-6 不共戴天", neg6["level"] == -6 and neg6["title"] == "不共戴天" and neg6["next"] == -800, str(neg6))
    check("低于最低门槛仍是 Lv.-6", level_info(-99999)["level"] == -6 and level_info(-99999)["next"] == -800)
    check("超出范围仍是最高级", level_info(99999)["level"] == 12)

    # ---------- 按关系调整语气 ----------
    tone_high = relationship_tone(700, 9)
    tone_mid = relationship_tone(100, 4)
    tone_neg1 = relationship_tone(-1, level_info(-1)["level"])
    tone_neg3 = relationship_tone(-100, level_info(-100)["level"])
    tone_neg4 = relationship_tone(-200, level_info(-200)["level"])
    tone_neg5 = relationship_tone(-500, level_info(-500)["level"])
    tone_neg6 = relationship_tone(-1700, level_info(-1700)["level"])
    check("关系好会提示撒娇亲近", "撒娇" in tone_high and "亲近" in tone_high, tone_high)
    check("关系普通不会撒娇", "不要撒娇" in tone_mid or "克制" in tone_mid, tone_mid)
    check("关系差会提示说话带刺", "恶毒" in tone_neg1 or "带刺" in tone_neg1, tone_neg1)
    check("关系越差提示越恶毒", "恶毒" in tone_neg3 and "恶毒" in tone_neg4 and "仇视" in tone_neg4, tone_neg4)
    check("新增低档语气更重", "憎恨" in tone_neg5 and "不共戴天" in tone_neg6 and "恶毒" in tone_neg6, tone_neg6)

    # ---------- 进度条与礼物 ----------
    bar0 = progress_bar(0, 10)
    bar1 = progress_bar(1, 10)
    barh = progress_bar(0.5, 10)
    check("空进度条", bar0 == "▱" * 10, bar0)
    check("满进度条", bar1 == "▰" * 10, bar1)
    check("半进度条", barh == "▰" * 5 + "▱" * 5, barh)
    check("进度条钳制越界", progress_bar(-1) == "▱" * 10 and progress_bar(2) == "▰" * 10)

    check("礼物别名：奶茶", resolve_gift("奶茶") == "milktea")
    check("礼物别名：花束", resolve_gift("花束") == "flower")
    check("礼物全名：小蛋糕", resolve_gift("小蛋糕") == "cake")
    check("礼物缩写：信", resolve_gift("信") == "letter")
    check("未知礼物返回 None", resolve_gift("大白菜") is None)
    check("空礼物返回 None", resolve_gift("") is None)
    check("礼物都在表里", all(resolve_gift(GIFTS[k]["name"]) == k for k in GIFTS))
    check("贴贴台词非空", bool(interact_line(1)) and bool(interact_line(9)))
    neg_line = interact_line(-1)
    check("负分贴贴台词偏冷淡", "不想理你" in neg_line or "离我远一点" in neg_line or "没这么好哄" in neg_line)
    check("互动词种类齐全", len(INTERACT_ORDER) == 8 and len(INTERACTIONS) == 8)
    check(
        "互动词解析",
        resolve_interaction("/贴贴") == "tietie"
        and resolve_interaction("抱抱") == "baobao"
        and resolve_interaction("/摸摸头") == "momo"
        and resolve_interaction("亲一口") == "qinqin"
        and resolve_interaction("牵手") == "qianshou"
        and resolve_interaction("蹭一蹭") == "cengceng"
        and resolve_interaction("捏捏脸") == "nie"
        and resolve_interaction("击掌") == "jizhang"
        and resolve_interaction("/MUA") == "qinqin",
        str({w: resolve_interaction(w) for w in ("抱抱", "摸摸头", "亲一口", "牵手", "蹭一蹭", "捏捏脸", "击掌", "MUA")}),
    )
    check("未知互动词返回 None", resolve_interaction("今天想抱抱") is None and resolve_interaction("抱") is None)
    for kind in INTERACT_ORDER:
        pools = INTERACTIONS[kind]["lines"]
        check(f"{kind} 五档台词齐备", all(len(pools[b]) >= 3 for b in ("negative", "low", "friend", "close", "intimate")))
        check(f"{kind} 五档台词不重复", len(set().union(*pools.values())) == sum(len(p) for p in pools.values()))
        check(f"{kind} 按档位回应不同", len({interact_line(lv, kind=kind) for lv in (-1, 1, 3, 5, 8)}) == 5)
    check("礼物台词带名字", "奶茶" in gift_line(5, "milktea"))
    check("负分礼物台词带名字", "奶茶" in gift_line(-1, "milktea"))

    # ---------- 内置心情模块 ----------
    check("tone_score 正面语气为正", tone_score("今天好开心呀，谢谢你") > 0)
    check("tone_score 负面语气为负", tone_score("哼，不想理你，走开") < 0)
    check("tone_score 平淡语气为 0", tone_score("好的，我知道了") == 0)
    lb_high = mood_label(80)
    lb_low = mood_label(-80)
    check("mood_label 高分为超级开心", lb_high[0] == "超级开心" and lb_high[1] == "elated", str(lb_high))
    check("mood_label 低分为生闷气", lb_low[0] == "生闷气" and lb_low[1] == "gloomy", str(lb_low))
    check("mood_delta 四舍五入且无上下限", mood_delta(28, 10) == 3 and mood_delta(-28, 10) == -3 and mood_delta(1, 10) == 0)
    check("mood_delta 极端值不截断", mood_delta(5000, 10) == 500 and mood_delta(-5000, 10) == -500)
    with tempfile.TemporaryDirectory() as td_mood:
        tmp_mood = Path(td_mood)
        me = MoodEngine(tmp_mood / "mood.json")
        snap0 = me.snapshot()
        check("初始心情为平静且分数为 0", snap0["score"] == 0 and snap0["label"] == "平静" and snap0["delta"] == 0, str(snap0))
        mpos = me.update("今天好开心呀，太好了", NOW, 10, random.Random(1))
        check("好回复让内置心情变好", mpos["score"] > 0 and mpos["tone"] > 0, str(mpos))
        me.set_score(80, NOW + 1)
        high = me.update("嘿嘿，好耶", NOW + 1, 10, random.Random(1))
        check("高心情自动加好感", high["delta"] > 0 and high["score"] > 0, str(high))
        me.set_score(-80, NOW + 2)
        low = me.update("哼，讨厌，不想理你", NOW + 2, 10, random.Random(1))
        check("低心情自动扣好感", low["delta"] < 0 and low["score"] < 0, str(low))
        big = me.set_score(100000, NOW + 3)
        check("心情分不封顶", big["score"] == 100000, str(big))
        me2 = MoodEngine(tmp_mood / "mood.json")
        check("心情存档重载保留分数", me2.snapshot()["score"] == 100000, str(me2.snapshot()))
        me2.set_score(60, NOW + 4)
        me2b = MoodEngine(tmp_mood / "mood.json")
        check("心情可持久化重载", me2b.snapshot()["label"] == "开心", str(me2b.snapshot()))

    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)

        # ---------- 聊天加好感 ----------
        st = fresh(tmp, "chat.json")
        r1 = st.chat("10001", "小鱼", NOW, 300, 1, 1)
        check("首次聊天 +2（基础+首聊）", r1["gain"] == 2 and r1["first_today"] and r1["points"] == 2, str(r1))
        r2 = st.chat("10001", "小鱼", NOW + 10, 300, 1, 1)
        check("冷却内不再加分", r2["gain"] == 0 and r2["points"] == 2, str(r2))
        check("冷却内仍累计聊天次数", st.progress("10001")["total_chats"] == 2)
        r3 = st.chat("10001", "小鱼", NOW + 301, 300, 1, 1)
        check("冷却后同一天只加基础分", r3["gain"] == 1 and r3["points"] == 3 and not r3["first_today"], str(r3))
        r4 = st.chat("10001", "小鱼", NOW + DAY + 10, 300, 1, 1)
        check("第二天首次聊天又有加成", r4["gain"] == 2 and r4["first_today"], str(r4))
        p = st.progress("10001", now=NOW + DAY + 20)
        check("每日获取量按新的一天重置", p["daily_gain"] == 2, str(p["daily_gain"]))
        st.save()
        st2 = AffectionStore(tmp / "chat.json")
        check("存档重载保留分数和名字", st2.progress("10001")["points"] == 5 and st2.progress("10001")["name"] == "小鱼")

        # ---------- 不再有每日上限 ----------
        cap = fresh(tmp, "cap.json")
        c1 = cap.chat("20001", "阿甲", NOW, 0, 100, 0)
        c2 = cap.chat("20001", "阿甲", NOW + 1, 0, 100, 0)
        check("聊天加分没有每日上限", c1["gain"] == 100 and c2["gain"] == 100 and c2["points"] == 200, str(c2))

        # ---------- 签到 ----------
        sg = fresh(tmp, "sign.json")
        s1 = sg.signin("30001", "小咪", NOW, 2, 4)
        check("首日签到 +2，连签 1 天", s1["ok"] and s1["gain"] == 2 and s1["streak"] == 1 and s1["bonus"] == 0, str(s1))
        s2 = sg.signin("30001", "小咪", NOW + 60, 2, 4)
        check("同一天不能重复签到", not s2["ok"] and s2["reason"] == "already")
        s3 = sg.signin("30001", "小咪", NOW + DAY, 2, 4)
        check("连签第 2 天 +3", s3["gain"] == 3 and s3["streak"] == 2 and s3["bonus"] == 1, str(s3))
        s4 = sg.signin("30001", "小咪", NOW + 3 * DAY, 2, 4)
        check("断签后重新计算连签", s4["streak"] == 1 and s4["bonus"] == 0, str(s4))
        s5 = sg.signin("30002", "小豆", NOW, 2, 4)
        s6 = sg.signin("30002", "小豆", NOW + DAY, 2, 4)
        s7 = sg.signin("30002", "小豆", NOW + 2 * DAY, 2, 4)
        s8 = sg.signin("30002", "小豆", NOW + 3 * DAY, 2, 4)
        s9 = sg.signin("30002", "小豆", NOW + 4 * DAY, 2, 4)
        s10 = sg.signin("30002", "小豆", NOW + 5 * DAY, 2, 4)
        s11 = sg.signin("30002", "小豆", NOW + 6 * DAY, 2, 4)
        check("连签加成有上限", s11["streak"] == 7 and s11["bonus"] == 4 and s11["gain"] == 6, str(s11))

        # ---------- 贴贴 ----------
        it = fresh(tmp, "interact.json")
        i1 = it.interact("40001", "阿贴", NOW, 1800, 1, 1)
        check("贴贴成功加分", i1["ok"] and i1["gain"] == 1 and i1["points"] == 1, str(i1))
        i2 = it.interact("40001", "阿贴", NOW + 30, 1800, 1, 1)
        check("贴贴冷却中", not i2["ok"] and i2["reason"] == "cooldown" and i2["wait"] > 0, str(i2))
        i3 = it.interact("40001", "阿贴", NOW + 1801, 1800, 1, 1)
        check("冷却结束后可再贴", i3["ok"] and i3["gain"] == 1 and i3["points"] == 2, str(i3))

        # ---------- 送礼 ----------
        gf = fresh(tmp, "gift.json")
        g1 = gf.gift("50001", "阿礼", "milktea", NOW)
        check("送礼成功 +3", g1["ok"] and g1["gain"] == 3 and g1["points"] == 3, str(g1))
        g2 = gf.gift("50001", "阿礼", "milktea", NOW + 1)
        check("同种礼物当天只能送一次", not g2["ok"] and g2["reason"] == "already", str(g2))
        g3 = gf.gift("50001", "阿礼", "cake", NOW + 1)
        check("不同礼物当天可分别送", g3["ok"] and g3["gain"] == 4, str(g3))
        g4 = gf.gift("50001", "阿礼", "unknown", NOW + 1)
        check("未知礼物被拒绝", not g4["ok"] and g4["reason"] == "unknown_gift")
        g5 = gf.gift("50001", "阿礼", "milktea", NOW + DAY)
        check("第二天可再送同种礼物", g5["ok"] and g5["gain"] == 3, str(g5))

        # ---------- 升级与排行榜 ----------
        lv = fresh(tmp, "level.json")
        lv.chat("60001", "小升", NOW, 0, 14, 0)
        r = lv.chat("60001", "小升", NOW + 1, 0, 1, 0)
        check("跨过门槛会报告升级", r["level_up"] and r["level_before"] == 1 and r["level_after"] == 2, str(r))
        rp = fresh(tmp, "top.json")
        rp.chat("70001", "甲", NOW, 0, 10, 0)
        rp.chat("70002", "乙", NOW, 0, 30, 0)
        rp.chat("70003", "丙", NOW, 0, 20, 0)
        rows = rp.top(2)
        check("排行榜按分数降序且遵守限制", [x["name"] for x in rows] == ["乙", "丙"], str(rows))
        rows = rp.top(10, uids={"70001", "70003"})
        check("排行榜可按群成员过滤", [x["name"] for x in rows] == ["丙", "甲"], str(rows))
        rows = rp.top(10, uids=set())
        check("群成员为空时排行榜为空", rows == [], str(rows))
        check("昵称查找不区分大小写和子串", len(rp.find_by_name("甲")) == 1 and len(rp.find_by_name("乙")) == 1)
        check("昵称查找无结果返回空", rp.find_by_name("不存在") == [])

        # ---------- 心情自动加减 ----------
        mn = fresh(tmp, "mood.json")
        m0 = mn.mood_adjust("90001", "小黑", 0, "日常", NOW)
        check("心情没波动时不加减", not m0["ok"] and m0["reason"] == "neutral")
        m1 = mn.mood_adjust("90001", "小黑", 5, "开心", NOW)
        check("心情好时自动加好感", m1["ok"] and m1["delta"] == 5 and m1["points"] == 5, str(m1))
        m2 = mn.mood_adjust("90001", "小黑", -30, "生气", NOW + 1)
        check("心情差时自动扣成负数", m2["ok"] and m2["points"] == -25 and m2["level_after"] == -2 and m2["level_down"], str(m2))
        m3 = mn.mood_adjust("90001", "小黑", 1000, "开心", NOW + 2)
        m4 = mn.mood_adjust("90001", "小黑", 1000, "开心", NOW + 3)
        check("心情加分没有上限", m3["points"] == 975 and m4["points"] == 1975, str(m4))
        m5 = mn.mood_adjust("90001", "小黑", -5000, "不高兴", NOW + 4)
        check("心情扣分没有上限", m5["points"] == -3025, str(m5))
        mprog = mn.progress("90001", now=NOW + 5)
        check("记录最近心情和累计次数", mprog["last_mood_label"] == "不高兴" and mprog["last_mood_delta"] == -5000 and mprog["total_mood_adjusts"] == 5, str(mprog))
        check("心情变化同时记入今日增减", mprog["daily_gain"] == 2005 and mprog["daily_loss"] == 5030, str(mprog))
        # 与管理员手动加分互不影响、无每日上限
        m6 = mn.adjust("90001", "小黑", 4000, NOW + 6)
        check("管理员加分同样没有上限", m6["ok"] and m6["points"] == 975, str(m6))

        # ---------- 机器人自主调整与心情自调 ----------
        ag = fresh(tmp, "agent.json")
        a1 = ag.agent_adjust("92001", "阿伴", 50, "聊得很开心", NOW)
        check("自主加好感成功并记录印象", a1["ok"] and a1["points"] == 50 and a1["agent_reason"] == "聊得很开心", str(a1))
        a2 = ag.agent_adjust("92001", "阿伴", -500, "很失望", NOW + 1)
        check("自主扣好感可成负数且无上限", a2["ok"] and a2["points"] == -450 and a2["level_down"], str(a2))
        a3 = ag.agent_adjust("92001", "阿伴", 100000, "超开心", NOW + 2)
        check("自主加好感同样无上限", a3["ok"] and a3["points"] == 99550, str(a3))
        a4 = ag.agent_adjust("92001", "阿伴", 0, "先观察一下", NOW + 3)
        check("delta 为 0 只留印象不改分", a4["reason"] == "note" and a4["points"] == 99550, str(a4))
        agp = ag.progress("92001", now=NOW + 4)
        check("最近印象和累计次数可见", agp["last_agent_reason"] == "先观察一下" and agp["total_agent_adjusts"] == 3, str(agp))
        check("印象记录会保留最近多条", len(agp["agent_notes"]) == 4 and agp["agent_notes"][-1]["note"] == "先观察一下", str(agp["agent_notes"]))
        n1 = ag.note_chat("92001", "阿伴", NOW + 5)
        check("只记录聊天不加好感", n1["ok"] and n1["points"] == 99550 and n1["total_chats"] == 1, str(n1))
        ag_mood = MoodEngine(tmp / "agent_mood.json")
        adjmood = ag_mood.adjust(30, "被逗笑了", NOW)
        check("机器人可自主调整心情", adjmood["score"] == 30 and adjmood["reason"] == "被逗笑了", str(adjmood))
        ag_mood_reload = MoodEngine(tmp / "agent_mood.json")
        check("自主心情和理由可持久化", ag_mood_reload.snapshot()["reason"] == "被逗笑了" and ag_mood_reload.snapshot()["score"] == 30, str(ag_mood_reload.snapshot()))
        ag_mood.set_score(0, NOW + 1)
        up = ag_mood.update("好开心呀", NOW + 1, 10, random.Random(3), user_text="谢谢你", level=9)
        check("心情会参考对方的话和关系等级", up["user_tone"] > 0 and up["social"] > 0, str(up))

        # ---------- 管理员手动调整 ----------
        adj = fresh(tmp, "adjust.json")
        a1 = adj.adjust("91001", "阿调", 10, NOW)
        a2 = adj.adjust("91001", "阿调", -30, NOW + 1)
        check("管理员可手动扣成负数且不受每日上限", a2["ok"] and a2["points"] == -20 and a2["level_after"] == -2 and a2["level_down"], str(a2))
        a3 = adj.adjust("91001", "阿调", 5, NOW + 2)
        check("管理员可手动加回正数", a3["ok"] and a3["points"] == -15 and a3["level_after"] == -1 and a3["level_up"], str(a3))

        # ---------- 重置与损坏文件 ----------
        check("重置单个用户", rp.reset("70001") and not rp.reset("70001"))
        total = rp.reset_all()
        check("重置全部返回人数", total == 2 and rp.top(10) == [], str(total))
        bad = tmp / "bad.json"
        bad.write_text("{ 这不是 JSON", encoding="utf-8")
        bad_store = AffectionStore(bad)
        check("损坏存档不崩溃，按空存档处理", bad_store.top(10) == [])
        raw = {"version": 1, "users": {"80001": {"name": "老档", "points": 7}}}
        (tmp / "old.json").write_text(json.dumps(raw, ensure_ascii=False), encoding="utf-8")
        old = AffectionStore(tmp / "old.json")
        ch = old.chat("80001", "新名字", NOW, 0, 1, 0)
        check("缺少字段的旧存档可以迁移", ch["gain"] == 1 and old.get("80001")["points"] == 8 and old.get("80001")["name"] == "新名字", str(ch))

        # ---------- 情绪更敏感 ----------
        check("强正面语气会超过旧上限", tone_score("今天好开心呀！太好了！") > 12, str(tone_score("今天好开心呀！太好了！")))
        check("强负面语气会超过旧下限", tone_score("哼，滚蛋，讨厌你！") < -12, str(tone_score("哼，滚蛋，讨厌你！")))
        strong = MoodEngine(tmp / "strong_mood.json")
        s = strong.update("哼，讨厌你，不想理你！", NOW, 10, random.Random(1), user_text="滚蛋！", level=-3)
        check("对话更容易把心情拉低", s["user_tone"] < 0 and s["score"] < -20, str(s))

        # ---------- 首次历史导入 ----------
        check(
            "历史消息文本能去掉时间前缀",
            extract_message_text(json.dumps([{"type": "text", "data": {"text": "[2026-12-20 周日 10:00:00] 小鱼(ID:1): 今天好开心呀"}}], ensure_ascii=False)) == "今天好开心呀",
        )
        check("历史导入忽略命令消息", extract_message_text(json.dumps([{"type": "text", "data": {"text": "[2026-12-20 周日 10:00:00] 小鱼(ID:1): /签到"}}], ensure_ascii=False)) == "")
        check("历史语气换算成正面初始好感", compute_points(20, 4, 100) > 0, str(compute_points(20, 4, 100)))
        check("历史语气换算成负面初始好感", compute_points(-20, 4, 100) < 0, str(compute_points(-20, 4, 100)))
        check("历史初始好感有上限", compute_points(1000, 1, 100) == 100 and compute_points(-1000, 1, 100) == -100)
        db = tmp / "data_v4.db"
        con = sqlite3.connect(str(db))
        con.execute("CREATE TABLE platform_message_history (created_at TEXT, sender_id TEXT, sender_name TEXT, content TEXT)")
        recent = (datetime.fromtimestamp(NOW, timezone.utc) - timedelta(days=1)).strftime("%Y-%m-%d %H:%M:%S")
        old_ts = (datetime.fromtimestamp(NOW, timezone.utc) - timedelta(days=30)).strftime("%Y-%m-%d %H:%M:%S")
        con.executemany(
            "INSERT INTO platform_message_history VALUES (?,?,?,?)",
            [
                (recent, "11111", "旧友", json.dumps([{"type": "text", "data": {"text": "[x] 旧友(ID:11111): 今天好开心，谢谢！"}}], ensure_ascii=False)),
                (recent, "11111", "旧友", json.dumps([{"type": "text", "data": {"text": "[x] 旧友(ID:11111): /签到"}}], ensure_ascii=False)),
                (recent, "22222", "路人", json.dumps([{"type": "text", "data": {"text": "[x] 路人(ID:22222): 滚蛋，烦死了"}}], ensure_ascii=False)),
                (recent, "3646632824", "AstrBot", json.dumps([{"type": "text", "data": {"text": "[x] AstrBot(ID:3646632824): 开心呀"}}], ensure_ascii=False)),
                (old_ts, "33333", "过期者", json.dumps([{"type": "text", "data": {"text": "[x] 过期者(ID:33333): 开心开心"}}], ensure_ascii=False)),
            ],
        )
        con.commit()
        con.close()
        buckets = analyze_history(db, days=7, now=NOW, ignore_ids=set())
        check("历史分析只统计时间窗内的用户", set(buckets) == {"11111", "22222"}, str(buckets))
        check("历史分析累计语气并跳过命令", buckets["11111"]["count"] == 1 and buckets["11111"]["tone"] > 0, str(buckets))
        imp_store = fresh(tmp, "history_seed.json")
        marker_dir = tmp / "hist_marker"
        imported = import_history(imp_store, marker_dir, days=7, max_points=100, db_path=db, now=NOW)
        check("首次导入成功写入", imported.get("status") == "imported" and imported["users"] == 2, str(imported))
        check("导入后的好感度随语气正负变化", imp_store.progress("11111")["points"] > 0 and imp_store.progress("22222")["points"] < 0, str(imp_store.top(10)))
        again = import_history(imp_store, marker_dir, days=7, max_points=100, db_path=db, now=NOW + 10)
        check("历史导入只执行一次", again.get("skipped") == "already_imported", str(again))
        existing_store = fresh(tmp, "history_existing.json")
        existing_store.adjust("44444", "老用户", 5, NOW)
        skipped = import_history(existing_store, tmp / "hist_marker_existing", days=7, db_path=db, now=NOW)
        check("已有存档不会被历史覆盖", skipped.get("skipped") == "existing_data" and existing_store.get("11111") is None, str(skipped))
        missing = import_history(fresh(tmp, "history_missing.json"), tmp / "hist_marker_missing", days=7, db_path=tmp / "none.db", now=NOW)
        check("找不到数据库时不写入导入标记", missing.get("skipped") == "db_not_found" and not (tmp / "hist_marker_missing" / "history_import.json").exists(), str(missing))

        # ---------- 印象插件只读联动 ----------
        imp_root = tmp / "imp_link"
        aff_dir = imp_root / "astrbot_plugin_affection"
        imp_dir = imp_root / "astrbot_plugin_impression"
        aff_dir.mkdir(parents=True)
        imp_dir.mkdir(parents=True)
        (imp_dir / "impressions.json").write_text(
            json.dumps(
                {"version": 1, "users": {"10001": {"summary": "喜欢猫", "tags": ["猫", "温柔", "猫"], "updated_at": 12}}},
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )
        got = load_impression(aff_dir, "10001")
        check("读取印象概述和标签", bool(got) and got.get("summary") == "喜欢猫" and got.get("tags") == ["猫", "温柔"], str(got))
        check("没有印象的用户返回空", load_impression(aff_dir, "99999") is None)
        (imp_dir / "impressions.json").write_text("{bad", encoding="utf-8")
        check("印象文件损坏时安全返回空", load_impression(aff_dir, "10001") is None)

    print()
    print(f"结果：{PASS} 通过，{FAIL} 失败")
    return 0 if FAIL == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())

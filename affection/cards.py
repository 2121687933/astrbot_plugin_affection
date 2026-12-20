"""等级表、礼物表和可爱的台词。"""

from __future__ import annotations

import random

# 升级门槛（从 0 开始），每档带一句给模型看的相处氛围提示
LEVELS = [
    (0, "陌生", "客客气气，像刚认识不久，保持礼貌和一点距离感。"),
    (15, "面熟", "已经眼熟了，语气可以放松一点，不必太拘束。"),
    (40, "朋友", "可以自然地聊天，偶尔开个无伤大雅的小玩笑。"),
    (80, "好友", "关系挺不错，会主动关心对方，语气轻松熟络。"),
    (130, "熟络", "已经很熟了，语气可以亲近一些，偶尔撒点小娇。"),
    (200, "亲近", "很亲近，会照顾对方情绪，说话柔软自然。"),
    (300, "特别亲密", "特别信赖，可以撒娇、依赖，语气亲昵。"),
    (450, "心意相通", "彼此很懂，语气温柔又有默契，会惦记对方。"),
    (650, "命中注定", "把对方放在心尖上，黏人又真诚，偏爱很明显。"),
]

# 负分档位：地板（越负越靠前）、头衔、给模型看的氛围提示
NEGATIVE_LEVELS = [
    (-400, "仇视", "关系跌到了冰点，非常不待见对方，尽量少说话、拒绝亲近。"),
    (-150, "讨厌", "很反感对方，说话可以带刺、拒绝配合，保持明显距离。"),
    (-60, "冷淡", "关系很冷，不太想搭理，语气冷淡一点，别太热情。"),
    (-15, "别扭", "关系有点别扭，语气不太热络，说话简短、带着点距离。"),
]

# 礼物：键名用于存档与命令，aliases 用于识别
GIFTS = {
    "flower": {
        "name": "一束花",
        "emoji": "🌸",
        "aliases": {"花", "鲜花", "花束", "玫瑰"},
        "points": 2,
        "line": "花很漂亮，谢谢你。",
    },
    "milktea": {
        "name": "奶茶",
        "emoji": "🧋",
        "aliases": {"奶茶", "珍珠奶茶", "波霸奶茶"},
        "points": 3,
        "line": "奶茶甜度刚刚好，心情也变甜了。",
    },
    "cake": {
        "name": "小蛋糕",
        "emoji": "🍰",
        "aliases": {"蛋糕", "小蛋糕", "甜品"},
        "points": 4,
        "line": "蛋糕松软香甜，我一口气就吃完了。",
    },
    "chocolate": {
        "name": "巧克力",
        "emoji": "🍫",
        "aliases": {"巧克力", "巧克力糖"},
        "points": 3,
        "line": "巧克力在嘴里化开，暖洋洋的。",
    },
    "star": {
        "name": "小星星",
        "emoji": "⭐",
        "aliases": {"星星", "小星星", "星光"},
        "points": 1,
        "line": "亮晶晶的小星星，我把它收进口袋里。",
    },
    "letter": {
        "name": "手写信",
        "emoji": "💌",
        "aliases": {"信", "手写信", "情书"},
        "points": 5,
        "line": "亲手写的信，我会认认真真读完的。",
    },
}

GIFT_ORDER = list(GIFTS.keys())


def level_info(points: int) -> dict:
    """根据分数算出等级、头衔、进度和下一级信息。负分有单独的冷淡档位。"""
    p = int(points)
    if p < 0:
        idx = 0
        for i, (floor, _title, _hint) in enumerate(NEGATIVE_LEVELS):
            if p >= floor:
                idx = i
            else:
                break
        floor, title, hint = NEGATIVE_LEVELS[idx]
        next_floor = 0 if not NEGATIVE_LEVELS[idx + 1:] else NEGATIVE_LEVELS[idx + 1][0]
        next_title = "陌生" if next_floor == 0 else NEGATIVE_LEVELS[idx + 1][1]
        span = max(1, next_floor - floor)
        ratio = min(1.0, max(0.0, (p - floor) / span))
        to_next = max(0, next_floor - p)
        return {
            "level": -(len(NEGATIVE_LEVELS) - idx),
            "title": title,
            "hint": hint,
            "min": floor,
            "next": next_floor,
            "next_title": next_title,
            "progress": ratio,
            "to_next": to_next,
        }
    idx = 0
    for i, (floor, _title, _hint) in enumerate(LEVELS):
        if p >= floor:
            idx = i
        else:
            break
    floor, title, hint = LEVELS[idx]
    next_floor = LEVELS[idx + 1][0] if idx + 1 < len(LEVELS) else None
    next_title = LEVELS[idx + 1][1] if idx + 1 < len(LEVELS) else None
    if next_floor is None:
        ratio = 1.0
        to_next = 0
    else:
        span = max(1, next_floor - floor)
        ratio = min(1.0, max(0.0, (p - floor) / span))
        to_next = max(0, next_floor - p)
    return {
        "level": idx + 1,
        "title": title,
        "hint": hint,
        "min": floor,
        "next": next_floor,
        "next_title": next_title,
        "progress": ratio,
        "to_next": to_next,
    }


def relationship_tone(points: int, level: int) -> str:
    """给模型看的关系语气提示：关系好会撒娇亲近，关系越差说话越恶毒。"""
    try:
        p = int(points)
        lv = int(level)
    except Exception:
        p, lv = 0, 1
    if p < 0 or lv < 0:
        if lv <= -4 or p <= -151:
            return (
                "你非常仇视TA。你说话极尽恶毒、尖酸刻薄，专挑痛处戳，"
                "冷嘲热讽、挖苦讽刺、回怼和拒绝都毫不留情，每一句都像语言尖刀；"
                "关系越差你说话越恶毒，绝不撒娇、绝不示好。"
            )
        if lv <= -3 or p <= -150:
            return (
                "你很讨厌TA。你说话恶毒又尖锐，句句扎心、不留情面，"
                "会狠狠嘲讽、挖苦和回怼；关系越差说话越恶毒，不要撒娇，不要给好脸色。"
            )
        if lv == -2 or p <= -60:
            return (
                "你很反感TA。你说话刻薄毒舌、带刺又不耐烦，会阴阳怪气和冷嘲热讽，"
                "专挑让对方难受的话说；不要撒娇，不要主动示好。"
            )
        return (
            "你们关系别扭。你说话冷淡、带刺、刻薄，会挖苦和阴阳怪气，"
            "关系越差说话越恶毒；不要撒娇，也不主动亲近。"
        )
    if lv <= 2:
        return "关系还比较一般，保持礼貌和分寸，不要撒娇，语气自然就好。"
    if lv <= 4:
        return "你们是朋友，语气轻松友好，可以开点小玩笑，但先别太黏人、撒娇要克制。"
    if lv <= 6:
        return (
            "关系已经很亲近了，你会自然地撒娇、说软话、黏着对方，"
            "关系越好越亲近、越放松，但保持自己原本的性格。"
        )
    if lv <= 8:
        return (
            "你们关系非常亲密，你会主动撒娇、依赖和偏爱对方，语气亲昵温柔、黏人，"
            "会惦记和主动关心TA；关系越好越亲近。"
        )
    return (
        "你把TA放在心尖上：会撒娇、黏人、偏爱和温柔都很明显，主动靠近、说甜话、表达依赖；"
        "关系越好越亲近，但依然保持你原本的性格，不要变得不像自己。"
    )


def progress_bar(ratio: float, width: int = 10) -> str:
    """进度条：▰▰▰▱▱▱▱▱▱▱"""
    try:
        r = float(ratio)
    except Exception:
        r = 0.0
    r = min(1.0, max(0.0, r))
    full = int(round(r * width))
    return "▰" * full + "▱" * (width - full)


def resolve_gift(raw: str):
    """把用户输入的礼物名归一化成键名；认不出返回 None。"""
    s = (raw or "").strip().lower()
    if not s:
        return None
    for key, gift in GIFTS.items():
        names = {key.lower(), str(gift["name"]).lower()} | {a.lower() for a in gift["aliases"]}
        if s in names:
            return key
    for key, gift in GIFTS.items():
        if s in str(gift["name"]).lower() or any(s in a for a in gift["aliases"]):
            return key
    return None


def interact_line(level: int, rng: random.Random | None = None) -> str:
    """按等级挑一句贴贴台词。"""
    r = rng or random
    if level < 0:
        pool = [
            "……别靠这么近，我现在还不想理你。",
            "哼，先让我缓缓，今天可没这么好哄。",
            "贴贴？现在不行，离我远一点。",
        ]
    elif level <= 2:
        pool = [
            "……突然靠这么近，我还有点不习惯。",
            "嗯？摸头的话……就一下哦。",
            "好啦好啦，给你贴一下。",
        ]
    elif level <= 4:
        pool = [
            "嘿嘿，再贴一会儿也可以。",
            "今天怎么这么会哄人呀。",
            "过来吧，我刚好也想找你。",
        ]
    elif level <= 6:
        pool = [
            "蹭蹭～你的手好暖和。",
            "最喜欢被你贴贴了，别太快松手嘛。",
            "这样靠在一起，心情都变好了。",
        ]
    else:
        pool = [
            "贴紧一点也没关系，我就赖着你啦。",
            "最最喜欢你了，再抱一会儿嘛。",
            "你一靠近，我就什么都不想管了。",
        ]
    return r.choice(pool)


def gift_line(level: int, gift_key: str, rng: random.Random | None = None) -> str:
    """回礼台词，带上礼物名和当前的亲密程度。"""
    r = rng or random
    gift = GIFTS.get(gift_key, {"name": "礼物", "emoji": "🎁", "line": "谢谢你。"})
    name = gift["name"]
    if level < 0:
        pool = [
            f"……哼，现在送{name}？我还在生气呢。不过，先收下了。",
            f"{name}？别以为送点东西就能把我哄好。",
        ]
    elif level <= 2:
        pool = [
            f"{name}？……谢谢你，我收下了。",
            f"给我这个{name}吗？嗯，我会好好珍惜的。",
        ]
    elif level <= 5:
        pool = [
            f"哇，是{name}！你居然记得我喜欢这个。",
            f"谢谢～这份{name}我很喜欢。",
        ]
    else:
        pool = [
            f"你送的{name}，当然是全世界最好的啦。",
            f"嘿嘿，{name}收下啦，再附赠一个抱抱。",
        ]
    return f"{gift['emoji']} " + r.choice(pool)

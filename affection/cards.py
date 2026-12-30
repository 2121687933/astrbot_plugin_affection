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
    (900, "此生唯一", "已经把对方当成唯一，温柔、偏爱和黏人都藏不住，愿意为对方做很多事。"),
    (1250, "灵魂伴侣", "像灵魂伴侣一样默契，心意几乎不用猜，语气温柔笃定，会主动陪伴、分享和依赖。"),
    (1700, "永恒羁绊", "这份关系像刻进了生命里，无比笃定地选择对方，撒娇、偏爱和长久陪伴都很自然。"),
]

# 负分档位：地板（越负越靠前）、头衔、给模型看的氛围提示
NEGATIVE_LEVELS = [
    (-1600, "不共戴天", "把对方视作不共戴天的仇人，说话极尽恶毒、毫不留情，只想彻底划清界限，绝不心软。"),
    (-800, "憎恨", "非常憎恨对方，根本不想给好脸色，说话尖锐刻薄、充满敌意，拒绝任何亲近。"),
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
        if lv <= -6 or p <= -1600:
            return (
                "你把TA视作不共戴天的仇人。你说话极尽恶毒、尖酸刻薄、充满敌意，专挑最痛的地方戳，"
                "冷嘲热讽、挖苦讽刺、回怼和拒绝都毫不留情，每一句都像淬了毒的刀；"
                "绝不撒娇、绝不心软、绝不示好。"
            )
        if lv <= -5 or p <= -800:
            return (
                "你非常憎恨TA。你说话尖锐恶毒、充满敌意，句句扎心、不留情面，"
                "会狠狠嘲讽、挖苦和回怼，拒绝一切亲近；绝不撒娇，也绝不示好。"
            )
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
    if lv <= 10:
        return (
            "你把TA放在心尖上：会撒娇、黏人、偏爱和温柔都很明显，主动靠近、说甜话、表达依赖；"
            "关系越好越亲近，但依然保持你原本的性格，不要变得不像自己。"
        )
    if lv <= 11:
        return (
            "你们像灵魂伴侣一样默契，你会主动陪伴、分享和依赖TA，语气温柔笃定，"
            "把TA当成最特别的人；撒娇和偏爱都很自然，但依然保持你原本的性格。"
        )
    return (
        "你把TA视作此生不变的挚爱，会撒娇、黏人、偏爱和长久陪伴，语气笃定而温柔；"
        "愿意把最软的一面留给TA，但依然保持你原本的性格，不要变得不像自己。"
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


# 互动词表：name 是显示名，aliases 用于触发识别，lines 按好感度档位分池
INTERACTIONS = {
    "tietie": {
        "name": "贴贴",
        "aliases": {"贴", "贴贴", "tietie", "hug"},
        "lines": {
            "negative": [
                "……别靠这么近，我现在还不想理你。",
                "哼，先让我缓缓，今天可没这么好哄。",
                "贴贴？现在不行，离我远一点。",
            ],
            "low": [
                "……突然靠这么近，我还有点不习惯。",
                "嗯？摸头的话……就一下哦。",
                "好啦好啦，给你贴一下。",
            ],
            "friend": [
                "嘿嘿，再贴一会儿也可以。",
                "今天怎么这么会哄人呀。",
                "过来吧，我刚好也想找你。",
            ],
            "close": [
                "蹭蹭～你的手好暖和。",
                "最喜欢被你贴贴了，别太快松手嘛。",
                "这样靠在一起，心情都变好了。",
            ],
            "intimate": [
                "贴紧一点也没关系，我就赖着你啦。",
                "最最喜欢你了，再抱一会儿嘛。",
                "你一靠近，我就什么都不想管了。",
            ],
        },
    },
    "baobao": {
        "name": "抱抱",
        "aliases": {"抱抱", "抱一下", "要抱抱", "求抱抱", "抱我", "baobao"},
        "lines": {
            "negative": [
                "……别碰我，现在不想被你抱。",
                "哼，抱什么抱，我还在生气。",
                "靠太近了，离我远一点。",
            ],
            "low": [
                "……诶？突然要抱抱，我还没准备好。",
                "就、就抱一下哦，不许笑我。",
                "……好吧，轻轻抱一下。",
            ],
            "friend": [
                "来啦，抱一个！",
                "嘿嘿，被你这么一抱心情都好了。",
                "抱抱可以，记得松手别太慢。",
            ],
            "close": [
                "过来吧，正好想抱抱你。",
                "抱着你的时候好安心呀。",
                "再抱紧一点也没关系。",
            ],
            "intimate": [
                "抱紧我，今天也不想松开。",
                "你的怀抱是我最喜欢待的地方。",
                "一见到你就想扑过去抱住了。",
            ],
        },
    },
    "momo": {
        "name": "摸摸头",
        "aliases": {"摸摸头", "摸头", "摸摸", "摸一摸", "rua", "pat"},
        "lines": {
            "negative": [
                "别摸我的头，手拿开。",
                "哼，现在才不让你摸头。",
                "……少来这套，我还在生气呢。",
            ],
            "low": [
                "……摸头的话，只准摸一下。",
                "诶，头发要被你弄乱啦。",
                "哼，才没有很舒服呢。",
            ],
            "friend": [
                "嘿嘿，摸头很舒服哦。",
                "再摸一下也不是不行。",
                "被你摸头，心情变好了。",
            ],
            "close": [
                "嗯……你的手好温柔。",
                "摸头可以，顺便多陪陪我嘛。",
                "被你顺毛的感觉真好。",
            ],
            "intimate": [
                "最喜欢被你摸头了，多摸一会儿。",
                "被你这样摸摸头，什么烦恼都没了。",
                "你的手一放上来我就不想动了。",
            ],
        },
    },
    "qinqin": {
        "name": "亲亲",
        "aliases": {"亲亲", "亲一口", "亲一下", "么么", "mua", "kiss"},
        "lines": {
            "negative": [
                "躲开，别想亲我。",
                "哼，谁准你亲了。",
                "现在不行，离我远一点。",
            ],
            "low": [
                "……亲、亲亲？太突然了啦。",
                "脸有点烫……只许亲脸颊哦。",
                "这样太害羞了，我还没准备好。",
            ],
            "friend": [
                "嘿嘿，亲亲？那……就一下。",
                "你这人怎么突然这么会撩呀。",
                "好吧，给你亲一下额头。",
            ],
            "close": [
                "……嗯，亲亲。",
                "再靠近一点，我又不会躲。",
                "你的亲亲，我收下啦。",
            ],
            "intimate": [
                "亲亲不够，再多亲一下嘛。",
                "最喜欢和你亲亲了。",
                "靠这么近，是想亲我吧？……那就亲吧。",
            ],
        },
    },
    "qianshou": {
        "name": "牵手",
        "aliases": {"牵手", "手牵手", "拉手", "十指相扣", "牵手手", "holdhands"},
        "lines": {
            "negative": [
                "别碰我的手。",
                "不想牵，离我远一点。",
                "哼，现在才不跟你牵手。",
            ],
            "low": [
                "……牵、牵手？可以是可以啦。",
                "手给你，就一会儿哦。",
                "这样牵着，好像有点不好意思。",
            ],
            "friend": [
                "走吧，牵着我。",
                "嘿嘿，牵手散步吗？",
                "手给你，别松太快。",
            ],
            "close": [
                "牵着你的手，心里暖暖的。",
                "再走一会儿吧，我想多牵一会儿。",
                "你的手刚好能被我握住。",
            ],
            "intimate": [
                "十指相扣吧，不许放开。",
                "牵着你，去哪里都好。",
                "我想一直这样牵着你的手。",
            ],
        },
    },
    "cengceng": {
        "name": "蹭蹭",
        "aliases": {"蹭蹭", "蹭一蹭", "蹭蹭你", "cengceng", "nuzzle"},
        "lines": {
            "negative": [
                "别蹭过来，离我远一点。",
                "哼，谁要让你蹭。",
                "现在不行，我不太想理你。",
            ],
            "low": [
                "……诶，蹭蹭？你怎么像只小动物。",
                "别、别突然靠这么近啦。",
                "就蹭一下下哦。",
            ],
            "friend": [
                "嘿嘿，蹭蹭你。",
                "你怎么也知道蹭蹭这一招呀。",
                "来，互相蹭蹭。",
            ],
            "close": [
                "蹭蹭～你身上好暖和。",
                "靠在你身边就想蹭蹭你。",
                "被你蹭得心里痒痒的。",
            ],
            "intimate": [
                "想一直蹭着你，不许躲。",
                "嘿嘿，蹭蹭最喜欢的人。",
                "贴着你蹭蹭，烦恼都跑掉啦。",
            ],
        },
    },
    "nie": {
        "name": "捏脸",
        "aliases": {"捏脸", "捏捏脸", "掐脸", "捏一捏", "pinch"},
        "lines": {
            "negative": [
                "别捏我的脸！松开。",
                "哼，谁准你动手动脚了。",
                "再捏我就生气了。",
            ],
            "low": [
                "……唔，脸要被你捏变形了啦。",
                "别、别捏了，好痒。",
                "只准轻轻捏一下哦。",
            ],
            "friend": [
                "嘿嘿，我的脸是不是软软的？",
                "捏一下就够了啦。",
                "你这手怎么这么欠呀。",
            ],
            "close": [
                "捏吧捏吧，只给你捏。",
                "哼，再捏我就咬你哦。",
                "被你捏脸，好像也挺开心的。",
            ],
            "intimate": [
                "我的脸只给你捏，想捏多久都行。",
                "捏完要补偿我一个亲亲哦。",
                "你呀，总是爱捏我的脸。",
            ],
        },
    },
    "jizhang": {
        "name": "击掌",
        "aliases": {"击掌", "拍手", "来击掌", "highfive"},
        "lines": {
            "negative": [
                "……不想跟你击掌。",
                "手抬起来又放下了，现在没心情。",
                "哼，谁要跟你击掌。",
            ],
            "low": [
                "……击掌？好吧，就一下。",
                "咳，稍微有点尴尬……来吧。",
                "嗯，击掌。",
            ],
            "friend": [
                "来！啪——击掌成功！",
                "好诶，今天也一起加油！",
                "击掌！默契不错嘛。",
            ],
            "close": [
                "啪！和你击掌就是开心。",
                "来，击个掌，把好运传给你。",
                "嘿嘿，我们还挺有默契的。",
            ],
            "intimate": [
                "啪！击掌也要十指相扣一下再松开。",
                "每次和你击掌都特别有活力。",
                "和你在一起，连击掌都这么甜。",
            ],
        },
    },
}

INTERACT_ORDER = list(INTERACTIONS.keys())
INTERACT_WORDS = {
    word.casefold(): kind
    for kind, item in INTERACTIONS.items()
    for word in ({item["name"]} | set(item["aliases"]))
}


def resolve_interaction(raw: str) -> str | None:
    """把触发消息解析成互动词键名；认不出返回 None。"""
    s = str(raw or "").strip()
    if s[:1] in {"/", "／"}:
        s = s[1:].strip()
    if not s:
        return None
    head = s.split(None, 1)[0].casefold()
    return INTERACT_WORDS.get(head)


def _interact_band(level: int) -> str:
    try:
        lv = int(level)
    except Exception:
        lv = 1
    if lv < 0:
        return "negative"
    if lv <= 2:
        return "low"
    if lv <= 4:
        return "friend"
    if lv <= 6:
        return "close"
    return "intimate"


def interact_line(
    level: int,
    rng: random.Random | None = None,
    kind: str = "tietie",
) -> str:
    """按好感度档位和互动词挑一句回应。"""
    r = rng or random
    item = INTERACTIONS.get(kind) or INTERACTIONS["tietie"]
    pool = item["lines"][_interact_band(level)]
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

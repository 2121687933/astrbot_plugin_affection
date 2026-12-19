"""好感度核心：等级、礼物与文案。"""

from .cards import (
    GIFTS,
    GIFT_ORDER,
    LEVELS,
    gift_line,
    interact_line,
    level_info,
    progress_bar,
    resolve_gift,
)
from .store import AffectionStore

__all__ = [
    "AffectionStore",
    "GIFTS",
    "GIFT_ORDER",
    "LEVELS",
    "gift_line",
    "interact_line",
    "level_info",
    "progress_bar",
    "resolve_gift",
]

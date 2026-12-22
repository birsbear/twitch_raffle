"""抽獎規則：篩選有資格的訂閱者、計算權重、加權抽出得獎者。"""

from __future__ import annotations

import random
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field

from .models import TIERS, MonthField, MonthRange, Subscriber

DEFAULT_MONTH_RANGES: tuple[MonthRange, ...] = (
    MonthRange(1, 3),
    MonthRange(4, 6),
    MonthRange(7, 9),
    MonthRange(10, 12),
    MonthRange(13, 24),
    MonthRange(25, 36),
    MonthRange(37, 48),
    MonthRange(49, 200),
)


@dataclass
class RaffleSettings:
    # 各層級是否參加抽獎，以及層級倍率
    tier_enabled: dict[int, bool] = field(default_factory=lambda: dict.fromkeys(TIERS, True))
    tier_rates: dict[int, float] = field(default_factory=lambda: dict.fromkeys(TIERS, 1.0))
    month_ranges: Sequence[MonthRange] = DEFAULT_MONTH_RANGES
    month_field: MonthField = MonthField.TENURE
    # 排除「送禮訂閱且月數未滿 gift_min_months（不含）」的訂閱者
    exclude_gift: bool = False
    gift_min_months: int = 99
    exclude_free_trial: bool = False


@dataclass(frozen=True)
class Entry:
    """一位有抽獎資格的訂閱者，以及他的抽獎權重。"""

    subscriber: Subscriber
    months: int
    weight: float


def eligible_entries(subscribers: Iterable[Subscriber], settings: RaffleSettings) -> list[Entry]:
    """依設定篩選出有抽獎資格的訂閱者。

    排序：層級 → 所在的月數區段 → 名單原本的順序。
    權重為 0 的訂閱者仍會列出（和舊版一樣顯示在名單上），但不會被抽中。
    """
    keyed: list[tuple[int, int, Entry]] = []
    for sub in subscribers:
        if not settings.tier_enabled.get(sub.tier, False):
            continue
        if settings.exclude_free_trial and sub.free_trial:
            continue
        months = sub.months(settings.month_field)
        if settings.exclude_gift and sub.is_gift and months < settings.gift_min_months:
            continue
        found = _find_range(months, settings.month_ranges)
        if found is None:
            continue
        range_index, month_range = found
        weight = settings.tier_rates.get(sub.tier, 0.0) * month_range.rate
        keyed.append((sub.tier, range_index, Entry(sub, months, max(weight, 0.0))))
    keyed.sort(key=lambda k: (k[0], k[1]))  # 穩定排序，同區段內保留原順序
    return [entry for _, _, entry in keyed]


def _find_range(months: int, ranges: Sequence[MonthRange]) -> tuple[int, MonthRange] | None:
    for i, r in enumerate(ranges):
        if r.enabled and r.contains(months):
            return i, r
    return None


def draw(entries: Sequence[Entry], rng: random.Random | None = None) -> Entry | None:
    """依權重抽出一位。沒有任何權重大於 0 的人時回傳 None。

    預設使用 SystemRandom（作業系統的密碼學亂數來源）。
    """
    candidates = [e for e in entries if e.weight > 0]
    if not candidates:
        return None
    rng = rng or random.SystemRandom()
    return rng.choices(candidates, weights=[e.weight for e in candidates], k=1)[0]

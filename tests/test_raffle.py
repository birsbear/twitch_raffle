import random
from collections import Counter
from datetime import datetime

import pytest

from twitch_raffle.models import MonthField, MonthRange, Subscriber
from twitch_raffle.raffle import RaffleSettings, draw, eligible_entries

T0 = datetime(2020, 1, 1)


def sub(name, tier=1, tenure=1, streak=None, sub_type="recurring", free_trial=False):
    return Subscriber(
        username=name,
        subscribed_at=T0,
        tier=tier,
        tenure=tenure,
        streak=tenure if streak is None else streak,
        sub_type=sub_type,
        free_trial=free_trial,
    )


def names(entries):
    return [e.subscriber.username for e in entries]


def test_default_settings_include_everyone_with_weight_one():
    subs = [sub("a", tier=1, tenure=5), sub("b", tier=3, tenure=150)]
    entries = eligible_entries(subs, RaffleSettings())
    assert names(entries) == ["a", "b"]
    assert [e.weight for e in entries] == [1.0, 1.0]


def test_disabled_tier_is_excluded():
    settings = RaffleSettings(tier_enabled={1: True, 2: False, 3: True})
    subs = [sub("t1", tier=1), sub("t2", tier=2), sub("t3", tier=3)]
    assert names(eligible_entries(subs, settings)) == ["t1", "t3"]


def test_weight_is_tier_rate_times_month_rate():
    settings = RaffleSettings(
        tier_rates={1: 1.0, 2: 1.0, 3: 2.5},
        month_ranges=[MonthRange(1, 12, rate=1.0), MonthRange(13, 200, rate=3.0)],
    )
    entries = eligible_entries([sub("a", tier=3, tenure=20)], settings)
    assert entries[0].weight == pytest.approx(7.5)


def test_small_rates_are_not_truncated():
    # 舊版用 int(100 * 倍率) 次重複放進名單，0.005 會被截成 0 而永遠抽不到
    settings = RaffleSettings(tier_rates={1: 0.005, 2: 1.0, 3: 1.0})
    entries = eligible_entries([sub("a")], settings)
    assert entries[0].weight == pytest.approx(0.005)
    assert draw(entries).subscriber.username == "a"


def test_disabled_or_missing_month_range_excludes():
    settings = RaffleSettings(month_ranges=[MonthRange(1, 3, enabled=False), MonthRange(4, 10)])
    subs = [sub("short", tenure=2), sub("mid", tenure=5), sub("long", tenure=50)]
    assert names(eligible_entries(subs, settings)) == ["mid"]


def test_streak_mode_uses_streak_months():
    settings = RaffleSettings(
        month_field=MonthField.STREAK, month_ranges=[MonthRange(1, 3), MonthRange(4, 200)]
    )
    entries = eligible_entries([sub("a", tenure=80, streak=2)], settings)
    assert entries[0].months == 2


def test_gift_exclusion_only_below_threshold():
    settings = RaffleSettings(exclude_gift=True, gift_min_months=3)
    subs = [
        sub("gift_new", tenure=2, sub_type="gift"),
        sub("gift_old", tenure=3, sub_type="gift"),  # 未滿 3 個月（不含）才排除
        sub("paid_new", tenure=1),
    ]
    assert names(eligible_entries(subs, settings)) == ["gift_old", "paid_new"]


def test_gift_exclusion_depends_on_month_field():
    gifted_returning = sub("g", tenure=80, streak=1, sub_type="gift")
    tenure_mode = RaffleSettings(exclude_gift=True, gift_min_months=3)
    streak_mode = RaffleSettings(
        exclude_gift=True, gift_min_months=3, month_field=MonthField.STREAK
    )
    assert names(eligible_entries([gifted_returning], tenure_mode)) == ["g"]
    assert names(eligible_entries([gifted_returning], streak_mode)) == []


def test_gift_exclusion_off_keeps_gifts():
    assert names(eligible_entries([sub("g", sub_type="gift")], RaffleSettings())) == ["g"]


def test_free_trial_exclusion():
    subs = [sub("trial", free_trial=True), sub("paid")]
    assert names(eligible_entries(subs, RaffleSettings())) == ["trial", "paid"]
    assert names(eligible_entries(subs, RaffleSettings(exclude_free_trial=True))) == ["paid"]


def test_order_is_tier_then_range_then_original():
    subs = [
        sub("t3", tier=3, tenure=1),
        sub("t1_long", tier=1, tenure=50),
        sub("t1_short_a", tier=1, tenure=2),
        sub("t1_short_b", tier=1, tenure=1),
    ]
    assert names(eligible_entries(subs, RaffleSettings())) == [
        "t1_short_a",
        "t1_short_b",
        "t1_long",
        "t3",
    ]


def test_zero_weight_listed_but_never_drawn():
    settings = RaffleSettings(tier_rates={1: 0.0, 2: 1.0, 3: 1.0})
    entries = eligible_entries([sub("zero", tier=1), sub("one", tier=2)], settings)
    assert names(entries) == ["zero", "one"]
    for _ in range(50):
        assert draw(entries).subscriber.username == "one"


def test_draw_returns_none_when_nobody_can_win():
    assert draw([]) is None
    settings = RaffleSettings(tier_rates={1: 0.0, 2: 0.0, 3: 0.0})
    assert draw(eligible_entries([sub("a")], settings)) is None


def test_draw_probability_follows_weights():
    settings = RaffleSettings(tier_rates={1: 1.0, 2: 1.0, 3: 3.0})
    entries = eligible_entries([sub("low", tier=1), sub("high", tier=3)], settings)
    rng = random.Random(12345)
    n = 40_000
    counts = Counter(draw(entries, rng).subscriber.username for _ in range(n))
    # 期望 high 佔 3/4；容許 ±1.5%（約 7 個標準差）
    assert counts["high"] / n == pytest.approx(0.75, abs=0.015)


def assert_draw_shares(entries, expected_shares, n=60_000, seed=2024):
    """實際抽 n 次，每個人的中獎比例要接近預期（容許約 5 個標準差的誤差）。"""
    rng = random.Random(seed)
    counts = Counter(draw(entries, rng).subscriber.username for _ in range(n))
    for name, share in expected_shares.items():
        tolerance = 5 * (share * (1 - share) / n) ** 0.5
        assert counts[name] / n == pytest.approx(share, abs=tolerance), name


def test_month_range_rates_change_probability():
    settings = RaffleSettings(
        month_ranges=[MonthRange(1, 12, rate=1.0), MonthRange(13, 200, rate=4.0)]
    )
    entries = eligible_entries([sub("new", tenure=3), sub("old", tenure=50)], settings)
    assert_draw_shares(entries, {"new": 0.2, "old": 0.8})


def test_tier_and_month_rates_multiply():
    # 權重：a = 1×1 = 1、b = 2×1 = 2、c = 1×3 = 3、d = 2×3 = 6，總和 12
    settings = RaffleSettings(
        tier_rates={1: 1.0, 2: 2.0, 3: 1.0},
        month_ranges=[MonthRange(1, 12, rate=1.0), MonthRange(13, 200, rate=3.0)],
    )
    subs = [
        sub("a", tier=1, tenure=5),
        sub("b", tier=2, tenure=5),
        sub("c", tier=1, tenure=20),
        sub("d", tier=2, tenure=20),
    ]
    entries = eligible_entries(subs, settings)
    assert {e.subscriber.username: e.weight for e in entries} == {"a": 1, "b": 2, "c": 3, "d": 6}
    assert_draw_shares(entries, {"a": 1 / 12, "b": 2 / 12, "c": 3 / 12, "d": 6 / 12})


def test_streak_mode_uses_streak_range_rate():
    # 總月數 50 但連續只有 2 個月：連續模式下要套用 1–12 區段的倍率
    settings = RaffleSettings(
        month_field=MonthField.STREAK,
        month_ranges=[MonthRange(1, 12, rate=1.0), MonthRange(13, 200, rate=5.0)],
    )
    entries = eligible_entries([sub("x", tenure=50, streak=2), sub("y", tenure=20)], settings)
    assert {e.subscriber.username: e.weight for e in entries} == {"x": 1.0, "y": 5.0}

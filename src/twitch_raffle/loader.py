"""讀取 Twitch 創作者後台匯出的訂閱者名單 CSV。

欄位：Username, Subscribe Date, Current Tier, Tenure, Streak, Sub Type, Founder, Free Trial
（Founder 與 Free Trial 是較新的欄位，舊檔案沒有時視為 false。）
"""

from __future__ import annotations

import csv
from collections.abc import Iterable, Sequence
from datetime import datetime
from pathlib import Path

from .i18n import tr
from .models import Subscriber

REQUIRED_COLUMNS = ("Username", "Subscribe Date", "Current Tier", "Tenure", "Streak", "Sub Type")


class SubscriberFileError(ValueError):
    """名單檔案格式不正確。"""


def load_subscribers(path: str | Path) -> list[Subscriber]:
    # utf-8-sig：相容用 Excel 另存、開頭帶 BOM 的檔案
    with open(path, encoding="utf-8-sig", newline="") as f:
        return parse_subscribers(csv.DictReader(f))


def parse_subscribers(reader: csv.DictReader) -> list[Subscriber]:
    missing = [c for c in REQUIRED_COLUMNS if c not in (reader.fieldnames or [])]
    if missing:
        raise SubscriberFileError(tr("err.missing_columns", columns=", ".join(missing)))

    subscribers = []
    for line_no, row in enumerate(reader, start=2):
        if not row.get("Username"):
            continue
        try:
            subscribers.append(_parse_row(row))
        except (ValueError, KeyError) as e:
            raise SubscriberFileError(tr("err.bad_row", line=line_no, error=e)) from e
    return subscribers


def _parse_row(row: dict[str, str]) -> Subscriber:
    tier_text = row["Current Tier"].strip()
    tier = int(tier_text[-1])  # "Tier 1" -> 1
    if tier not in (1, 2, 3):
        raise ValueError(tr("err.unknown_tier", tier=tier_text))
    return Subscriber(
        username=row["Username"].strip(),
        subscribed_at=datetime.fromisoformat(row["Subscribe Date"].strip()),
        tier=tier,
        tenure=int(row["Tenure"]),
        streak=int(row["Streak"]),
        sub_type=row["Sub Type"].strip(),
        founder=_parse_bool(row.get("Founder")),
        free_trial=_parse_bool(row.get("Free Trial")),
    )


def _parse_bool(value: str | None) -> bool:
    return (value or "").strip().lower() == "true"


def guess_broadcaster(subscribers: Sequence[Subscriber]) -> str | None:
    """推測實況主帳號：訂閱日期最早的那一筆。

    實況主本人的訂閱會出現在名單中，且日期通常最早。這只是推測，UI 應顯示結果並允許修改。
    """
    if not subscribers:
        return None
    return min(subscribers, key=lambda s: s.subscribed_at).username


def exclude_user(subscribers: Iterable[Subscriber], username: str | None) -> list[Subscriber]:
    """移除指定帳號的所有資料（不分大小寫）。"""
    if not username:
        return list(subscribers)
    key = username.strip().casefold()
    return [s for s in subscribers if s.username.casefold() != key]

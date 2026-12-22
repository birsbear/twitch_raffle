"""產生假的訂閱者名單與獎品清單。

    uv run python scripts/mock_data.py

輸出到 examples/，可以直接用抽獎器匯入試玩。名單裡除了實況主以外都是隨機產生的
假帳號，不含真實觀眾資料，可以提交到 repo。固定亂數種子，重跑結果相同。
"""

from __future__ import annotations

import csv
import random
from datetime import UTC, datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
EXAMPLES = ROOT / "examples"

HEADER = ["Username", "Subscribe Date", "Current Tier", "Tenure", "Streak", "Sub Type",
          "Founder", "Free Trial"]  # fmt: skip

WORDS = [
    "mochi", "pudding", "tofu", "boba", "latte", "panda", "kitty", "corgi", "otter",
    "bunny", "dango", "ramen", "sushi", "matcha", "mango", "peach", "lemon", "cloud",
    "star", "moon", "night", "pixel", "ninja", "ghost", "dragon", "fox",
]  # fmt: skip

MOCK_PRIZES = [
    ("Steam 禮物卡 500 元", 3),
    ("實況主簽名照", 2),
    ("限定壓克力立牌", 2),
    ("貼圖周邊組", 5),
    ("一個月 Tier 1 訂閱", 4),
    ("神秘大獎", 1),
]


def fake_name(rng: random.Random) -> str:
    a, b = rng.sample(WORDS, 2)
    style = rng.randrange(4)
    if style == 0:
        return f"{a}{b}{rng.randrange(10, 9999)}"
    if style == 1:
        return f"{a}_{b}"
    if style == 2:
        return f"{a}{rng.randrange(100, 999)}"
    return f"x{a}{b}x"


def _date(d: datetime) -> str:
    return d.strftime("%Y-%m-%dT%H:%M:%SZ")


def fake_rows(
    n: int = 180,
    seed: int = 7,
    broadcaster: str = "demo_streamer",
    broadcaster_since: datetime = datetime(2016, 1, 1, tzinfo=UTC),
    broadcaster_gift: bool = False,
) -> list[list[object]]:
    """產生名單資料列（不含標題）。

    實況主的訂閱日期最早，抽獎器會自動推測並排除。broadcaster_gift=True 時
    實況主會再多一筆被送的訂閱，和實際 Twitch 匯出的名單一樣出現兩次。
    """
    rng = random.Random(seed)
    now = datetime(2026, 12, 22, tzinfo=UTC)
    months = (now.year - broadcaster_since.year) * 12 + now.month - broadcaster_since.month
    rows: list[list[object]] = [
        [broadcaster, _date(broadcaster_since), "Tier 3", months, months, "recurring",
         "false", "false"]
    ]  # fmt: skip
    if broadcaster_gift:
        rows.append([broadcaster, _date(now - timedelta(days=12)), "Tier 1", 3, 1, "gift",
                     "false", "false"])  # fmt: skip
    names = {broadcaster}
    while len(rows) < n:
        name = fake_name(rng)
        if name in names:
            continue
        names.add(name)
        sub_type = rng.choices(["recurring", "gift", "prime"], weights=[60, 37, 3])[0]
        tier = rng.choices(["Tier 1", "Tier 2", "Tier 3"], weights=[92, 5, 3])[0]
        if sub_type == "gift":
            tenure = rng.choice([1, 1, 1, 2, 3, 5, 12, 30])
            streak = 1
        else:
            tenure = int(rng.paretovariate(1.2) * 3)
            tenure = max(1, min(tenure, months - 1))
            streak = rng.randint(1, tenure)
        date = now - timedelta(days=rng.randint(0, 30 * streak))
        date = max(date, broadcaster_since + timedelta(days=1))
        founder = "true" if tenure > 90 and rng.random() < 0.5 else "false"
        trial = "true" if rng.random() < 0.02 else "false"
        rows.append([name, _date(date), tier, tenure, streak, sub_type, founder, trial])
    return rows


def write_subscribers(path: Path, rows: list[list[object]]) -> None:
    with open(path, "w", encoding="utf-8", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(HEADER)
        writer.writerows(rows)


def write_prizes(path: Path, prizes: list[tuple[str, int]]) -> None:
    path.write_text("".join(f"{name},{count}\n" for name, count in prizes), encoding="utf-8")


def main() -> None:
    EXAMPLES.mkdir(exist_ok=True)
    rows = fake_rows(
        n=200,
        seed=2026,
        broadcaster="birsbear",
        broadcaster_since=datetime(2017, 12, 7, 5, 41, 29, tzinfo=UTC),
        broadcaster_gift=True,
    )
    write_subscribers(EXAMPLES / "mock-subscribers.csv", rows)
    write_prizes(EXAMPLES / "mock-prizes.txt", MOCK_PRIZES)
    print("saved examples/mock-subscribers.csv, examples/mock-prizes.txt")


if __name__ == "__main__":
    main()

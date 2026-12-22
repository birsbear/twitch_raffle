"""用假資料產生 README 截圖（淺色與深色各一張）。

    uv run python scripts/demo_screenshot.py

截圖存到 docs/。名單全部是隨機產生的假帳號，不含真實觀眾資料。
"""

from __future__ import annotations

import csv
import random
import sys
import tempfile
from datetime import UTC, datetime, timedelta
from pathlib import Path

from PySide6.QtCore import QSettings, QTimer
from PySide6.QtWidgets import QApplication, QFileDialog

from twitch_raffle import app as app_module

ROOT = Path(__file__).resolve().parent.parent
DOCS = ROOT / "docs"
SIZE = (1280, 800)

WORDS = [
    "mochi",
    "pudding",
    "tofu",
    "boba",
    "latte",
    "panda",
    "kitty",
    "corgi",
    "otter",
    "bunny",
    "dango",
    "ramen",
    "sushi",
    "matcha",
    "mango",
    "peach",
    "lemon",
    "cloud",
    "star",
    "moon",
    "night",
    "pixel",
    "ninja",
    "ghost",
    "dragon",
    "fox",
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


def write_fake_list(path: Path, n: int = 180, seed: int = 7) -> None:
    rng = random.Random(seed)
    now = datetime(2026, 12, 22, tzinfo=UTC)
    names: set[str] = set()
    rows = [
        # 實況主本人：訂閱日期最早，會被自動排除
        ["demo_streamer", "2016-01-01T00:00:00Z", "Tier 3", 132, 132, "recurring", "false", "false"]
    ]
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
            tenure = max(1, min(tenure, 130))
            streak = rng.randint(1, tenure)
        date = now - timedelta(days=rng.randint(0, 30 * streak))
        founder = "true" if tenure > 90 and rng.random() < 0.5 else "false"
        trial = "true" if rng.random() < 0.02 else "false"
        rows.append(
            [name, date.strftime("%Y-%m-%dT%H:%M:%SZ"), tier, tenure, streak, sub_type,
             founder, trial]
        )  # fmt: skip
    with open(path, "w", encoding="utf-8", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(
            ["Username", "Subscribe Date", "Current Tier", "Tenure", "Streak", "Sub Type",
             "Founder", "Free Trial"]
        )  # fmt: skip
        writer.writerows(rows)


def main() -> int:
    tmp = Path(tempfile.mkdtemp())
    csv_path = tmp / "demo-subscribers.csv"
    write_fake_list(csv_path)

    app = QApplication(sys.argv)
    store = QSettings(str(tmp / "settings.ini"), QSettings.Format.IniFormat)
    window = app_module.MainWindow(store)
    ui = window.ui

    QFileDialog.getOpenFileName = lambda *a, **k: (str(csv_path), "")
    ui.btn_load_subs.click()
    ui.spin_rate_3.setValue(2.0)
    ui.chk_gift.setChecked(True)
    ui.spin_gift_months.setValue(3)
    for name, count in (("公仔", 3), ("Steam 禮物卡", 2), ("簽名照", 1)):
        ui.edit_prize_name.setText(name)
        ui.spin_prize_count.setValue(count)
        ui.btn_prize_add.click()
    window._select_prize(0)
    ui.btn_draw_all.click()
    window._select_prize(0)
    ui.btn_draw.click()

    ui.resize(*SIZE)
    ui.show()

    shots = [("light", DOCS / "screenshot-light.png"), ("dark", DOCS / "screenshot-dark.png")]

    def take(i: int = 0) -> None:
        if i == len(shots):
            app.quit()
            return
        theme, path = shots[i]
        ui.combo_theme.setCurrentIndex(ui.combo_theme.findData(theme))

        def grab() -> None:
            ui.grab().save(str(path))
            print(f"saved {path.relative_to(ROOT)}")
            take(i + 1)

        QTimer.singleShot(600, grab)

    QTimer.singleShot(300, take)
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())

"""用假資料產生 README 截圖（淺色與深色各一張）。

    uv run python scripts/demo_screenshot.py

截圖存到 docs/。名單全部是隨機產生的假帳號，不含真實觀眾資料。
"""

from __future__ import annotations

import sys
import tempfile
from pathlib import Path

from mock_data import fake_rows, write_subscribers
from PySide6.QtCore import QSettings, QTimer
from PySide6.QtWidgets import QApplication, QFileDialog

from twitch_raffle import app as app_module

ROOT = Path(__file__).resolve().parent.parent
DOCS = ROOT / "docs"
SIZE = (1280, 800)


def write_fake_list(path: Path) -> None:
    write_subscribers(path, fake_rows())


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

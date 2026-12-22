"""用 examples/ 的假資料錄製 README 示範影片。

uv run --no-sync --with imageio-ffmpeg python scripts/demo_video.py
"""

from __future__ import annotations

import subprocess
import tempfile
import traceback
from collections.abc import Iterator
from pathlib import Path
from unittest.mock import patch

from imageio_ffmpeg import get_ffmpeg_exe
from PySide6.QtCore import QPoint, QPointF, QRect, QSettings, Qt, QTimer
from PySide6.QtGui import QColor, QPainter, QPen, QPixmap, QPolygonF
from PySide6.QtWidgets import QApplication, QFileDialog, QTableWidgetItem

from twitch_raffle import i18n
from twitch_raffle.app import COL_RATE, TWITCH_PURPLE, MainWindow

ROOT = Path(__file__).resolve().parent.parent
EXAMPLES = ROOT / "examples"
DOCS = ROOT / "docs"
FPS = 10


def target_rect(ui, target) -> QRect:
    """表格的儲存格座標是相對於 viewport，按鈕等元件則用自己的座標。"""
    if isinstance(target, QTableWidgetItem):
        table = target.tableWidget()
        return table.visualItemRect(target).translated(table.viewport().mapTo(ui, QPoint()))
    return target.rect().translated(target.mapTo(ui, QPoint()))


def capture(
    ui, cursor: QPointF | None = None, highlight: QRect | None = None, opacity: float = 1.0
) -> QPixmap:
    frame = ui.grab()
    if cursor is None:
        return frame

    # 只在錄下的畫面加上游標和點擊效果，不移動系統滑鼠。
    with QPainter(frame) as painter:
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        if highlight is not None:
            painter.setOpacity(opacity)
            for color, width in (("white", 5), (TWITCH_PURPLE, 3)):
                painter.setPen(QPen(QColor(color), width))
                painter.drawRoundedRect(highlight.adjusted(-2, -2, 2, 2), 6, 6)
            painter.setOpacity(1)
        painter.translate(cursor)
        painter.setPen(QPen(QColor("white"), 2))
        painter.setBrush(QColor("#211534"))
        arrow = [(0, 0), (1, 23), (7, 17), (12, 27), (17, 24), (12, 15), (20, 14)]
        painter.drawPolygon(QPolygonF([QPointF(x, y) for x, y in arrow]))
    return frame


def storyboard(ui) -> Iterator[QPixmap]:
    """每次計時器觸發只前進一格，讓較慢的電腦也能錄出相同的節奏。"""
    cursor = QPointF(230, 30)

    def click(target, action=None, pause=1.2) -> Iterator[QPixmap]:
        nonlocal cursor
        rect = target_rect(ui, target)
        x = rect.left() + 10 if target is ui.chk_gift else rect.right() - 12
        end = QPointF(x, rect.bottom() - 7)
        for step in range(1, 6):
            t = step / 5
            yield capture(ui, cursor + (end - cursor) * (t * t * (3 - 2 * t)))
        cursor = end
        yield capture(ui, cursor, rect, 0.5)
        # 先保留按下時的畫面，讓 Qt 在下一格前完成排版（尤其是切換語言時）。
        pressed = capture(ui, cursor, rect)
        if action is None:
            target.click()
        else:
            action()
        yield pressed
        updated = target_rect(ui, target)
        cursor += QPointF(updated.bottomRight() - rect.bottomRight())
        for step in range(round(pause * FPS)):
            if step < 6:
                yield capture(ui, cursor, updated, min(1, (6 - step) / 4))
            else:
                yield capture(ui, cursor)

    for _ in range(round(1.5 * FPS)):
        yield capture(ui)

    with patch.object(
        QFileDialog, "getOpenFileName", return_value=(str(EXAMPLES / "mock-subscribers.csv"), "")
    ):
        yield from click(ui.btn_load_subs, pause=1.8)
    yield from click(ui.spin_rate_3, lambda: ui.spin_rate_3.setValue(2))
    yield from click(ui.spin_gift_months, lambda: ui.spin_gift_months.setValue(3))
    yield from click(ui.chk_gift, pause=1.5)
    rate = ui.table_ranges.item(3, COL_RATE)
    yield from click(rate, lambda: rate.setText("1.5"))

    with patch.object(
        QFileDialog, "getOpenFileName", return_value=(str(EXAMPLES / "mock-prizes.txt"), "")
    ):
        yield from click(ui.btn_prize_load, pause=1.6)
    prizes = ui.table_prizes
    yield from click(prizes.item(3, 0), lambda: prizes.selectRow(3))
    yield from click(ui.btn_draw, pause=1.9)
    yield from click(ui.btn_draw_all, pause=2)

    winners = ui.table_winners
    yield from click(winners.item(0, 1), lambda: winners.selectRow(0), pause=1)
    yield from click(ui.btn_donate, pause=1.7)
    yield from click(winners.item(1, 1), lambda: winners.selectRow(1), pause=1)
    yield from click(ui.btn_redraw, pause=1.8)

    # 從抽完後仍可參加的名單挑一筆，確保搜尋成功且會捲動到結果。
    model = ui.table_subs.model()
    username = model.item(model.rowCount() // 2, 0).text()
    yield from click(ui.edit_search, ui.edit_search.setFocus, pause=0.4)
    for char in username:
        ui.edit_search.insert(char)
        yield capture(ui, cursor)
    yield from click(ui.btn_search, pause=1.9)

    theme, language = ui.combo_theme, ui.combo_language
    yield from click(theme, lambda: theme.setCurrentIndex(theme.findData("dark")), pause=1.8)
    yield from click(
        language, lambda: language.setCurrentIndex(language.findData(i18n.EN)), pause=1.8
    )
    yield from click(
        language, lambda: language.setCurrentIndex(language.findData(i18n.JA)), pause=2.3
    )


def record(tmp: Path) -> int:
    app = QApplication([])
    store = QSettings(str(tmp / "settings.ini"), QSettings.Format.IniFormat)
    store.setValue("language", i18n.ZH_TW)
    store.setValue("theme", "light")
    window = MainWindow(store)
    ui = window.ui
    ui.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen)
    ui.resize(1280, 800)
    ui.splitter_left.setSizes([430, 330])
    ui.show()
    frames = storyboard(ui)
    count = 0

    def tick() -> None:
        nonlocal count
        try:
            frame = next(frames)
            if not frame.save(str(tmp / f"{count:04d}.png")):
                raise OSError(f"無法寫入第 {count} 格")
            count += 1
        except StopIteration:
            app.quit()
        except Exception:
            traceback.print_exc()
            app.exit(1)

    timer = QTimer()
    timer.timeout.connect(tick)
    timer.start(1000 // FPS)
    QTimer.singleShot(120_000, lambda: app.exit(1))
    if app.exec():
        raise RuntimeError("錄製失敗或逾時")
    ui.close()
    store.sync()
    return count


def encode(tmp: Path) -> None:
    # 兩個格式都從原始畫面編碼。GIF 共用一組色盤，避免靜止的文字閃爍。
    ffmpeg = [get_ffmpeg_exe(), "-v", "error", "-framerate", str(FPS), "-i", "%04d.png"]
    scale = "scale=960:-1:flags=lanczos"
    mp4 = ["-c:v", "libx264", "-crf", "14", "-pix_fmt", "yuv420p", "-movflags", "+faststart"]
    palette = ["-vf", f"{scale},palettegen", "-frames:v", "1", "palette.png"]
    gif = ["-i", "palette.png", "-lavfi", f"{scale}[s];[s][1:v]paletteuse=dither=none"]
    subprocess.run([*ffmpeg, *mp4, "demo.mp4", *palette], cwd=tmp, check=True, timeout=120)
    subprocess.run([*ffmpeg, *gif, "-loop", "0", "demo.gif"], cwd=tmp, check=True, timeout=120)
    for name in ("demo.mp4", "demo.gif"):
        (tmp / name).replace(DOCS / name)
        print(f"saved docs/{name} ({(DOCS / name).stat().st_size:,} bytes)")


def main() -> None:
    with tempfile.TemporaryDirectory(dir=ROOT) as folder:
        tmp = Path(folder)
        count = record(tmp)
        print(f"recorded {count} frames ({count / FPS:.1f} s)")
        encode(tmp)


if __name__ == "__main__":
    main()

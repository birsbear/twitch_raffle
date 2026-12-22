"""PySide6 主視窗：只負責 UI 事件與顯示，抽獎規則都在 raffle.py。"""

from __future__ import annotations

import sys
from collections.abc import Sequence
from pathlib import Path

from PySide6.QtCore import QFile, QSettings, Qt
from PySide6.QtGui import QGuiApplication, QIcon, QStandardItem, QStandardItemModel
from PySide6.QtUiTools import QUiLoader
from PySide6.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QFileDialog,
    QHeaderView,
    QMessageBox,
    QTableView,
    QTableWidget,
    QTableWidgetItem,
    QWidget,
)

from .loader import SubscriberFileError, exclude_user, guess_broadcaster, load_subscribers
from .models import TIERS, MonthField, MonthRange, Prize, Subscriber, Winner
from .prizes import PrizeFileError, load_prizes, save_winners
from .raffle import DEFAULT_MONTH_RANGES, Entry, RaffleSettings, draw, eligible_entries

PACKAGE_DIR = Path(__file__).resolve().parent
UI_FILE = PACKAGE_DIR / "ui" / "main_window.ui"
ICON_FILE = PACKAGE_DIR / "resources" / "icon.ico"

MAX_MONTH = 200  # 最後一個月數區段的上限
COL_ENABLED, COL_START, COL_END, COL_RATE = range(4)

TWITCH_PURPLE = "#9146FF"
TWITCH_PURPLE_TEXT = "#A970FF"  # 文字用，在淺色與深色背景上都清楚
CELL_PADDING = 24
BANNER_HINT = "選好獎品後按「分子滾出來」"
STYLE_SHEET = f"""
QPushButton#btn_draw, QPushButton#btn_draw_all {{
    background-color: {TWITCH_PURPLE};
    color: white;
    border: none;
    border-radius: 6px;
    padding: 8px 18px;
    font-weight: bold;
}}
QPushButton#btn_draw:hover, QPushButton#btn_draw_all:hover {{ background-color: #772CE8; }}
QPushButton#btn_draw:pressed, QPushButton#btn_draw_all:pressed {{ background-color: #5C16C5; }}
QPushButton#btn_draw:disabled, QPushButton#btn_draw_all:disabled {{
    background-color: rgba(145, 70, 255, 70);
    color: rgba(255, 255, 255, 150);
}}
QLabel#label_last_winner {{ color: palette(placeholder-text); padding: 4px; }}
QLabel#label_last_winner[winner="true"] {{
    color: {TWITCH_PURPLE_TEXT};
    font-size: 18pt;
    font-weight: bold;
}}
QLabel#label_sub_count {{ color: palette(placeholder-text); }}
"""


SETTINGS_ORG, SETTINGS_APP = "twitch_raffle", "TwitchRaffle"
THEMES = {  # 設定值 -> (顯示名稱, Qt 色彩配置；None 代表跟隨系統)
    "system": ("跟隨系統", None),
    "light": ("淺色", Qt.ColorScheme.Light),
    "dark": ("深色", Qt.ColorScheme.Dark),
}


def apply_theme(key: str) -> None:
    hints = QGuiApplication.styleHints()
    scheme = THEMES.get(key, THEMES["system"])[1]
    if scheme is None:
        hints.unsetColorScheme()
    else:
        hints.setColorScheme(scheme)
    refresh_style()


def refresh_style() -> None:
    """重新套用目前的樣式，讓已建立的元件改用新配色的 palette。

    Qt 只在元件建立時計算 palette，切換深淺色後不重新套用的話，
    表格底色和部分文字會停留在舊配色（例如深色背景上出現黑字）。
    """
    app = QApplication.instance()
    if isinstance(app, QApplication):
        app.setStyle(app.style().name())


def load_ui(path: Path) -> QWidget:
    ui_file = QFile(str(path))
    if not ui_file.open(QFile.OpenModeFlag.ReadOnly):
        raise RuntimeError(f"無法開啟介面檔：{path}")
    try:
        widget = QUiLoader().load(ui_file)
    finally:
        ui_file.close()
    if widget is None:
        raise RuntimeError(f"無法載入介面檔：{path}")
    return widget


def _to_float(text: str, default: float = 0.0) -> float:
    try:
        return float(text)
    except ValueError:
        return default


def _to_int(text: str) -> int | None:
    try:
        return int(text.strip())
    except ValueError:
        return None


def _fit_columns(table: QTableView) -> None:
    """非伸縮欄位依目前內容調整寬度（ResizeToContents 在資料更新後不一定會重算）。"""
    header = table.horizontalHeader()
    for col in range(header.count()):
        if header.sectionResizeMode(col) != QHeaderView.ResizeMode.Stretch:
            table.resizeColumnToContents(col)
            # Windows 11 樣式的儲存格內距比 sizeHint 大，不補的話文字會被截成「Ti...」
            table.setColumnWidth(col, table.columnWidth(col) + CELL_PADDING)


def _no_args(fn):
    """把需要零參數的函式包成可接任何 signal 的 slot（忽略 signal 傳來的參數）。"""
    return lambda *_: fn()


def _setup_table(
    table: QTableView,
    headers: Sequence[str],
    stretch: Sequence[int],
    *,
    editable: bool = False,
) -> None:
    """統一表格外觀：整列選取、交錯底色；stretch 中的欄位隨視窗伸縮，其他欄位依內容寬度。"""
    if isinstance(table, QTableWidget):
        table.setColumnCount(len(headers))
        table.setHorizontalHeaderLabels(list(headers))
    table.setAlternatingRowColors(True)
    table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
    table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
    if not editable:
        table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
    table.verticalHeader().setDefaultSectionSize(26)
    header = table.horizontalHeader()
    header.setHighlightSections(False)
    for col in range(len(headers)):
        mode = (
            QHeaderView.ResizeMode.Stretch if col in stretch else QHeaderView.ResizeMode.Interactive
        )
        header.setSectionResizeMode(col, mode)


class MainWindow:
    def __init__(self, settings_store: QSettings | None = None) -> None:
        # 只存在本機（Windows 為登錄檔），目前只記主題
        self._store = settings_store or QSettings(SETTINGS_ORG, SETTINGS_APP)
        self.ui = load_ui(UI_FILE)
        self.ui.setStyleSheet(STYLE_SHEET)
        if ICON_FILE.exists():
            self.ui.setWindowIcon(QIcon(str(ICON_FILE)))

        self._subscribers: list[Subscriber] = []  # 匯入的完整名單
        self._drawn: set[str] = set()  # 已中獎帳號（casefold），不再參加抽獎
        self._winners: list[Winner] = []
        self._prizes: list[Prize] = []
        self._last_dir = str(Path.home())

        ui = self.ui
        self._tier_checks = {1: ui.chk_tier_1, 2: ui.chk_tier_2, 3: ui.chk_tier_3}
        self._tier_rates = {1: ui.spin_rate_1, 2: ui.spin_rate_2, 3: ui.spin_rate_3}

        self._setup_widgets()
        self._setup_theme()
        self._connect_signals()
        self._set_month_ranges(DEFAULT_MONTH_RANGES)
        self._update_actions()

    def show(self) -> None:
        self.ui.show()

    # ------------------------------------------------------------------ 初始化

    def _setup_widgets(self) -> None:
        ui = self.ui

        # 左右欄寬度比例 5:6；左欄名單:獎品 = 3:2；右欄設定區維持最小高度，其餘給中獎名單
        ui.splitter_main.setStretchFactor(0, 5)
        ui.splitter_main.setStretchFactor(1, 6)
        ui.splitter_main.setSizes([520, 640])
        ui.splitter_left.setStretchFactor(0, 3)
        ui.splitter_left.setStretchFactor(1, 2)
        ui.splitter_right.setStretchFactor(0, 0)
        ui.splitter_right.setStretchFactor(1, 1)

        sub_headers = ["ID", "月份", "層級", "類別"]
        self._sub_model = QStandardItemModel(0, len(sub_headers), ui.table_subs)
        self._sub_model.setHorizontalHeaderLabels(sub_headers)
        ui.table_subs.setModel(self._sub_model)
        _setup_table(ui.table_subs, sub_headers, stretch=[0])

        _setup_table(ui.table_prizes, ["獎品", "數量"], stretch=[0])
        _setup_table(ui.table_winners, ["獎項", "中獎者", "層級", "訂閱時間"], stretch=[0, 1])
        _setup_table(
            ui.table_ranges, ["", "開始月份", "結束月份", "倍率"], stretch=[1, 2, 3], editable=True
        )
        ui.table_ranges.verticalHeader().setVisible(False)
        ui.table_ranges.setSelectionMode(QAbstractItemView.SelectionMode.NoSelection)

    def _setup_theme(self) -> None:
        combo = self.ui.combo_theme
        for key, (label, _) in THEMES.items():
            combo.addItem(label, key)
        saved = str(self._store.value("theme", "system"))
        combo.setCurrentIndex(max(combo.findData(saved), 0))
        apply_theme(combo.currentData())
        combo.currentIndexChanged.connect(_no_args(self._on_theme_changed))
        # 「跟隨系統」時，Windows 切換深淺色也要跟著更新
        QGuiApplication.styleHints().colorSchemeChanged.connect(_no_args(refresh_style))

    def _on_theme_changed(self) -> None:
        key = self.ui.combo_theme.currentData()
        self._store.setValue("theme", key)
        apply_theme(key)

    def _connect_signals(self) -> None:
        ui = self.ui
        # 訂閱層級
        ui.btn_tier_all.clicked.connect(_no_args(self._select_all_tiers))
        ui.btn_tier_reset.clicked.connect(_no_args(self._reset_tier_rates))
        for check in self._tier_checks.values():
            check.toggled.connect(_no_args(self.refresh))
        ui.chk_free_trial.toggled.connect(_no_args(self.refresh))
        ui.chk_gift.toggled.connect(_no_args(self.refresh))
        ui.spin_gift_months.valueChanged.connect(_no_args(self.refresh))

        # 訂閱月數區段
        ui.btn_range_default.clicked.connect(
            _no_args(lambda: self._set_month_ranges(DEFAULT_MONTH_RANGES))
        )
        ui.btn_range_add.clicked.connect(_no_args(self._add_month_range))
        ui.btn_range_del.clicked.connect(_no_args(self._delete_month_range))
        ui.btn_range_all.clicked.connect(_no_args(self._enable_all_month_ranges))
        ui.table_ranges.cellChanged.connect(self._on_month_cell_changed)

        # 訂閱名單
        ui.btn_load_subs.clicked.connect(_no_args(self._open_subscribers))
        ui.edit_broadcaster.editingFinished.connect(_no_args(self.refresh))
        ui.radio_tenure.toggled.connect(_no_args(self.refresh))

        # 獎品
        ui.btn_prize_add.clicked.connect(_no_args(self._add_prize))
        ui.edit_prize_name.returnPressed.connect(_no_args(self._add_prize))
        ui.btn_prize_load.clicked.connect(_no_args(self._open_prizes))
        ui.table_prizes.itemSelectionChanged.connect(_no_args(self._update_actions))

        # 抽獎與中獎名單
        ui.btn_draw.clicked.connect(_no_args(self._draw_once))
        ui.btn_draw_all.clicked.connect(_no_args(self._draw_all_of_prize))
        ui.btn_winners_clear.clicked.connect(_no_args(self._clear_winners))
        ui.btn_winners_save.clicked.connect(_no_args(self._save_winners))

    # ------------------------------------------------------------- 抽獎設定

    def settings(self) -> RaffleSettings:
        ui = self.ui
        return RaffleSettings(
            tier_enabled={t: self._tier_checks[t].isChecked() for t in TIERS},
            tier_rates={t: self._tier_rates[t].value() for t in TIERS},
            month_ranges=self._month_ranges(),
            month_field=MonthField.STREAK if ui.radio_streak.isChecked() else MonthField.TENURE,
            exclude_gift=ui.chk_gift.isChecked(),
            gift_min_months=ui.spin_gift_months.value(),
            exclude_free_trial=ui.chk_free_trial.isChecked(),
        )

    def _pool(self) -> list[Subscriber]:
        """目前可參加抽獎的人：排除實況主與已中獎者。"""
        pool = exclude_user(self._subscribers, self.ui.edit_broadcaster.text())
        return [s for s in pool if s.username.casefold() not in self._drawn]

    def refresh(self) -> None:
        if not self._subscribers:
            return
        entries = eligible_entries(self._pool(), self.settings())
        self._render_subscribers(entries)
        drawable = sum(1 for e in entries if e.weight > 0)
        self.ui.label_sub_count.setText(f"可抽獎 {drawable} 人／名單 {len(self._subscribers)} 筆")

    def _render_subscribers(self, entries: Sequence[Entry]) -> None:
        model = self._sub_model
        model.removeRows(0, model.rowCount())
        for e in entries:
            s = e.subscriber
            row = [s.username, f"{e.months} months", s.tier_label, s.sub_type]
            model.appendRow([QStandardItem(text) for text in row])
        _fit_columns(self.ui.table_subs)

    def _select_all_tiers(self) -> None:
        for check in self._tier_checks.values():
            check.setChecked(True)

    def _reset_tier_rates(self) -> None:
        for spin in self._tier_rates.values():
            spin.setValue(1.0)

    def _show_banner(self, text: str, *, winner: bool) -> None:
        label = self.ui.label_last_winner
        label.setText(text)
        label.setProperty("winner", winner)
        label.style().unpolish(label)  # 讓樣式表依新的屬性重新套用
        label.style().polish(label)

    def _update_actions(self) -> None:
        """依目前狀態啟用或停用按鈕。"""
        can_draw = bool(self._subscribers) and self._selected_prize_row() != -1
        self.ui.btn_draw.setEnabled(can_draw)
        self.ui.btn_draw_all.setEnabled(can_draw)
        self.ui.btn_winners_save.setEnabled(bool(self._winners))
        self.ui.btn_winners_clear.setEnabled(bool(self._winners))

    # ------------------------------------------------------------- 月數區段表格

    def _month_ranges(self) -> list[MonthRange]:
        table = self.ui.table_ranges
        ranges = []
        for row in range(table.rowCount()):
            start = _to_int(self._cell_text(row, COL_START))
            end = _to_int(self._cell_text(row, COL_END))
            if start is None or end is None:
                continue
            enabled = table.item(row, COL_ENABLED).checkState() == Qt.CheckState.Checked
            rate = _to_float(self._cell_text(row, COL_RATE))
            ranges.append(MonthRange(start, end, rate, enabled))
        return ranges

    def _cell_text(self, row: int, col: int) -> str:
        item = self.ui.table_ranges.item(row, col)
        return item.text() if item else ""

    def _set_row(self, row, start=None, end=None, rate=None, enabled=None) -> None:
        """設定區段表格的一列；參數為 None 的欄位保持原值（新列則用預設值）。"""
        table = self.ui.table_ranges
        table.blockSignals(True)
        try:
            if table.item(row, COL_ENABLED) is None:
                item = QTableWidgetItem()
                item.setFlags(Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsUserCheckable)
                item.setCheckState(Qt.CheckState.Checked)
                table.setItem(row, COL_ENABLED, item)
                for col, text in ((COL_START, ""), (COL_END, ""), (COL_RATE, "1.0")):
                    cell = QTableWidgetItem(text)
                    cell.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                    table.setItem(row, col, cell)
            if enabled is not None:
                state = Qt.CheckState.Checked if enabled else Qt.CheckState.Unchecked
                table.item(row, COL_ENABLED).setCheckState(state)
            for col, value in ((COL_START, start), (COL_END, end), (COL_RATE, rate)):
                if value is not None:
                    table.item(row, col).setText(str(value))
        finally:
            table.blockSignals(False)

    def _set_month_ranges(self, ranges) -> None:
        table = self.ui.table_ranges
        table.setRowCount(0)
        table.setRowCount(len(ranges))
        for row, r in enumerate(ranges):
            self._set_row(row, r.start, r.end, r.rate, r.enabled)
        _fit_columns(table)
        self.refresh()

    def _add_month_range(self) -> None:
        """把最後一個區段切成 3 個月，後面接一個新區段到上限。"""
        table = self.ui.table_ranges
        last = table.rowCount() - 1
        start = _to_int(self._cell_text(last, COL_START))
        if start is None:
            return
        split_end = start + 2
        if split_end + 1 > MAX_MONTH:
            QMessageBox.information(self.ui, "無法新增", f"最後一個區段已經不到 {MAX_MONTH} 個月")
            return
        self._set_row(last, end=split_end)
        table.insertRow(last + 1)
        self._set_row(last + 1, split_end + 1, MAX_MONTH, 1.0, True)
        self.refresh()

    def _delete_month_range(self) -> None:
        table = self.ui.table_ranges
        rows = table.rowCount()
        if rows <= 1:
            QMessageBox.information(self.ui, "錯誤", "再刪乾脆別抽獎啦~~~")
            return
        table.removeRow(rows - 1)
        self._set_row(rows - 2, end=MAX_MONTH)
        self.refresh()

    def _enable_all_month_ranges(self) -> None:
        for row in range(self.ui.table_ranges.rowCount()):
            self._set_row(row, enabled=True)
        self.refresh()

    def _on_month_cell_changed(self, row: int, col: int) -> None:
        """修改區段邊界時，自動調整相鄰區段讓區段保持連續。"""
        last = self.ui.table_ranges.rowCount() - 1
        value = _to_int(self._cell_text(row, col))
        if value is not None:
            if col == COL_START and row > 0:
                self._set_row(row - 1, end=value - 1)
            elif col == COL_END and row < last:
                self._set_row(row + 1, start=value + 1)
        self.refresh()

    # ------------------------------------------------------------- 訂閱名單

    def _open_subscribers(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self.ui, "開啟訂閱者名單", self._last_dir, "訂閱者名單 (*.csv)"
        )
        if not path:
            return
        self._last_dir = str(Path(path).parent)
        try:
            subscribers = load_subscribers(path)
        except (SubscriberFileError, OSError, UnicodeDecodeError) as e:
            QMessageBox.warning(self.ui, "讀取失敗", f"無法讀取訂閱者名單：\n{e}")
            return
        self._subscribers = subscribers
        self._drawn.clear()
        self.ui.edit_broadcaster.setText(guess_broadcaster(subscribers) or "")
        self.ui.radio_tenure.setChecked(True)
        self.refresh()
        self._update_actions()

    # ------------------------------------------------------------- 獎品

    def _render_prizes(self, select_row: int = -1) -> None:
        table = self.ui.table_prizes
        table.setRowCount(len(self._prizes))
        for row, p in enumerate(self._prizes):
            table.setItem(row, 0, QTableWidgetItem(p.name))
            count = QTableWidgetItem(str(p.count))
            count.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            table.setItem(row, 1, count)
        _fit_columns(table)
        if 0 <= select_row < len(self._prizes):
            self._select_prize(select_row)
        else:
            table.clearSelection()
        self._update_actions()

    def _select_prize(self, row: int) -> None:
        self.ui.table_prizes.selectRow(row)

    def _selected_prize_row(self) -> int:
        rows = self.ui.table_prizes.selectionModel().selectedRows()
        if not rows:
            return -1
        row = rows[0].row()
        return row if 0 <= row < len(self._prizes) else -1

    def _add_prize(self) -> None:
        name = self.ui.edit_prize_name.text().strip()
        if not name:
            return
        self._prizes.append(Prize(name, self.ui.spin_prize_count.value()))
        self.ui.edit_prize_name.clear()
        self.ui.spin_prize_count.setValue(1)
        selected = self._selected_prize_row()
        self._render_prizes(selected if selected != -1 else len(self._prizes) - 1)

    def _open_prizes(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self.ui, "開啟獎品清單", self._last_dir, "Text File (*.txt)"
        )
        if not path:
            return
        self._last_dir = str(Path(path).parent)
        try:
            self._prizes = load_prizes(path)
        except (PrizeFileError, OSError, UnicodeDecodeError) as e:
            QMessageBox.warning(self.ui, "讀取失敗", f"無法讀取獎品清單：\n{e}")
            return
        self._render_prizes(0)

    # ------------------------------------------------------------- 抽獎

    def _draw_once(self) -> bool:
        """抽出目前選取獎項的一位得獎者。成功回傳 True。"""
        row = self._selected_prize_row()
        if row == -1 or not self._subscribers:
            return False

        entry = draw(eligible_entries(self._pool(), self.settings()))
        if entry is None:
            QMessageBox.information(self.ui, "提示", "沒有可以抽獎的訂閱者了（或倍率都是 0）")
            return False

        prize = self._prizes[row]
        sub = entry.subscriber
        self._winners.append(Winner(prize.name, sub.username, sub.tier, entry.months))
        self._drawn.add(sub.username.casefold())
        self._show_banner(f"🎉 {sub.username} 抽中 {prize.name}", winner=True)

        if prize.count > 1:
            self._prizes[row] = Prize(prize.name, prize.count - 1)
        else:
            del self._prizes[row]
        self._render_prizes(row)
        self._render_winners()
        self.refresh()
        return True

    def _draw_all_of_prize(self) -> None:
        row = self._selected_prize_row()
        if row == -1:
            return
        # 每抽一次數量減一，抽完最後一個時獎項會從清單移除，所以剛好抽 count 次
        for _ in range(self._prizes[row].count):
            if not self._draw_once():
                break

    # ------------------------------------------------------------- 中獎名單

    def _render_winners(self) -> None:
        table = self.ui.table_winners
        table.setRowCount(len(self._winners))
        for row, w in enumerate(self._winners):
            values = (w.prize, w.username, w.tier_label, w.months_label)
            for col, text in enumerate(values):
                table.setItem(row, col, QTableWidgetItem(text))
        _fit_columns(table)
        table.scrollToBottom()
        self._update_actions()

    def _clear_winners(self) -> None:
        """清除中獎名單，已中獎的人重新回到抽獎名單。"""
        self._winners.clear()
        self._drawn.clear()
        self._show_banner(BANNER_HINT, winner=False)
        self._render_winners()
        self.refresh()

    def _save_winners(self) -> None:
        csv_filter, txt_filter = "CSV File (*.csv)", "Text File (*.txt)"
        path, selected = QFileDialog.getSaveFileName(
            self.ui, "儲存中獎名單", self._last_dir, f"{csv_filter};;{txt_filter}"
        )
        if not path:
            return
        target = Path(path)
        if target.suffix.lower() not in (".csv", ".txt"):
            target = target.with_name(target.name + (".txt" if selected == txt_filter else ".csv"))
        self._last_dir = str(target.parent)
        try:
            save_winners(target, self._winners)
        except OSError as e:
            QMessageBox.warning(self.ui, "存檔失敗", f"無法儲存檔案：\n{e}")
            return
        QMessageBox.information(self.ui, "成功", "存檔成功")


def main() -> int:
    app = QApplication(sys.argv)
    window = MainWindow()
    window.show()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())

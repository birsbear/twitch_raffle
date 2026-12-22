"""PySide6 主視窗：只負責 UI 事件與顯示，抽獎規則都在 raffle.py。"""

from __future__ import annotations

import sys
from pathlib import Path

from PySide6.QtCore import QFile, QItemSelectionModel, QStringListModel, Qt
from PySide6.QtGui import QDoubleValidator, QIcon, QIntValidator, QStandardItem, QStandardItemModel
from PySide6.QtUiTools import QUiLoader
from PySide6.QtWidgets import (
    QApplication,
    QFileDialog,
    QHeaderView,
    QMessageBox,
    QTableWidgetItem,
    QWidget,
)

from .loader import SubscriberFileError, exclude_user, guess_broadcaster, load_subscribers
from .models import TIERS, MonthField, MonthRange, Prize, Subscriber, Winner
from .prizes import PrizeFileError, load_prizes, save_winners
from .raffle import DEFAULT_MONTH_RANGES, RaffleSettings, draw, eligible_entries

PACKAGE_DIR = Path(__file__).resolve().parent
UI_FILE = PACKAGE_DIR / "ui" / "main_window.ui"
ICON_FILE = PACKAGE_DIR / "resources" / "icon.ico"

MAX_MONTH = 200  # 最後一個月數區段的上限
COL_ENABLED, COL_START, COL_END, COL_RATE = range(4)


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


def _no_args(fn):
    """把需要零參數的函式包成可接任何 signal 的 slot（忽略 signal 傳來的參數）。"""
    return lambda *_: fn()


class MainWindow:
    def __init__(self) -> None:
        self.ui = load_ui(UI_FILE)
        if ICON_FILE.exists():
            self.ui.setWindowIcon(QIcon(str(ICON_FILE)))

        self._subscribers: list[Subscriber] = []  # 匯入的完整名單
        self._drawn: set[str] = set()  # 已中獎帳號（casefold），不再參加抽獎
        self._winners: list[Winner] = []
        self._prizes: list[Prize] = []
        self._last_dir = str(Path.home())

        self._tier_checks = {1: self.ui.checkBox_1, 2: self.ui.checkBox_2, 3: self.ui.checkBox_3}
        self._tier_rates = {1: self.ui.lineEdit_1, 2: self.ui.lineEdit_2, 3: self.ui.lineEdit_3}

        self._setup_widgets()
        self._connect_signals()
        self._set_month_ranges(DEFAULT_MONTH_RANGES)

    def show(self) -> None:
        self.ui.show()

    # ------------------------------------------------------------------ 初始化

    def _setup_widgets(self) -> None:
        ui = self.ui
        for edit in self._tier_rates.values():
            edit.setValidator(QDoubleValidator(0.0, 1e6, 4, edit))
        ui.new_award_n.setValidator(QIntValidator(1, 1_000_000, ui.new_award_n))
        ui.gift_month.setValidator(QIntValidator(0, 10_000, ui.gift_month))

        header = ui.time_group.horizontalHeader()
        header.setStretchLastSection(True)
        header.setSectionResizeMode(COL_ENABLED, QHeaderView.ResizeMode.ResizeToContents)

        self._sub_model = QStandardItemModel(ui.sub_list)
        ui.sub_list.setModel(self._sub_model)
        ui.sub_list.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self._render_subscribers([])

        self._prize_names = QStringListModel(ui.award_list_n)
        self._prize_counts = QStringListModel(ui.award_list_c)
        ui.award_list_n.setModel(self._prize_names)
        ui.award_list_c.setModel(self._prize_counts)

    def _connect_signals(self) -> None:
        ui = self.ui
        # 訂閱層級
        ui.tier_all.clicked.connect(_no_args(self._select_all_tiers))
        ui.tier_reset.clicked.connect(_no_args(self._reset_tier_rates))
        for check in self._tier_checks.values():
            check.stateChanged.connect(_no_args(self.refresh))
        ui.check_gift.stateChanged.connect(_no_args(self.refresh))
        ui.gift_month.textChanged.connect(_no_args(self.refresh))
        ui.check_free_trial.stateChanged.connect(_no_args(self.refresh))

        # 訂閱月數區段
        ui.init_time.clicked.connect(lambda: self._set_month_ranges(DEFAULT_MONTH_RANGES))
        ui.add_time.clicked.connect(_no_args(self._add_month_range))
        ui.del_time.clicked.connect(_no_args(self._delete_month_range))
        ui.time_all.clicked.connect(_no_args(self._enable_all_month_ranges))
        ui.time_group.cellChanged.connect(self._on_month_cell_changed)

        # 訂閱名單
        ui.load_sub.clicked.connect(_no_args(self._open_subscribers))
        ui.streamer_name.editingFinished.connect(_no_args(self.refresh))
        ui.tenure.toggled.connect(_no_args(self.refresh))

        # 獎品
        ui.add_award.clicked.connect(_no_args(self._add_prize))
        ui.load_award.clicked.connect(_no_args(self._open_prizes))
        ui.award_list_n.clicked.connect(lambda index: self._select_prize(index.row()))
        ui.award_list_c.clicked.connect(lambda index: self._select_prize(index.row()))

        # 抽獎與中獎名單
        ui.awarder_out.clicked.connect(_no_args(self._draw_once))
        ui.awarder_out_all.clicked.connect(_no_args(self._draw_all_of_prize))
        ui.clear_awarder.clicked.connect(_no_args(self._clear_winners))
        ui.save_awarder.clicked.connect(_no_args(self._save_winners))

    # ------------------------------------------------------------- 抽獎設定

    def settings(self) -> RaffleSettings:
        ui = self.ui
        return RaffleSettings(
            tier_enabled={t: self._tier_checks[t].isChecked() for t in TIERS},
            tier_rates={t: _to_float(self._tier_rates[t].text()) for t in TIERS},
            month_ranges=self._month_ranges(),
            month_field=MonthField.STREAK if ui.streak.isChecked() else MonthField.TENURE,
            exclude_gift=ui.check_gift.isChecked(),
            gift_min_months=_to_int(ui.gift_month.text()) or 0,
            exclude_free_trial=ui.check_free_trial.isChecked(),
        )

    def _pool(self) -> list[Subscriber]:
        """目前可參加抽獎的人：排除實況主與已中獎者。"""
        pool = exclude_user(self._subscribers, self.ui.streamer_name.text())
        return [s for s in pool if s.username.casefold() not in self._drawn]

    def refresh(self) -> None:
        if not self._subscribers:
            return
        self._render_subscribers(eligible_entries(self._pool(), self.settings()))

    def _render_subscribers(self, entries) -> None:
        model = self._sub_model
        model.clear()
        model.setHorizontalHeaderLabels(["ID", "月份", "層級", "類別"])
        for e in entries:
            s = e.subscriber
            row = [s.username, f"{e.months} months", s.tier_label, s.sub_type]
            model.appendRow([QStandardItem(text) for text in row])

    def _select_all_tiers(self) -> None:
        for check in self._tier_checks.values():
            check.setChecked(True)

    def _reset_tier_rates(self) -> None:
        for edit in self._tier_rates.values():
            edit.setText("1.0")

    # ------------------------------------------------------------- 月數區段表格

    def _month_ranges(self) -> list[MonthRange]:
        table = self.ui.time_group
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
        item = self.ui.time_group.item(row, col)
        return item.text() if item else ""

    def _set_row(self, row, start=None, end=None, rate=None, enabled=None) -> None:
        """設定區段表格的一列；參數為 None 的欄位保持原值（新列則用預設值）。"""
        table = self.ui.time_group
        table.blockSignals(True)
        try:
            if table.item(row, COL_ENABLED) is None:
                item = QTableWidgetItem()
                item.setCheckState(Qt.CheckState.Checked)
                table.setItem(row, COL_ENABLED, item)
                for col, text in ((COL_START, ""), (COL_END, ""), (COL_RATE, "1.0")):
                    table.setItem(row, col, QTableWidgetItem(text))
            table.setVerticalHeaderItem(row, QTableWidgetItem(str(row + 1)))
            if enabled is not None:
                state = Qt.CheckState.Checked if enabled else Qt.CheckState.Unchecked
                table.item(row, COL_ENABLED).setCheckState(state)
            for col, value in ((COL_START, start), (COL_END, end), (COL_RATE, rate)):
                if value is not None:
                    table.item(row, col).setText(str(value))
        finally:
            table.blockSignals(False)

    def _set_month_ranges(self, ranges) -> None:
        table = self.ui.time_group
        table.setRowCount(0)
        table.setRowCount(len(ranges))
        for row, r in enumerate(ranges):
            self._set_row(row, r.start, r.end, r.rate, r.enabled)
        self.refresh()

    def _add_month_range(self) -> None:
        """把最後一個區段切成 3 個月，後面接一個新區段到上限。"""
        table = self.ui.time_group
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
        table = self.ui.time_group
        rows = table.rowCount()
        if rows <= 1:
            QMessageBox.information(self.ui, "錯誤", "再刪乾脆別抽獎啦~~~")
            return
        table.removeRow(rows - 1)
        self._set_row(rows - 2, end=MAX_MONTH)
        self.refresh()

    def _enable_all_month_ranges(self) -> None:
        for row in range(self.ui.time_group.rowCount()):
            self._set_row(row, enabled=True)
        self.refresh()

    def _on_month_cell_changed(self, row: int, col: int) -> None:
        """修改區段邊界時，自動調整相鄰區段讓區段保持連續。"""
        last = self.ui.time_group.rowCount() - 1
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
        self.ui.streamer_name.setText(guess_broadcaster(subscribers) or "")
        self.ui.tenure.setChecked(True)
        self.refresh()

    # ------------------------------------------------------------- 獎品

    def _render_prizes(self, select_row: int = -1) -> None:
        self._prize_names.setStringList([p.name for p in self._prizes])
        self._prize_counts.setStringList([str(p.count) for p in self._prizes])
        if 0 <= select_row < len(self._prizes):
            self._select_prize(select_row)

    def _select_prize(self, row: int) -> None:
        for view, model in (
            (self.ui.award_list_n, self._prize_names),
            (self.ui.award_list_c, self._prize_counts),
        ):
            view.selectionModel().setCurrentIndex(
                model.index(row), QItemSelectionModel.SelectionFlag.ClearAndSelect
            )

    def _selected_prize_row(self) -> int:
        row = self.ui.award_list_n.currentIndex().row()
        return row if 0 <= row < len(self._prizes) else -1

    def _add_prize(self) -> None:
        name = self.ui.new_award.text().strip()
        count = _to_int(self.ui.new_award_n.text())
        if not name or count is None or count <= 0:
            return
        self._prizes.append(Prize(name, count))
        self.ui.new_award.clear()
        self.ui.new_award_n.clear()
        self._render_prizes(self._selected_prize_row())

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
        self._render_prizes()

    # ------------------------------------------------------------- 抽獎

    def _draw_once(self) -> bool:
        """抽出目前選取獎項的一位得獎者。成功回傳 True。"""
        row = self._selected_prize_row()
        if row == -1:
            QMessageBox.information(self.ui, "提示", "請先在獎品清單選擇要抽的獎項")
            return False
        if not self._subscribers:
            QMessageBox.information(self.ui, "提示", "請先匯入訂閱者名單")
            return False

        entry = draw(eligible_entries(self._pool(), self.settings()))
        if entry is None:
            QMessageBox.information(self.ui, "提示", "沒有可以抽獎的訂閱者了（或倍率都是 0）")
            return False

        prize = self._prizes[row]
        sub = entry.subscriber
        self._winners.append(Winner(prize.name, sub.username, sub.tier, entry.months))
        self._drawn.add(sub.username.casefold())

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
            QMessageBox.information(self.ui, "提示", "請先在獎品清單選擇要抽的獎項")
            return
        # 每抽一次數量減一，抽完最後一個時獎項會從清單移除，所以剛好抽 count 次
        for _ in range(self._prizes[row].count):
            if not self._draw_once():
                break

    # ------------------------------------------------------------- 中獎名單

    def _render_winners(self) -> None:
        table = self.ui.awarder_list
        table.setRowCount(len(self._winners))
        for row, w in enumerate(self._winners):
            table.setVerticalHeaderItem(row, QTableWidgetItem(str(row + 1)))
            values = (w.prize, w.username, w.tier_label, w.months_label)
            for col, text in enumerate(values):
                table.setItem(row, col, QTableWidgetItem(text))

    def _clear_winners(self) -> None:
        """清除中獎名單，已中獎的人重新回到抽獎名單。"""
        self._winners.clear()
        self._drawn.clear()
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

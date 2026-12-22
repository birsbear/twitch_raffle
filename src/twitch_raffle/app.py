"""PySide6 主視窗：只負責 UI 事件與顯示，抽獎規則都在 raffle.py。"""

from __future__ import annotations

import sys
from collections.abc import Sequence
from pathlib import Path

from PySide6.QtCore import (
    QEvent,
    QFile,
    QLibraryInfo,
    QLocale,
    QObject,
    QSettings,
    Qt,
    QTranslator,
    QUrl,
)
from PySide6.QtGui import (
    QDesktopServices,
    QFont,
    QFontMetrics,
    QGuiApplication,
    QIcon,
    QStandardItem,
    QStandardItemModel,
)
from PySide6.QtUiTools import QUiLoader
from PySide6.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QComboBox,
    QFileDialog,
    QGroupBox,
    QHeaderView,
    QMessageBox,
    QSizePolicy,
    QTableView,
    QTableWidget,
    QTableWidgetItem,
    QWidget,
)

from . import __version__, i18n
from .i18n import LANGUAGES, MESSAGES, months_text, tr
from .loader import SubscriberFileError, exclude_user, guess_broadcaster, load_subscribers
from .models import TIERS, MonthField, MonthRange, Prize, Subscriber, Winner
from .prizes import (
    PrizeFileError,
    add_prize,
    load_prizes,
    returned_prize_name,
    save_winners,
)
from .raffle import DEFAULT_MONTH_RANGES, Entry, RaffleSettings, draw, eligible_entries
from .updates import Release, UpdateChecker

PACKAGE_DIR = Path(__file__).resolve().parent
UI_FILE = PACKAGE_DIR / "ui" / "main_window.ui"
ICON_FILE = PACKAGE_DIR / "resources" / "icon.ico"

DEFAULT_SIZE = (1200, 800)
MAX_MONTH = 200  # 最後一個月數區段的上限
COL_ENABLED, COL_START, COL_END, COL_RATE = range(4)

TWITCH_PURPLE = "#9146FF"
TWITCH_PURPLE_TEXT = "#A970FF"  # 文字用，在淺色與深色背景上都清楚
CELL_PADDING = 24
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
    font-weight: bold;
}}
QLabel#label_sub_count {{ color: palette(placeholder-text); }}
"""


SETTINGS_ORG, SETTINGS_APP = "twitch_raffle", "TwitchRaffle"
THEMES = {  # 設定值 -> (翻譯 key, Qt 色彩配置；None 代表跟隨系統)
    "system": ("theme.system", None),
    "light": ("theme.light", Qt.ColorScheme.Light),
    "dark": ("theme.dark", Qt.ColorScheme.Dark),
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


BANNER_MAX_PT, BANNER_MIN_PT = 18, 10


class _BannerFitter(QObject):
    """得獎者橫幅維持一行：文字太長時先縮小字體；縮到最小仍放不下時，
    以「…」截斷並把完整文字放進滑鼠提示，而不是換行後被截掉。"""

    def __init__(self, label) -> None:
        super().__init__(label)
        self._label = label
        self._full_text = ""
        label.setWordWrap(False)
        # 寬度由版面決定，長文字不會把視窗撐寬
        label.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        label.installEventFilter(self)

    def eventFilter(self, obj, event) -> bool:  # noqa: N802 (Qt 命名)
        if event.type() == QEvent.Type.Resize:
            self.fit()
        return False

    def set_text(self, text: str, *, winner: bool) -> None:
        self._full_text = text
        self._label.setText(text)
        self._label.setProperty("winner", winner)
        self.fit()

    def fit(self) -> None:
        label = self._label
        label.setToolTip("")
        if not label.property("winner"):
            label.setStyleSheet("")
            label.setText(self._full_text)
            return
        available = max(label.width() - 16, 50)
        font = QFont(label.font())
        font.setBold(True)
        size = BANNER_MAX_PT
        while size > BANNER_MIN_PT:
            font.setPointSize(size)
            if QFontMetrics(font).horizontalAdvance(self._full_text) <= available:
                break
            size -= 1
        font.setPointSize(size)
        metrics = QFontMetrics(font)
        label.setStyleSheet(f"font-size: {size}pt;")
        label.setMinimumHeight(metrics.height() + 8)
        text = self._full_text
        # 視窗還沒顯示時寬度不準，只在可見時才截斷
        if label.isVisible() and metrics.horizontalAdvance(text) > available:
            text = metrics.elidedText(text, Qt.TextElideMode.ElideRight, available)
            label.setToolTip(self._full_text)
        label.setText(text)


class _CloseWatcher(QObject):
    """視窗關閉時呼叫 callback（用來記住視窗大小與分隔線位置）。"""

    def __init__(self, widget, callback) -> None:
        super().__init__(widget)
        self._callback = callback
        widget.installEventFilter(self)

    def eventFilter(self, obj, event) -> bool:  # noqa: N802 (Qt 命名)
        if event.type() == QEvent.Type.Close:
            self._callback()
        return False


def _item(cls, text: str):
    """建立表格項目，滑鼠停留時顯示完整文字（欄寬不夠被截斷時用）。"""
    item = cls(text)
    item.setToolTip(text)
    return item


def _no_args(fn):
    """把需要零參數的函式包成可接任何 signal 的 slot（忽略 signal 傳來的參數）。"""
    return lambda *_: fn()


def _setup_table(
    table: QTableView,
    columns: int,
    stretch: Sequence[int],
    *,
    editable: bool = False,
) -> None:
    """統一表格外觀：整列選取、交錯底色；stretch 中的欄位隨視窗伸縮，其他欄位依內容寬度。"""
    if isinstance(table, QTableWidget):
        table.setColumnCount(columns)
    table.setAlternatingRowColors(True)
    table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
    table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
    if not editable:
        table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
    table.verticalHeader().setDefaultSectionSize(26)
    header = table.horizontalHeader()
    header.setHighlightSections(False)
    for col in range(columns):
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

        self._qt_translator: QTranslator | None = None
        self._banner_winner: tuple[str, str] | None = None  # (帳號, 獎品)，切換語言時重畫

        self._setup_widgets()
        self._banner_fitter = _BannerFitter(self.ui.label_last_winner)
        self._close_watcher = _CloseWatcher(self.ui, self._save_window_state)
        self._setup_language()
        self._setup_theme()
        self._connect_signals()
        self._set_month_ranges(DEFAULT_MONTH_RANGES)
        self._update_actions()

    def show(self) -> None:
        self._restore_window_state()
        self.ui.show()

    # ------------------------------------------------------------------ 檢查更新

    def check_for_updates(self, checker: UpdateChecker | None = None) -> None:
        """在背景查詢 GitHub 最新版本，有新版本時跳出提醒。"""
        self._update_checker = checker or UpdateChecker()
        self._update_checker.update_available.connect(self._on_update_available)
        self._update_checker.start()

    def _on_update_available(self, release: Release) -> None:
        if self._store.value("updates/skipped") == release.tag:
            return
        box = QMessageBox(self.ui)
        box.setIcon(QMessageBox.Icon.Information)
        box.setWindowTitle(tr("update.title"))
        box.setText(tr("update.body", latest=release.tag, current=f"v{__version__}"))
        box.setInformativeText(tr("update.hint"))
        if release.notes:
            box.setDetailedText(release.notes)
        download = box.addButton(tr("update.download"), QMessageBox.ButtonRole.AcceptRole)
        skip = box.addButton(tr("update.skip"), QMessageBox.ButtonRole.DestructiveRole)
        later = box.addButton(tr("update.later"), QMessageBox.ButtonRole.RejectRole)
        box.setDefaultButton(download)
        box.setEscapeButton(later)
        box.exec()
        clicked = box.clickedButton()
        if clicked is download:
            QDesktopServices.openUrl(QUrl(release.url))
        elif clicked is skip:
            self._store.setValue("updates/skipped", release.tag)

    # ------------------------------------------------------------------ 視窗大小

    SPLITTERS = ("splitter_main", "splitter_left", "splitter_right")

    def _restore_window_state(self) -> None:
        """還原上次的視窗大小與分隔線位置；第一次開啟時依螢幕大小決定。"""
        geometry = self._store.value("window/geometry")
        if geometry is None or not self.ui.restoreGeometry(geometry):
            self._apply_default_geometry()
        for name in self.SPLITTERS:
            state = self._store.value(f"window/{name}")
            if state is not None:
                getattr(self.ui, name).restoreState(state)

    def _apply_default_geometry(self) -> None:
        """預設約佔螢幕 75%（至少 1200×800，但不超過可用範圍），並置中。"""
        screen = self.ui.screen() or QGuiApplication.primaryScreen()
        if screen is None:
            self.ui.resize(*DEFAULT_SIZE)
            return
        area = screen.availableGeometry()
        width = min(max(int(area.width() * 0.75), DEFAULT_SIZE[0]), area.width())
        height = min(max(int(area.height() * 0.8), DEFAULT_SIZE[1]), area.height())
        self.ui.resize(width, height)
        frame = self.ui.frameGeometry()
        frame.moveCenter(area.center())
        self.ui.move(frame.topLeft())

    def _save_window_state(self) -> None:
        self._store.setValue("window/geometry", self.ui.saveGeometry())
        for name in self.SPLITTERS:
            self._store.setValue(f"window/{name}", getattr(self.ui, name).saveState())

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

        # 各表格的欄位標題（翻譯 key；None 為空白標題），切換語言時重新套用
        self._headers = {
            ui.table_subs: ("header.id", "header.months", "header.tier", "header.type"),
            ui.table_prizes: ("header.prize", "header.count"),
            ui.table_winners: ("header.award", "header.winner", "header.tier", "header.length"),
            ui.table_ranges: (None, "header.start", "header.end", "header.rate"),
        }
        self._sub_model = QStandardItemModel(0, 4, ui.table_subs)
        ui.table_subs.setModel(self._sub_model)
        _setup_table(ui.table_subs, 4, stretch=[0])
        _setup_table(ui.table_prizes, 2, stretch=[0])
        _setup_table(ui.table_winners, 4, stretch=[0, 1])
        _setup_table(ui.table_ranges, 4, stretch=[1, 2, 3], editable=True)
        ui.table_ranges.verticalHeader().setVisible(False)
        ui.table_ranges.setMinimumHeight(26 * 4)
        ui.table_winners.setMinimumHeight(26 * 4)  # 至少看得到 3 位得獎者
        ui.table_ranges.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Ignored)
        ui.table_ranges.setSelectionMode(QAbstractItemView.SelectionMode.NoSelection)

    # ------------------------------------------------------------------ 語言

    def _setup_language(self) -> None:
        # 下拉選單寬度隨翻譯後的文字調整，避免「システム設定」被截掉
        for box in (self.ui.combo_language, self.ui.combo_theme):
            box.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToContents)
        combo = self.ui.combo_language
        for code, name in LANGUAGES.items():
            combo.addItem(name, code)
        saved = self._store.value("language")
        code = str(saved) if saved in LANGUAGES else i18n.detect_language(QLocale.system().name())
        combo.setCurrentIndex(combo.findData(code))
        self._apply_language(code)
        combo.currentIndexChanged.connect(_no_args(self._on_language_changed))

    def _on_language_changed(self) -> None:
        code = self.ui.combo_language.currentData()
        self._store.setValue("language", code)
        self._apply_language(code)

    def _apply_language(self, code: str) -> None:
        i18n.set_language(code)
        self._install_qt_translator(code)
        self._retranslate()

    def _install_qt_translator(self, code: str) -> None:
        """Qt 內建文字（例如對話框的「確定」「取消」）也跟著切換語言。"""
        app = QApplication.instance()
        if app is None:
            return
        if self._qt_translator is not None:
            app.removeTranslator(self._qt_translator)
            self._qt_translator = None
        translator = QTranslator(self.ui)
        folder = QLibraryInfo.path(QLibraryInfo.LibraryPath.TranslationsPath)
        if translator.load(f"qtbase_{code}", folder):
            app.installTranslator(translator)
            self._qt_translator = translator

    def _retranslate(self) -> None:
        ui = self.ui
        ui.setWindowTitle(tr("window.title"))
        # 依 objectName 套用文字：ui.<name>、ui.<name>.tip/.placeholder/.suffix
        for widget in ui.findChildren(QWidget):
            key = f"ui.{widget.objectName()}"
            if widget in (ui.label_sub_count, ui.label_last_winner):
                continue  # 內容依狀態而定，另外處理
            if i18n.has(key):
                if isinstance(widget, QGroupBox):
                    widget.setTitle(tr(key))
                else:
                    widget.setText(tr(key))
            if i18n.has(f"{key}.tip"):
                widget.setToolTip(tr(f"{key}.tip"))
            if i18n.has(f"{key}.placeholder"):
                widget.setPlaceholderText(tr(f"{key}.placeholder"))
            if i18n.has(f"{key}.suffix"):
                widget.setSuffix(tr(f"{key}.suffix"))

        for i in range(ui.combo_theme.count()):
            ui.combo_theme.setItemText(i, tr(THEMES[ui.combo_theme.itemData(i)][0]))

        for table, keys in self._headers.items():
            labels = [tr(k) if k else "" for k in keys]
            if table is ui.table_subs:
                self._sub_model.setHorizontalHeaderLabels(labels)
            else:
                table.setHorizontalHeaderLabels(labels)

        self._render_banner()
        self._render_winners()
        if self._subscribers:
            self.refresh()
        else:
            ui.label_sub_count.setText(tr("ui.label_sub_count"))
        for table in self._headers:
            _fit_columns(table)

    # ------------------------------------------------------------------ 主題

    def _setup_theme(self) -> None:
        combo = self.ui.combo_theme
        for key, (label_key, _) in THEMES.items():
            combo.addItem(tr(label_key), key)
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
        ui.table_winners.itemSelectionChanged.connect(_no_args(self._update_actions))
        ui.btn_donate.clicked.connect(_no_args(lambda: self._return_prize(redraw=False)))
        ui.btn_redraw.clicked.connect(_no_args(lambda: self._return_prize(redraw=True)))

        # 搜尋訂閱者
        ui.btn_search.clicked.connect(_no_args(self._search_subscriber))
        ui.edit_search.returnPressed.connect(_no_args(self._search_subscriber))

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

    def _roster(self) -> list[Subscriber]:
        """名單（已排除實況主）。"""
        return exclude_user(self._subscribers, self.ui.edit_broadcaster.text())

    def _pool(self) -> list[Subscriber]:
        """目前可參加抽獎的人：排除實況主與已中獎者。"""
        return [s for s in self._roster() if s.username.casefold() not in self._drawn]

    def refresh(self) -> None:
        if not self._subscribers:
            return
        entries = eligible_entries(self._pool(), self.settings())
        self._render_subscribers(entries)
        drawable = sum(1 for e in entries if e.weight > 0)
        self.ui.label_sub_count.setText(
            tr("subs.count", drawable=drawable, total=len(self._roster()))
        )

    def _render_subscribers(self, entries: Sequence[Entry]) -> None:
        model = self._sub_model
        model.removeRows(0, model.rowCount())
        for e in entries:
            s = e.subscriber
            row = [s.username, months_text(e.months), s.tier_label, s.sub_type]
            model.appendRow([_item(QStandardItem, text) for text in row])
        _fit_columns(self.ui.table_subs)

    def _select_all_tiers(self) -> None:
        for check in self._tier_checks.values():
            check.setChecked(True)

    def _reset_tier_rates(self) -> None:
        for spin in self._tier_rates.values():
            spin.setValue(1.0)

    def _render_banner(self) -> None:
        label = self.ui.label_last_winner
        if self._banner_winner is None:
            self._banner_fitter.set_text(tr("banner.hint"), winner=False)
        else:
            user, prize = self._banner_winner
            text = tr("banner.winner", user=user, prize=prize)
            self._banner_fitter.set_text(text, winner=True)
        label.style().unpolish(label)  # 讓樣式表依新的屬性重新套用
        label.style().polish(label)

    def _update_actions(self) -> None:
        """依目前狀態啟用或停用按鈕。"""
        can_draw = bool(self._subscribers) and self._selected_prize_row() != -1
        self.ui.btn_draw.setEnabled(can_draw)
        self.ui.btn_draw_all.setEnabled(can_draw)
        self.ui.btn_winners_save.setEnabled(bool(self._winners))
        self.ui.btn_winners_clear.setEnabled(bool(self._winners))
        has_winner = self._selected_winner_row() != -1
        self.ui.btn_donate.setEnabled(has_winner)
        self.ui.btn_redraw.setEnabled(has_winner)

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
            QMessageBox.information(
                self.ui, tr("msg.cannot_add"), tr("msg.cannot_add_body", max=MAX_MONTH)
            )
            return
        self._set_row(last, end=split_end)
        table.insertRow(last + 1)
        self._set_row(last + 1, split_end + 1, MAX_MONTH, 1.0, True)
        self.refresh()

    def _delete_month_range(self) -> None:
        table = self.ui.table_ranges
        rows = table.rowCount()
        if rows <= 1:
            QMessageBox.information(self.ui, tr("msg.error"), tr("msg.last_range"))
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
            self.ui, tr("dlg.open_subs"), self._last_dir, tr("filter.subs")
        )
        if not path:
            return
        self._last_dir = str(Path(path).parent)
        try:
            subscribers = load_subscribers(path)
        except (SubscriberFileError, OSError, UnicodeDecodeError) as e:
            QMessageBox.warning(self.ui, tr("msg.read_failed"), tr("msg.read_subs_failed", error=e))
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
            table.setItem(row, 0, _item(QTableWidgetItem, p.name))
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
            self.ui, tr("dlg.open_prizes"), self._last_dir, tr("filter.txt")
        )
        if not path:
            return
        self._last_dir = str(Path(path).parent)
        try:
            self._prizes = load_prizes(path)
        except (PrizeFileError, OSError, UnicodeDecodeError) as e:
            QMessageBox.warning(
                self.ui, tr("msg.read_failed"), tr("msg.read_prizes_failed", error=e)
            )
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
            QMessageBox.information(self.ui, tr("msg.notice"), tr("msg.no_candidates"))
            return False

        prize = self._prizes[row]
        sub = entry.subscriber
        self._winners.append(Winner(prize.name, sub.username, sub.tier, entry.months))
        self._drawn.add(sub.username.casefold())
        self._banner_winner = (sub.username, prize.name)
        self._render_banner()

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
            values = (w.prize, w.username, w.tier_label, months_text(w.months))
            for col, text in enumerate(values):
                table.setItem(row, col, _item(QTableWidgetItem, text))
        _fit_columns(table)
        table.scrollToBottom()
        self._update_actions()

    def _selected_winner_row(self) -> int:
        rows = self.ui.table_winners.selectionModel().selectedRows()
        if not rows:
            return -1
        row = rows[0].row()
        return row if 0 <= row < len(self._winners) else -1

    def _return_prize(self, *, redraw: bool) -> None:
        """把選取得獎者的獎品退回獎品清單（名稱加上「- 捐出來」或「- 重抽」）。

        捐出來：此人維持已中獎狀態，不會再被抽到。
        重抽：此人重新加入抽獎名單。
        """
        row = self._selected_winner_row()
        if row == -1:
            return
        winner = self._winners.pop(row)
        mark_key = "prize.mark.redraw" if redraw else "prize.mark.donate"
        all_marks = [
            text
            for key in ("prize.mark.donate", "prize.mark.redraw")
            for text in MESSAGES[key].values()
        ]
        name = returned_prize_name(winner.prize, tr(mark_key), all_marks)
        prize_row = add_prize(self._prizes, name)
        if redraw:
            self._drawn.discard(winner.username.casefold())
        if self._banner_winner == (winner.username, winner.prize):
            self._banner_winner = None
            self._render_banner()
        self._render_prizes(prize_row)
        self._render_winners()
        # 清掉選取，避免連按時誤把下一位得獎者也退回
        self.ui.table_winners.clearSelection()
        self.refresh()

    # ------------------------------------------------------------- 搜尋

    def _search_subscriber(self) -> None:
        """精準搜尋 ID（不分大小寫）並跳到該列；重複按會跳到下一筆同 ID 的資料。"""
        query = self.ui.edit_search.text().strip()
        if not query:
            return
        key = query.casefold()
        model = self._sub_model
        matches = [r for r in range(model.rowCount()) if model.item(r, 0).text().casefold() == key]
        if not matches:
            QMessageBox.information(
                self.ui,
                tr("msg.notice"),
                tr("msg.search_not_found", id=query, reason=tr(self._not_listed_reason(key))),
            )
            return
        table = self.ui.table_subs
        current = table.currentIndex().row()
        target = next((r for r in matches if r > current), matches[0])
        index = model.index(target, 0)
        table.selectRow(target)
        table.setCurrentIndex(index)
        table.scrollTo(index, QAbstractItemView.ScrollHint.PositionAtCenter)

    def _not_listed_reason(self, key: str) -> str:
        """ID 不在目前名單上的原因（翻譯 key）。"""
        if not any(s.username.casefold() == key for s in self._subscribers):
            return "search.missing"
        if self.ui.edit_broadcaster.text().strip().casefold() == key:
            return "search.broadcaster"
        if key in self._drawn:
            return "search.drawn"
        return "search.filtered"

    def _clear_winners(self) -> None:
        """清除中獎名單，已中獎的人重新回到抽獎名單。"""
        self._winners.clear()
        self._drawn.clear()
        self._banner_winner = None
        self._render_banner()
        self._render_winners()
        self.refresh()

    def _save_winners(self) -> None:
        csv_filter, txt_filter = tr("filter.csv"), tr("filter.txt")
        path, selected = QFileDialog.getSaveFileName(
            self.ui, tr("dlg.save_winners"), self._last_dir, f"{csv_filter};;{txt_filter}"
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
            QMessageBox.warning(self.ui, tr("msg.save_failed"), tr("msg.save_failed_body", error=e))
            return
        QMessageBox.information(self.ui, tr("msg.saved"), tr("msg.saved_body"))


def main() -> int:
    app = QApplication(sys.argv)
    window = MainWindow()
    window.show()
    window.check_for_updates()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())

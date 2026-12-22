"""主視窗的冒煙測試：用 offscreen 模式實際建立視窗並操作。"""

import json
import os
import time

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

pytest.importorskip("PySide6.QtWidgets")

from PySide6.QtCore import QSettings  # noqa: E402
from PySide6.QtWidgets import QApplication, QFileDialog, QMessageBox  # noqa: E402

from twitch_raffle import __version__  # noqa: E402
from twitch_raffle import app as app_module  # noqa: E402
from twitch_raffle.i18n import tr  # noqa: E402
from twitch_raffle.updates import Release, UpdateChecker  # noqa: E402


@pytest.fixture(scope="module")
def qapp():
    return QApplication.instance() or QApplication([])


@pytest.fixture
def store(tmp_path):
    """測試用的設定檔，避免寫到真正的登錄檔。"""
    store = QSettings(str(tmp_path / "settings.ini"), QSettings.Format.IniFormat)
    store.setValue("language", "zh_TW")  # 不受執行環境的系統語系影響
    return store


@pytest.fixture(autouse=True)
def reset_theme(qapp):
    yield
    qapp.styleHints().unsetColorScheme()


@pytest.fixture
def messages(monkeypatch):
    shown = []

    def record(_parent, title, text, *args, **kwargs):
        shown.append((title, text))
        return QMessageBox.StandardButton.Ok

    monkeypatch.setattr(QMessageBox, "information", record)
    monkeypatch.setattr(QMessageBox, "warning", record)
    return shown


@pytest.fixture
def window(qapp, messages, monkeypatch, sample_csv, store):
    w = app_module.MainWindow(store)
    monkeypatch.setattr(QFileDialog, "getOpenFileName", lambda *a, **k: (str(sample_csv), ""))
    w.ui.btn_load_subs.click()
    return w


def listed_names(w):
    model = w._sub_model
    return [model.item(r, 0).text() for r in range(model.rowCount())]


def test_load_guesses_and_excludes_streamer(window):
    assert window.ui.edit_broadcaster.text() == "the_streamer"
    names = listed_names(window)
    assert "the_streamer" not in names
    assert len(names) == 7


def test_editing_streamer_name_changes_exclusion(window):
    window.ui.edit_broadcaster.setText("alice")
    window.ui.edit_broadcaster.editingFinished.emit()
    names = listed_names(window)
    assert "alice" not in names and names.count("the_streamer") == 2


def test_free_trial_checkbox(window):
    assert "grace" in listed_names(window)
    window.ui.chk_free_trial.setChecked(True)
    assert "grace" not in listed_names(window)


def test_gift_exclusion_checkbox(window):
    window.ui.spin_gift_months.setValue(3)
    window.ui.chk_gift.setChecked(True)
    names = listed_names(window)
    assert "carol" not in names  # gift, 2 months
    assert "dave" in names  # gift, but tenure 80


def test_streak_mode_shows_streak_months(window):
    window.ui.radio_streak.setChecked(True)
    model = window._sub_model
    row = listed_names(window).index("bob")
    assert model.item(row, 1).text() == "60 months"


def test_draw_all_of_prize(window, messages):
    window.ui.edit_prize_name.setText("公仔")
    window.ui.spin_prize_count.setValue(3)
    window.ui.btn_prize_add.click()
    window._select_prize(0)
    window.ui.btn_draw_all.click()

    assert window.ui.table_winners.rowCount() == 3
    winners = [window.ui.table_winners.item(r, 1).text() for r in range(3)]
    assert len(set(winners)) == 3
    assert "the_streamer" not in winners
    assert window._prizes == []
    assert len(listed_names(window)) == 4  # 中獎者不再出現在名單
    assert messages == []

    window.ui.btn_winners_clear.click()
    assert window.ui.table_winners.rowCount() == 0
    assert len(listed_names(window)) == 7


def test_draw_buttons_need_list_and_prize(qapp, messages, store):
    w = app_module.MainWindow(store)
    assert not w.ui.btn_draw.isEnabled()
    w.ui.edit_prize_name.setText("公仔")
    w.ui.btn_prize_add.click()
    assert not w.ui.btn_draw.isEnabled()  # 還沒匯入名單


def test_draw_buttons_disabled_without_prize(window):
    assert not window.ui.btn_draw.isEnabled()
    assert not window.ui.btn_draw_all.isEnabled()
    window.ui.edit_prize_name.setText("公仔")
    window.ui.btn_prize_add.click()  # 新增後自動選取
    assert window.ui.btn_draw.isEnabled()


def test_count_and_last_winner_labels(window):
    assert window.ui.label_sub_count.text() == "可抽獎 7 人／名單 7 筆"
    window.ui.edit_prize_name.setText("公仔")
    window.ui.btn_prize_add.click()
    window.ui.btn_draw.click()
    winner = window.ui.table_winners.item(0, 1).text()
    assert winner in window.ui.label_last_winner.text()
    assert window.ui.label_sub_count.text() == "可抽獎 6 人／名單 7 筆"
    assert window._prizes == []
    assert not window.ui.btn_draw.isEnabled()  # 獎品抽完


def test_draw_stops_when_pool_empty(window, messages):
    window.ui.edit_prize_name.setText("大獎")
    window.ui.spin_prize_count.setValue(20)
    window.ui.btn_prize_add.click()
    window._select_prize(0)
    window.ui.btn_draw_all.click()
    assert window.ui.table_winners.rowCount() == 7
    assert window._prizes[0].count == 13
    assert len(messages) == 1


def test_month_range_editing_keeps_ranges_contiguous(window):
    table = window.ui.table_ranges
    table.item(0, app_module.COL_RATE).setText("2.5")
    table.item(1, app_module.COL_START).setText("5")  # 第 2 區段改成從 5 開始
    ranges = window._month_ranges()
    assert (ranges[0].start, ranges[0].end, ranges[0].rate) == (1, 4, 2.5)
    assert (ranges[1].start, ranges[1].end) == (5, 6)


def test_add_and_delete_month_range(window):
    table = window.ui.table_ranges
    assert table.rowCount() == 8
    window.ui.btn_range_add.click()
    ranges = window._month_ranges()
    assert [(r.start, r.end) for r in ranges[-2:]] == [(49, 51), (52, 200)]
    window.ui.btn_range_del.click()
    window.ui.btn_range_del.click()
    ranges = window._month_ranges()
    assert len(ranges) == 7 and (ranges[-1].start, ranges[-1].end) == (37, 200)


def test_save_winners(window, monkeypatch, tmp_path):
    window.ui.edit_prize_name.setText("公仔")
    window.ui.spin_prize_count.setValue(1)
    window.ui.btn_prize_add.click()
    window._select_prize(0)
    window.ui.btn_draw.click()
    target = tmp_path / "winners"
    monkeypatch.setattr(
        QFileDialog, "getSaveFileName", lambda *a, **k: (str(target), "CSV File (*.csv)")
    )
    window.ui.btn_winners_save.click()
    saved = (tmp_path / "winners.csv").read_text(encoding="utf-8-sig").splitlines()
    assert saved[0] == "獎項,中獎者,層級,訂閱月份"
    assert saved[1].startswith("公仔,")


def test_theme_defaults_to_system(window):
    assert window.ui.combo_theme.currentData() == "system"
    assert [window.ui.combo_theme.itemText(i) for i in range(3)] == ["跟隨系統", "淺色", "深色"]


def test_theme_switch_applies_and_is_remembered(window, monkeypatch, store):
    # offscreen 平台不支援切換配色，這裡只驗證有套用正確的主題並記住
    applied = []
    monkeypatch.setattr(app_module, "apply_theme", applied.append)
    combo = window.ui.combo_theme
    combo.setCurrentIndex(combo.findData("dark"))
    combo.setCurrentIndex(combo.findData("light"))
    assert applied == ["dark", "light"]
    assert store.value("theme") == "light"

    reopened = app_module.MainWindow(store)
    assert reopened.ui.combo_theme.currentData() == "light"
    assert applied[-1] == "light"


def test_unknown_saved_theme_falls_back_to_system(qapp, store):
    store.setValue("theme", "rainbow")
    w = app_module.MainWindow(store)
    assert w.ui.combo_theme.currentData() == "system"


def select_language(w, code):
    w.ui.combo_language.setCurrentIndex(w.ui.combo_language.findData(code))


def test_language_switch_translates_everything(window, store):
    ui = window.ui
    window.ui.edit_prize_name.setText("公仔")
    window.ui.btn_prize_add.click()
    window.ui.btn_draw.click()
    winner = ui.table_winners.item(0, 1).text()

    select_language(window, "en")
    assert store.value("language") == "en"
    assert ui.windowTitle() == "Twitch Sub Raffle"
    assert ui.group_subs.title() == "Subscribers"
    assert ui.btn_draw.text() == "Draw one"
    assert ui.spin_gift_months.suffix() == " months"
    assert ui.edit_prize_name.placeholderText() == "Prize name"
    assert ui.label_sub_count.text() == "6 eligible / 7 rows"
    assert ui.label_last_winner.text() == f"🎉 {winner} won 公仔"
    assert ui.table_winners.horizontalHeaderItem(1).text() == "Winner"
    assert window._sub_model.horizontalHeaderItem(1).text() == "Months"
    assert ui.combo_theme.itemText(0) == "System"

    select_language(window, "ja")
    assert ui.btn_draw.text() == "1 人抽選"
    assert ui.table_winners.item(0, 3).text().endswith("か月")
    assert ui.combo_language.itemText(2) == "日本語"

    select_language(window, "zh_TW")
    assert ui.btn_draw.text() == "分子滾出來"
    assert ui.label_last_winner.text() == f"🎉 {winner} 抽中 公仔"


def test_language_is_remembered(qapp, store):
    store.setValue("language", "ja")
    w = app_module.MainWindow(store)
    assert w.ui.combo_language.currentData() == "ja"
    assert w.ui.group_prizes.title() == "景品"


def test_language_defaults_to_system_locale(qapp, tmp_path, monkeypatch):
    fresh = QSettings(str(tmp_path / "fresh.ini"), QSettings.Format.IniFormat)
    monkeypatch.setattr(app_module.i18n, "detect_language", lambda _name: "en")
    w = app_module.MainWindow(fresh)
    assert w.ui.combo_language.currentData() == "en"
    assert w.ui.btn_load_subs.text() == "Import list…"


def test_messages_are_translated(window, messages, store):
    select_language(window, "en")
    window.ui.edit_prize_name.setText("Grand prize")
    window.ui.spin_prize_count.setValue(20)
    window.ui.btn_prize_add.click()
    window.ui.btn_draw_all.click()
    assert messages == [("Notice", "No one left to draw (or every multiplier is 0).")]


def test_long_banner_shrinks_instead_of_wrapping(window):
    label = window.ui.label_last_winner
    label.resize(300, 40)
    window._banner_winner = ("a_really_long_username_for_testing", "一個名字很長很長的超級大獎")
    window._render_banner()
    assert not label.wordWrap()
    assert "font-size: 10pt" in label.styleSheet()
    window._banner_winner = ("bob", "公仔")
    label.resize(800, 40)
    window._render_banner()
    assert "font-size: 18pt" in label.styleSheet()


def test_list_total_excludes_broadcaster(window):
    # 範例名單 9 筆，其中實況主 2 筆
    assert window.ui.label_sub_count.text() == "可抽獎 7 人／名單 7 筆"
    window.ui.edit_broadcaster.setText("")
    window.ui.edit_broadcaster.editingFinished.emit()
    assert window.ui.label_sub_count.text() == "可抽獎 9 人／名單 9 筆"
    window.ui.edit_broadcaster.setText("alice")
    window.ui.edit_broadcaster.editingFinished.emit()
    assert window.ui.label_sub_count.text() == "可抽獎 8 人／名單 8 筆"


def test_default_window_fits_screen(qapp, store):
    w = app_module.MainWindow(store)
    w.show()
    area = w.ui.screen().availableGeometry()
    minimum = w.ui.minimumSize()
    # 不超出螢幕（螢幕比最小尺寸還小時，以最小尺寸為準；測試用的虛擬螢幕只有 800×800）
    assert w.ui.width() <= max(area.width(), minimum.width())
    assert w.ui.height() <= max(area.height(), minimum.height())
    w.ui.close()


def test_window_size_and_splitters_are_remembered(qapp, store):
    w = app_module.MainWindow(store)
    w.show()
    w.ui.resize(900, 700)  # 測試用的虛擬螢幕只有 800×800，寬度用最小值 900
    qapp.processEvents()
    default_sizes = w.ui.splitter_left.sizes()
    w.ui.splitter_left.setSizes([200, 400])
    qapp.processEvents()
    dragged = w.ui.splitter_left.sizes()
    assert dragged != default_sizes
    w.ui.close()
    assert store.value("window/geometry") is not None

    again = app_module.MainWindow(store)
    again.show()
    assert again.ui.size().toTuple() == (900, 700)
    qapp.processEvents()
    assert again.ui.splitter_left.sizes() == dragged
    again.ui.close()


def test_cells_show_full_text_on_hover(window):
    window.ui.edit_prize_name.setText("一個名字很長很長的超級大獎")
    window.ui.btn_prize_add.click()
    assert window.ui.table_prizes.item(0, 0).toolTip() == "一個名字很長很長的超級大獎"
    window.ui.btn_draw.click()
    winner = window.ui.table_winners.item(0, 1)
    assert winner.toolTip() == winner.text()
    assert window._sub_model.item(0, 0).toolTip() == window._sub_model.item(0, 0).text()


def test_banner_elides_with_tooltip_when_too_long(window, qapp):
    window.show()
    window.ui.resize(900, 600)
    qapp.processEvents()
    label = window.ui.label_last_winner
    long_name = "x" * 200
    window._banner_winner = (long_name, "公仔")
    window._render_banner()
    assert label.text().endswith("…")
    assert long_name in label.toolTip()
    window.ui.close()


def draw_n(window, prize, n):
    window.ui.edit_prize_name.setText(prize)
    window.ui.spin_prize_count.setValue(n)
    window.ui.btn_prize_add.click()
    window.ui.btn_draw_all.click()


def winner_names(window):
    table = window.ui.table_winners
    return [table.item(r, 1).text() for r in range(table.rowCount())]


def test_donate_and_redraw_need_selected_winner(window):
    assert not window.ui.btn_donate.isEnabled() and not window.ui.btn_redraw.isEnabled()
    draw_n(window, "公仔", 1)
    assert not window.ui.btn_donate.isEnabled()
    window.ui.table_winners.selectRow(0)
    assert window.ui.btn_donate.isEnabled() and window.ui.btn_redraw.isEnabled()


def test_donate_returns_prize_and_keeps_person_out(window):
    draw_n(window, "公仔", 2)
    first, second = winner_names(window)
    window.ui.table_winners.selectRow(0)
    window.ui.btn_donate.click()

    assert winner_names(window) == [second]
    assert [(p.name, p.count) for p in window._prizes] == [("公仔 - 捐出來", 1)]
    assert window._selected_prize_row() == 0  # 退回的獎品自動選取，可以直接再抽
    assert first not in listed_names(window)  # 捐出來的人不會回到抽獎名單
    assert not window.ui.btn_donate.isEnabled()

    window.ui.btn_draw.click()
    assert first not in winner_names(window)
    assert window.ui.table_winners.item(1, 0).text() == "公仔 - 捐出來"


def test_redraw_returns_prize_and_person(window):
    draw_n(window, "公仔", 1)
    (first,) = winner_names(window)
    assert first not in listed_names(window)
    window.ui.table_winners.selectRow(0)
    window.ui.btn_redraw.click()

    assert winner_names(window) == []
    assert [(p.name, p.count) for p in window._prizes] == [("公仔 - 重抽", 1)]
    assert first in listed_names(window)  # 重抽的人回到抽獎名單
    assert window.ui.label_last_winner.text() == "選好獎品後按「分子滾出來」"


def test_returned_prizes_merge_and_replace_mark(window):
    draw_n(window, "公仔", 3)
    for _ in range(2):
        window.ui.table_winners.selectRow(0)
        window.ui.btn_donate.click()
    assert [(p.name, p.count) for p in window._prizes] == [("公仔 - 捐出來", 2)]

    window._select_prize(0)
    window.ui.btn_draw.click()
    row = window.ui.table_winners.rowCount() - 1
    window.ui.table_winners.selectRow(row)
    window.ui.btn_redraw.click()
    assert [(p.name, p.count) for p in window._prizes] == [("公仔 - 捐出來", 1), ("公仔 - 重抽", 1)]


def test_marks_follow_language(window):
    select_language(window, "en")
    draw_n(window, "Figure", 1)
    window.ui.table_winners.selectRow(0)
    window.ui.btn_donate.click()
    assert window._prizes[0].name == "Figure - Given back"


def search(window, text):
    window.ui.edit_search.setText(text)
    window.ui.btn_search.click()
    return window.ui.table_subs.currentIndex().row()


def test_search_jumps_to_exact_id(window):
    names = listed_names(window)
    row = search(window, "frank")
    assert names[row] == "frank"
    assert window.ui.table_subs.selectionModel().isRowSelected(row)
    assert search(window, "FRANK") == row  # Twitch ID 不分大小寫


def test_search_is_exact_not_fuzzy(window, messages):
    search(window, "fra")
    assert messages and "fra" in messages[0][1]
    assert "名單中沒有這個 ID" in messages[0][1]


def test_search_cycles_through_duplicate_ids(window):
    window.ui.edit_broadcaster.setText("")
    window.ui.edit_broadcaster.editingFinished.emit()
    first = search(window, "the_streamer")
    second = search(window, "the_streamer")
    third = search(window, "the_streamer")
    assert first != second and third == first


@pytest.mark.parametrize(
    ("setup", "query", "reason"),
    [
        (lambda w: None, "the_streamer", "實況主"),
        (lambda w: w.ui.chk_free_trial.setChecked(True), "grace", "篩選條件"),
    ],
)
def test_search_explains_why_not_listed(window, messages, setup, query, reason):
    setup(window)
    search(window, query)
    assert reason in messages[-1][1]


def test_search_explains_drawn(window, messages):
    draw_n(window, "公仔", 1)
    (winner,) = winner_names(window)
    search(window, winner)
    assert "已經中獎" in messages[-1][1]


def test_ui_rate_inputs_reach_the_raffle(window):
    """介面上的倍率設定要確實傳到抽獎規則（每個層級的倍率框對到正確的層級）。"""
    ui = window.ui
    ui.spin_rate_1.setValue(1.5)
    ui.spin_rate_2.setValue(2.5)
    ui.spin_rate_3.setValue(4.0)
    ui.chk_tier_2.setChecked(False)
    table = ui.table_ranges
    table.item(0, app_module.COL_RATE).setText("2")  # 1–3 個月 ×2
    table.item(7, app_module.COL_RATE).setText("10")  # 49–200 個月 ×10
    table.item(1, app_module.COL_ENABLED).setCheckState(app_module.Qt.CheckState.Unchecked)

    settings = window.settings()
    assert settings.tier_rates == {1: 1.5, 2: 2.5, 3: 4.0}
    assert settings.tier_enabled == {1: True, 2: False, 3: True}
    assert settings.month_ranges[0].rate == 2.0
    assert settings.month_ranges[7].rate == 10.0
    assert not settings.month_ranges[1].enabled

    entries = app_module.eligible_entries(window._pool(), settings)
    weights = {e.subscriber.username: e.weight for e in entries}
    # 範例名單（已排除實況主）：
    assert weights["alice"] == 1.5 * 10  # Tier 1、121 個月
    assert weights["carol"] == 1.5 * 2  # Tier 1、2 個月
    assert "frank" not in weights  # Tier 3、4 個月，但 4–6 個月區段被取消
    assert "grace" not in weights  # Tier 2 未勾選


def test_ui_rates_change_who_wins(window):
    """實際透過介面設定倍率後抽很多次，中獎比例要符合倍率。"""
    import random
    from collections import Counter

    ui = window.ui
    ui.spin_rate_1.setValue(0.0)  # Tier 1 不會中
    ui.spin_rate_3.setValue(3.0)  # frank（Tier 3）權重 3，grace（Tier 2）權重 1
    entries = app_module.eligible_entries(window._pool(), window.settings())
    rng = random.Random(7)
    n = 40_000
    counts = Counter(app_module.draw(entries, rng).subscriber.username for _ in range(n))
    assert set(counts) == {"frank", "grace"}
    assert counts["frank"] / n == pytest.approx(0.75, abs=0.012)


# ---------------------------------------------------------------- 檢查更新

NEW_RELEASE = Release(
    tag="v9.0.0",
    url="https://github.com/birsbear/twitch_raffle/releases/tag/v9.0.0",
    notes="更新內容",
)


@pytest.fixture
def update_dialog(monkeypatch):
    """取代對話框：記錄顯示內容，並按下指定的按鈕。"""
    state = {"press": None, "shown": [], "opened": []}

    def fake_exec(box):
        state["shown"].append(
            (box.windowTitle(), box.text(), box.detailedText(), [b.text() for b in box.buttons()])
        )
        if state["press"]:
            next(b for b in box.buttons() if b.text() == tr(state["press"])).click()
        return 0

    monkeypatch.setattr(QMessageBox, "exec", fake_exec)
    monkeypatch.setattr(
        app_module.QDesktopServices, "openUrl", lambda url: state["opened"].append(url.toString())
    )
    return state


def test_update_dialog_shows_versions_and_buttons(window, update_dialog):
    window._on_update_available(NEW_RELEASE)
    [(title, text, notes, buttons)] = update_dialog["shown"]
    assert title == "有新版本"
    assert "v9.0.0" in text and f"v{__version__}" in text
    assert notes == "更新內容"
    assert {"前往下載", "略過這個版本", "稍後提醒"} <= set(buttons)  # 另有 Qt 的「顯示詳情」


def test_update_download_opens_release_page(window, update_dialog, store):
    update_dialog["press"] = "update.download"
    window._on_update_available(NEW_RELEASE)
    assert update_dialog["opened"] == [NEW_RELEASE.url]
    assert store.value("updates/skipped") is None


def test_update_skip_hides_that_version_only(window, update_dialog, store):
    update_dialog["press"] = "update.skip"
    window._on_update_available(NEW_RELEASE)
    assert store.value("updates/skipped") == "v9.0.0"
    assert update_dialog["opened"] == []

    window._on_update_available(NEW_RELEASE)  # 下次開啟：同一版不再提醒
    assert len(update_dialog["shown"]) == 1

    newer = Release(tag="v9.1.0", url=NEW_RELEASE.url)
    window._on_update_available(newer)  # 更新的版本仍會提醒
    assert len(update_dialog["shown"]) == 2


def test_update_later_asks_again_next_time(window, update_dialog, store):
    update_dialog["press"] = "update.later"
    window._on_update_available(NEW_RELEASE)
    window._on_update_available(NEW_RELEASE)
    assert len(update_dialog["shown"]) == 2
    assert update_dialog["opened"] == []
    assert store.value("updates/skipped") is None


def test_check_for_updates_shows_dialog(window, update_dialog, qapp):
    payload = json.dumps({"tag_name": "v9.0.0", "html_url": NEW_RELEASE.url, "body": ""}).encode()
    window.check_for_updates(UpdateChecker(fetch=lambda: payload, current="3.0.0"))
    deadline = time.monotonic() + 5
    while not update_dialog["shown"] and time.monotonic() < deadline:
        qapp.processEvents()
        time.sleep(0.01)
    assert update_dialog["shown"][0][1].startswith("有新版本 v9.0.0")


def test_update_dialog_is_translated(window, update_dialog):
    window.ui.combo_language.setCurrentIndex(window.ui.combo_language.findData("ja"))
    window._on_update_available(NEW_RELEASE)
    assert "ダウンロード" in update_dialog["shown"][0][3]

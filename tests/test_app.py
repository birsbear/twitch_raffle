"""主視窗的冒煙測試：用 offscreen 模式實際建立視窗並操作。"""

import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

pytest.importorskip("PySide6.QtWidgets")

from PySide6.QtWidgets import QApplication, QFileDialog, QMessageBox  # noqa: E402

from twitch_raffle import app as app_module  # noqa: E402


@pytest.fixture(scope="module")
def qapp():
    return QApplication.instance() or QApplication([])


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
def window(qapp, messages, monkeypatch, sample_csv):
    w = app_module.MainWindow()
    monkeypatch.setattr(QFileDialog, "getOpenFileName", lambda *a, **k: (str(sample_csv), ""))
    w.ui.load_sub.click()
    return w


def listed_names(w):
    model = w._sub_model
    return [model.item(r, 0).text() for r in range(model.rowCount())]


def test_load_guesses_and_excludes_streamer(window):
    assert window.ui.streamer_name.text() == "the_streamer"
    names = listed_names(window)
    assert "the_streamer" not in names
    assert len(names) == 7


def test_editing_streamer_name_changes_exclusion(window):
    window.ui.streamer_name.setText("alice")
    window.ui.streamer_name.editingFinished.emit()
    names = listed_names(window)
    assert "alice" not in names and names.count("the_streamer") == 2


def test_free_trial_checkbox(window):
    assert "grace" in listed_names(window)
    window.ui.check_free_trial.setChecked(True)
    assert "grace" not in listed_names(window)


def test_gift_exclusion_checkbox(window):
    window.ui.gift_month.setText("3")
    window.ui.check_gift.setChecked(True)
    names = listed_names(window)
    assert "carol" not in names  # gift, 2 months
    assert "dave" in names  # gift, but tenure 80


def test_streak_mode_shows_streak_months(window):
    window.ui.streak.setChecked(True)
    model = window._sub_model
    row = listed_names(window).index("bob")
    assert model.item(row, 1).text() == "60 months"


def test_draw_all_of_prize(window, messages):
    window.ui.new_award.setText("公仔")
    window.ui.new_award_n.setText("3")
    window.ui.add_award.click()
    window._select_prize(0)
    window.ui.awarder_out_all.click()

    assert window.ui.awarder_list.rowCount() == 3
    winners = [window.ui.awarder_list.item(r, 1).text() for r in range(3)]
    assert len(set(winners)) == 3
    assert "the_streamer" not in winners
    assert window._prizes == []
    assert len(listed_names(window)) == 4  # 中獎者不再出現在名單
    assert messages == []

    window.ui.clear_awarder.click()
    assert window.ui.awarder_list.rowCount() == 0
    assert len(listed_names(window)) == 7


def test_draw_without_prize_shows_message(window, messages):
    window.ui.awarder_out.click()
    assert messages and "獎項" in messages[0][1]


def test_draw_stops_when_pool_empty(window, messages):
    window.ui.new_award.setText("大獎")
    window.ui.new_award_n.setText("20")
    window.ui.add_award.click()
    window._select_prize(0)
    window.ui.awarder_out_all.click()
    assert window.ui.awarder_list.rowCount() == 7
    assert window._prizes[0].count == 13
    assert len(messages) == 1


def test_month_range_editing_keeps_ranges_contiguous(window):
    table = window.ui.time_group
    table.item(0, app_module.COL_RATE).setText("2.5")
    table.item(1, app_module.COL_START).setText("5")  # 第 2 區段改成從 5 開始
    ranges = window._month_ranges()
    assert (ranges[0].start, ranges[0].end, ranges[0].rate) == (1, 4, 2.5)
    assert (ranges[1].start, ranges[1].end) == (5, 6)


def test_add_and_delete_month_range(window):
    table = window.ui.time_group
    assert table.rowCount() == 8
    window.ui.add_time.click()
    ranges = window._month_ranges()
    assert [(r.start, r.end) for r in ranges[-2:]] == [(49, 51), (52, 200)]
    window.ui.del_time.click()
    window.ui.del_time.click()
    ranges = window._month_ranges()
    assert len(ranges) == 7 and (ranges[-1].start, ranges[-1].end) == (37, 200)


def test_save_winners(window, monkeypatch, tmp_path):
    window.ui.new_award.setText("公仔")
    window.ui.new_award_n.setText("1")
    window.ui.add_award.click()
    window._select_prize(0)
    window.ui.awarder_out.click()
    target = tmp_path / "winners"
    monkeypatch.setattr(
        QFileDialog, "getSaveFileName", lambda *a, **k: (str(target), "CSV File (*.csv)")
    )
    window.ui.save_awarder.click()
    saved = (tmp_path / "winners.csv").read_text(encoding="utf-8-sig").splitlines()
    assert saved[0] == "獎項,中獎者,層級,訂閱月份"
    assert saved[1].startswith("公仔,")

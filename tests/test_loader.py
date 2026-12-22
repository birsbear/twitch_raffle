import pytest

from twitch_raffle.loader import (
    SubscriberFileError,
    exclude_user,
    guess_broadcaster,
    load_subscribers,
)


def test_load_current_format(sample_csv):
    subs = load_subscribers(sample_csv)
    assert len(subs) == 9  # 結尾空白行被略過
    alice = next(s for s in subs if s.username == "alice")
    assert (alice.tier, alice.tenure, alice.streak) == (1, 121, 121)
    assert alice.sub_type == "recurring"
    assert alice.founder is True
    assert alice.free_trial is False
    assert alice.subscribed_at.year == 2019
    grace = next(s for s in subs if s.username == "grace")
    assert grace.tier == 2 and grace.free_trial is True


def test_load_legacy_format_without_founder_and_free_trial(legacy_csv):
    subs = load_subscribers(legacy_csv)
    assert [s.username for s in subs] == ["old_streamer", "viewer1"]
    assert all(not s.founder and not s.free_trial for s in subs)
    assert subs[1].is_gift


def test_load_utf8_bom(tmp_path, sample_csv):
    path = tmp_path / "bom.csv"
    path.write_bytes(b"\xef\xbb\xbf" + sample_csv.read_bytes())
    assert len(load_subscribers(path)) == 9


def test_missing_column_raises(tmp_path):
    path = tmp_path / "bad.csv"
    path.write_text("Username,Tenure\nfoo,1\n", encoding="utf-8")
    with pytest.raises(SubscriberFileError, match="缺少欄位"):
        load_subscribers(path)


def test_bad_value_reports_line(tmp_path):
    path = tmp_path / "bad.csv"
    path.write_text(
        "Username,Subscribe Date,Current Tier,Tenure,Streak,Sub Type\n"
        "foo,2020-01-01T00:00:00Z,Tier 1,abc,1,recurring\n",
        encoding="utf-8",
    )
    with pytest.raises(SubscriberFileError, match="第 2 行"):
        load_subscribers(path)


def test_guess_broadcaster_is_earliest_subscription(sample_csv):
    assert guess_broadcaster(load_subscribers(sample_csv)) == "the_streamer"
    assert guess_broadcaster([]) is None


def test_exclude_user_removes_every_row_case_insensitive(sample_csv):
    subs = load_subscribers(sample_csv)
    remaining = exclude_user(subs, "The_Streamer ")
    assert len(remaining) == 7
    assert all(s.username != "the_streamer" for s in remaining)
    assert exclude_user(subs, "") == subs
    assert exclude_user(subs, None) == subs


def test_numeric_usernames_stay_strings(tmp_path):
    path = tmp_path / "num.csv"
    path.write_text(
        "Username,Subscribe Date,Current Tier,Tenure,Streak,Sub Type\n"
        "30666678,2020-01-01T00:00:00Z,Tier 1,1,1,recurring\n",
        encoding="utf-8",
    )
    assert load_subscribers(path)[0].username == "30666678"

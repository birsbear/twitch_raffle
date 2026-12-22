import csv

import pytest

from twitch_raffle.models import Prize, Winner
from twitch_raffle.prizes import (
    PrizeFileError,
    add_prize,
    load_prizes,
    parse_prizes,
    returned_prize_name,
    save_winners,
)


def test_parse_prizes():
    text = "公仔,3\n\n  Steam 禮物卡 , 1 \n"
    assert parse_prizes(text) == [Prize("公仔", 3), Prize("Steam 禮物卡", 1)]


def test_prize_name_may_contain_comma():
    assert parse_prizes("A,B,2") == [Prize("A,B", 2)]


@pytest.mark.parametrize("line", ["公仔", "公仔,abc", ",3", "公仔,0"])
def test_bad_prize_lines(line):
    with pytest.raises(PrizeFileError):
        parse_prizes(line)


def test_load_prizes_with_bom(tmp_path):
    path = tmp_path / "prizes.txt"
    path.write_bytes("﻿公仔,2\n".encode())
    assert load_prizes(path) == [Prize("公仔", 2)]


WINNERS = [Winner("公仔", "alice", 1, 12), Winner("禮物卡", "bob", 3, 3)]


def test_save_winners_csv(tmp_path):
    path = tmp_path / "中獎名單.csv"
    save_winners(path, WINNERS)
    assert path.read_bytes().startswith(b"\xef\xbb\xbf")
    with open(path, encoding="utf-8-sig", newline="") as f:
        rows = list(csv.reader(f))
    assert rows == [
        ["獎項", "中獎者", "層級", "訂閱月份"],
        ["公仔", "alice", "Tier 1", "12 months"],
        ["禮物卡", "bob", "Tier 3", "3 months"],
    ]


def test_save_winners_txt(tmp_path):
    path = tmp_path / "winners.TXT"
    save_winners(path, WINNERS)
    assert path.read_text(encoding="utf-8").splitlines() == [
        "alice,公仔, Tier 1, 12 months",
        "bob,禮物卡, Tier 3, 3 months",
    ]


def test_save_winners_rejects_other_extension(tmp_path):
    with pytest.raises(ValueError):
        save_winners(tmp_path / "winners.xlsx", WINNERS)


LABELS = ["捐出來", "重抽", "Given back", "Redraw"]


@pytest.mark.parametrize(
    ("name", "label", "expected"),
    [
        ("公仔", "捐出來", "公仔 - 捐出來"),
        ("公仔 - 重抽", "捐出來", "公仔 - 捐出來"),
        ("公仔 - 捐出來", "捐出來", "公仔 - 捐出來"),
        ("公仔 - 重抽 - 捐出來", "重抽", "公仔 - 重抽"),
        ("公仔 - Redraw", "重抽", "公仔 - 重抽"),  # 切換語言前後的標記也能辨識
        ("A - B", "重抽", "A - B - 重抽"),  # 不是標記的「 - 」保留
        (" - 重抽", "重抽", " - 重抽 - 重抽"),  # 名稱本身就是標記時不去掉
    ],
)
def test_returned_prize_name(name, label, expected):
    assert returned_prize_name(name, label, LABELS) == expected


def test_add_prize_merges_same_name():
    prizes = [Prize("公仔", 1)]
    assert add_prize(prizes, "公仔 - 捐出來") == 1
    assert add_prize(prizes, "公仔 - 捐出來") == 1
    assert add_prize(prizes, "公仔", 2) == 0
    assert prizes == [Prize("公仔", 3), Prize("公仔 - 捐出來", 2)]

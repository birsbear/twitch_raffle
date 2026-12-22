"""examples/ 的假資料要能直接被抽獎器匯入。"""

from pathlib import Path

from twitch_raffle.loader import guess_broadcaster, load_subscribers
from twitch_raffle.prizes import load_prizes

EXAMPLES = Path(__file__).resolve().parent.parent / "examples"


def test_mock_subscribers_load_and_broadcaster_is_detected():
    subs = load_subscribers(EXAMPLES / "mock-subscribers.csv")
    assert len(subs) == 200
    assert guess_broadcaster(subs) == "birsbear"
    names = [s.username for s in subs]
    assert names.count("birsbear") == 2
    assert len(set(names)) == 199


def test_mock_subscribers_cover_every_filter():
    subs = load_subscribers(EXAMPLES / "mock-subscribers.csv")
    assert {s.tier for s in subs} == {1, 2, 3}
    assert {s.sub_type for s in subs} == {"recurring", "gift", "prime"}
    assert any(s.founder for s in subs)
    assert any(s.free_trial for s in subs)


def test_mock_prizes_load():
    prizes = load_prizes(EXAMPLES / "mock-prizes.txt")
    assert len(prizes) == 6
    assert all(p.count > 0 for p in prizes)


def test_japanese_mock_prizes_match_original_counts():
    original = load_prizes(EXAMPLES / "mock-prizes.txt")
    japanese = load_prizes(EXAMPLES / "mock-prizes-ja.txt")
    assert [p.count for p in japanese] == [p.count for p in original]

from pathlib import Path

import pytest

from twitch_raffle import i18n

DATA = Path(__file__).parent / "data"


@pytest.fixture
def sample_csv() -> Path:
    return DATA / "subscribers.csv"


@pytest.fixture
def legacy_csv() -> Path:
    return DATA / "subscribers_legacy.csv"


@pytest.fixture(autouse=True)
def default_language():
    """測試預設用繁體中文，結束後還原，避免語言設定影響其他測試。"""
    i18n.set_language(i18n.ZH_TW)
    yield
    i18n.set_language(i18n.ZH_TW)

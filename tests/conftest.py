from pathlib import Path

import pytest

DATA = Path(__file__).parent / "data"


@pytest.fixture
def sample_csv() -> Path:
    return DATA / "subscribers.csv"


@pytest.fixture
def legacy_csv() -> Path:
    return DATA / "subscribers_legacy.csv"

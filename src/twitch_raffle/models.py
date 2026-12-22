"""抽獎器使用的資料結構。這裡不依賴任何 UI 或檔案格式。"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from enum import Enum

TIERS = (1, 2, 3)


class MonthField(Enum):
    """抽獎時要看哪一種訂閱月數。"""

    TENURE = "tenure"  # 總訂閱月數
    STREAK = "streak"  # 連續訂閱月數


@dataclass(frozen=True)
class Subscriber:
    """訂閱者名單中的一筆資料。同一個帳號可能出現不只一筆（例如不同層級）。"""

    username: str
    subscribed_at: datetime
    tier: int
    tenure: int
    streak: int
    sub_type: str  # Twitch 匯出值：recurring / gift / prime
    founder: bool = False
    free_trial: bool = False

    @property
    def is_gift(self) -> bool:
        return self.sub_type == "gift"

    @property
    def tier_label(self) -> str:
        return f"Tier {self.tier}"

    def months(self, field: MonthField) -> int:
        return self.tenure if field is MonthField.TENURE else self.streak


@dataclass(frozen=True)
class MonthRange:
    """訂閱月數區段及其倍率，start 與 end 都包含在內。"""

    start: int
    end: int
    rate: float = 1.0
    enabled: bool = True

    def contains(self, months: int) -> bool:
        return self.start <= months <= self.end


@dataclass(frozen=True)
class Prize:
    name: str
    count: int


@dataclass(frozen=True)
class Winner:
    prize: str
    username: str
    tier: int
    months: int

    @property
    def tier_label(self) -> str:
        return f"Tier {self.tier}"

    @property
    def months_label(self) -> str:
        return f"{self.months} months"

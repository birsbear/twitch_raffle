"""獎品清單匯入與中獎名單匯出。"""

from __future__ import annotations

import csv
from collections.abc import Iterable
from pathlib import Path

from .i18n import months_text, tr
from .models import Prize, Winner


class PrizeFileError(ValueError):
    """獎品清單格式不正確。"""


def parse_prizes(text: str) -> list[Prize]:
    """解析獎品清單，每行一個獎品：`獎品名稱,數量`。空白行會略過。"""
    prizes = []
    for line_no, line in enumerate(text.splitlines(), start=1):
        if not line.strip():
            continue
        name, sep, count = line.rpartition(",")
        name = name.strip()
        if not sep or not name:
            raise PrizeFileError(tr("err.prize_format", line=line_no, text=line))
        try:
            n = int(count.strip())
        except ValueError:
            raise PrizeFileError(
                tr("err.prize_count_int", line=line_no, text=count.strip())
            ) from None
        if n <= 0:
            raise PrizeFileError(tr("err.prize_count_positive", line=line_no))
        prizes.append(Prize(name, n))
    return prizes


RETURN_SEPARATOR = " - "


def returned_prize_name(name: str, label: str, known_labels: Iterable[str]) -> str:
    """獎品退回時的新名稱：`原名稱 - 標記`。

    已經有退回標記的獎品（例如「公仔 - 重抽」再被捐出）會先去掉舊標記，
    得到「公仔 - 捐出來」，而不是一路疊加。known_labels 要包含各語言的標記。
    """
    base = name
    stripped = True
    while stripped:
        stripped = False
        for known in known_labels:
            suffix = f"{RETURN_SEPARATOR}{known}"
            if base.endswith(suffix) and len(base) > len(suffix):
                base = base[: -len(suffix)]
                stripped = True
    return f"{base}{RETURN_SEPARATOR}{label}"


def add_prize(prizes: list[Prize], name: str, count: int = 1) -> int:
    """把獎品加進清單；同名獎品合併數量。回傳該獎品在清單中的位置。"""
    for i, prize in enumerate(prizes):
        if prize.name == name:
            prizes[i] = Prize(name, prize.count + count)
            return i
    prizes.append(Prize(name, count))
    return len(prizes) - 1


def load_prizes(path: str | Path) -> list[Prize]:
    return parse_prizes(Path(path).read_text(encoding="utf-8-sig"))


def save_winners(path: str | Path, winners: Iterable[Winner]) -> None:
    """依副檔名儲存中獎名單：.csv 或 .txt。"""
    path = Path(path)
    suffix = path.suffix.lower()
    if suffix == ".csv":
        # utf-8-sig：讓 Excel 正確顯示中文
        with open(path, "w", encoding="utf-8-sig", newline="") as f:
            writer = csv.writer(f)
            writer.writerow(
                [tr(k) for k in ("export.prize", "export.winner", "export.tier", "export.months")]
            )
            for w in winners:
                writer.writerow([w.prize, w.username, w.tier_label, months_text(w.months)])
    elif suffix == ".txt":
        with open(path, "w", encoding="utf-8") as f:
            for w in winners:
                f.write(f"{w.username},{w.prize}, {w.tier_label}, {months_text(w.months)}\n")
    else:
        raise ValueError(tr("err.bad_extension", ext=path.suffix or tr("err.no_extension")))

"""開啟程式時檢查 GitHub Releases 有沒有新版本。

只對 GitHub 送一個 GET 請求讀取最新版本號，不傳送任何使用者資料。
連不上、逾時或格式不對都安靜略過，不影響抽獎。
"""

from __future__ import annotations

import json
import re
import threading
import urllib.request
from collections.abc import Callable
from dataclasses import dataclass

from PySide6.QtCore import QObject, Signal, Slot

from . import __version__

REPO = "birsbear/twitch_raffle"
LATEST_RELEASE_API = f"https://api.github.com/repos/{REPO}/releases/latest"
RELEASES_PAGE = f"https://github.com/{REPO}/releases"
TIMEOUT_SECONDS = 8

_VERSION_RE = re.compile(r"^v?(\d+(?:\.\d+)*)$")


@dataclass(frozen=True)
class Release:
    tag: str  # 例如 "v3.1.0"
    url: str  # 下載頁面
    notes: str = ""


def parse_version(text: str) -> tuple[int, ...] | None:
    """把 "v3.1.0"、"3.1" 轉成可比較的數字；不是版本號就回傳 None。"""
    match = _VERSION_RE.match(text.strip())
    if not match:
        return None
    parts = [int(p) for p in match.group(1).split(".")]
    while len(parts) > 1 and parts[-1] == 0:  # 3.1 == 3.1.0
        parts.pop()
    return tuple(parts)


def is_newer(tag: str, current: str = __version__) -> bool:
    latest, now = parse_version(tag), parse_version(current)
    return latest is not None and now is not None and latest > now


def parse_release(data: bytes) -> Release | None:
    """解析 GitHub API 的 releases/latest 回應。"""
    try:
        info = json.loads(data)
    except ValueError:
        return None
    if not isinstance(info, dict) or info.get("draft") or info.get("prerelease"):
        return None
    tag = info.get("tag_name")
    if not isinstance(tag, str) or parse_version(tag) is None:
        return None
    url = info.get("html_url")
    # 只開 GitHub 上這個專案的頁面
    if not isinstance(url, str) or not url.startswith(f"https://github.com/{REPO}/"):
        url = RELEASES_PAGE
    notes = info.get("body")
    return Release(tag=tag, url=url, notes=notes.strip() if isinstance(notes, str) else "")


def fetch_latest_release() -> bytes:
    request = urllib.request.Request(
        LATEST_RELEASE_API,
        headers={
            "Accept": "application/vnd.github+json",
            "User-Agent": f"TwitchRaffle/{__version__}",
        },
    )
    with urllib.request.urlopen(request, timeout=TIMEOUT_SECONDS) as response:
        return response.read(1_000_000)


class UpdateChecker(QObject):
    """在背景執行緒查詢最新版本；有比目前新的版本時發出 update_available。"""

    update_available = Signal(object)  # Release，在主執行緒發出
    _found = Signal(object)  # 背景執行緒 -> 主執行緒

    def __init__(
        self,
        fetch: Callable[[], bytes] = fetch_latest_release,
        current: str = __version__,
        parent: QObject | None = None,
    ) -> None:
        super().__init__(parent)
        self._fetch = fetch
        self._current = current
        # 接收者是自己（屬於主執行緒），所以背景執行緒發出的 _found 會排隊到主執行緒處理
        self._found.connect(self._on_found)

    def check(self) -> Release | None:
        """同步查詢（在背景執行緒呼叫）。"""
        try:
            release = parse_release(self._fetch())
        except Exception:  # 網路錯誤、逾時、404（還沒有任何 Release）都略過
            return None
        if release is None or not is_newer(release.tag, self._current):
            return None
        self._found.emit(release)
        return release

    @Slot(object)
    def _on_found(self, release: Release) -> None:
        self.update_available.emit(release)

    def start(self) -> None:
        threading.Thread(target=self.check, name="update-check", daemon=True).start()

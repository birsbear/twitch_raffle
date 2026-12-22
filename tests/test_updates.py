"""檢查更新：版本比較、GitHub 回應解析、背景執行緒把結果交回主執行緒。"""

import json
import os
import threading
import time
import tomllib
from pathlib import Path

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication  # noqa: E402

from twitch_raffle import __version__  # noqa: E402
from twitch_raffle.updates import (  # noqa: E402
    RELEASES_PAGE,
    Release,
    UpdateChecker,
    is_newer,
    parse_release,
    parse_version,
)

ROOT = Path(__file__).resolve().parent.parent


@pytest.fixture(scope="module")
def qapp():
    return QApplication.instance() or QApplication([])


def release_json(tag="v3.1.0", **extra) -> bytes:
    info = {
        "tag_name": tag,
        "html_url": f"https://github.com/birsbear/twitch_raffle/releases/tag/{tag}",
        "body": "  新增檢查更新  ",
        "draft": False,
        "prerelease": False,
    }
    info.update(extra)
    return json.dumps(info).encode()


def test_package_version_matches_pyproject():
    """發佈時兩邊都要改，版本號不一致會讓檢查更新判斷錯誤。"""
    project = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    assert project["project"]["version"] == __version__


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("v3.1.0", (3, 1)),
        ("3.1", (3, 1)),
        ("V3.0.0".lower(), (3,)),
        ("v10.2.3", (10, 2, 3)),
        ("v3.1.0-beta", None),
        ("latest", None),
        ("", None),
    ],
)
def test_parse_version(text, expected):
    assert parse_version(text) == expected


@pytest.mark.parametrize(
    ("tag", "current", "newer"),
    [
        ("v3.0.1", "3.0.0", True),
        ("v3.1", "3.0.9", True),
        ("v3.10.0", "3.9.0", True),  # 數字比較，不是字串比較
        ("v4.0.0", "3.99.99", True),
        ("v3.0.0", "3.0.0", False),
        ("v3.0", "3.0.0", False),
        ("v2.5.0", "3.0.0", False),
        ("nightly", "3.0.0", False),
    ],
)
def test_is_newer(tag, current, newer):
    assert is_newer(tag, current) is newer


def test_parse_release():
    release = parse_release(release_json())
    assert release == Release(
        tag="v3.1.0",
        url="https://github.com/birsbear/twitch_raffle/releases/tag/v3.1.0",
        notes="新增檢查更新",
    )


@pytest.mark.parametrize(
    "data",
    [
        release_json(draft=True),
        release_json(prerelease=True),
        release_json(tag="not-a-version"),
        b'{"message": "Not Found"}',  # 還沒有任何 Release
        b"<html>",
        b"[]",
    ],
)
def test_parse_release_rejects(data):
    assert parse_release(data) is None


def test_parse_release_only_opens_this_repo():
    release = parse_release(release_json(html_url="https://evil.example/download"))
    assert release.url == RELEASES_PAGE


def collect(checker):
    found = []
    checker.update_available.connect(found.append)
    return found


def test_check_reports_newer_release(qapp):
    checker = UpdateChecker(fetch=release_json, current="3.0.0")
    found = collect(checker)
    assert checker.check().tag == "v3.1.0"
    qapp.processEvents()
    assert [r.tag for r in found] == ["v3.1.0"]


@pytest.mark.parametrize("current", ["3.1.0", "3.2.0"])
def test_check_ignores_same_or_older(qapp, current):
    checker = UpdateChecker(fetch=release_json, current=current)
    found = collect(checker)
    assert checker.check() is None
    qapp.processEvents()
    assert found == []


def test_check_is_silent_when_offline(qapp):
    def offline():
        raise OSError("no network")

    checker = UpdateChecker(fetch=offline, current="3.0.0")
    found = collect(checker)
    assert checker.check() is None
    qapp.processEvents()
    assert found == []


def test_start_runs_in_background_and_reports_on_main_thread(qapp):
    fetch_threads = []

    def fetch():
        fetch_threads.append(threading.current_thread())
        return release_json()

    checker = UpdateChecker(fetch=fetch, current="3.0.0")
    received_on = []
    checker.update_available.connect(lambda _r: received_on.append(threading.current_thread()))
    checker.start()
    deadline = time.monotonic() + 5
    while not received_on and time.monotonic() < deadline:
        qapp.processEvents()
        time.sleep(0.01)
    assert fetch_threads and fetch_threads[0] is not threading.main_thread()
    assert received_on == [threading.main_thread()]

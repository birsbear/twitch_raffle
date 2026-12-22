import re
import string

import pytest

from twitch_raffle import i18n
from twitch_raffle.i18n import EN, JA, LANGUAGES, MESSAGES, ZH_TW, detect_language, tr


def fields(text):
    return {name for _, name, _, _ in string.Formatter().parse(text) if name}


@pytest.mark.parametrize("key", sorted(MESSAGES))
def test_every_message_has_all_languages_with_same_placeholders(key):
    texts = MESSAGES[key]
    assert set(texts) == set(LANGUAGES)
    expected = fields(texts[ZH_TW])
    for lang, text in texts.items():
        assert fields(text) == expected, f"{key} [{lang}] 的參數和中文不一致"


def test_tr_uses_current_language():
    assert tr("ui.btn_prize_add") == "新增"
    i18n.set_language(EN)
    assert tr("ui.btn_prize_add") == "Add"
    i18n.set_language(JA)
    assert tr("subs.count", drawable=3, total=5) == "抽選対象 3 人／名簿 5 件"


def test_unknown_language_falls_back_to_default():
    i18n.set_language("fr")
    assert i18n.current_language() == ZH_TW


@pytest.mark.parametrize(
    ("locale", "expected"),
    [("zh_TW", ZH_TW), ("zh-Hant-TW", ZH_TW), ("zh_CN", ZH_TW), ("ja_JP", JA), ("en_US", EN),
     ("fr_FR", EN), ("C", EN)],
)  # fmt: skip
def test_detect_language(locale, expected):
    assert detect_language(locale) == expected


def test_ui_keys_match_widget_names():
    """ui.<objectName> 的 key 必須對應到 .ui 檔裡真的存在的元件，避免改名後翻譯失效。"""
    from pathlib import Path

    ui_text = (Path(i18n.__file__).parent / "ui" / "main_window.ui").read_text(encoding="utf-8")
    names = set(re.findall(r'name="(\w+)"', ui_text))
    for key in MESSAGES:
        if key.startswith("ui."):
            assert key.split(".")[1] in names, key


def test_empty_translation_is_respected():
    i18n.set_language(EN)
    assert tr("ui.spin_prize_count.suffix") == ""


def test_no_mnemonic_ampersand_in_titles():
    """群組標題與按鈕中的 & 會被 Qt 當成快捷鍵記號而消失。"""
    for key, texts in MESSAGES.items():
        if key.startswith("ui."):
            for text in texts.values():
                assert "&" not in text, key

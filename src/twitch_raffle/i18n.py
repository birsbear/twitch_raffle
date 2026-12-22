"""多語系文字：繁體中文、English、日本語。

用法：`tr("key", 參數=值)`。新增文字時三種語言都要填，測試會檢查。
介面元件的文字以 `ui.<objectName>` 為 key，後綴 `.tip`／`.placeholder`／`.suffix`
分別對應提示文字、輸入框提示、數字框後綴；app.py 會依 objectName 自動套用。
"""

from __future__ import annotations

ZH_TW, EN, JA = "zh_TW", "en", "ja"
DEFAULT_LANGUAGE = ZH_TW
LANGUAGES = {ZH_TW: "繁體中文", EN: "English", JA: "日本語"}  # 永遠以各自的語言顯示

_current = DEFAULT_LANGUAGE


def set_language(code: str) -> None:
    global _current
    _current = code if code in LANGUAGES else DEFAULT_LANGUAGE


def current_language() -> str:
    return _current


def detect_language(locale_name: str) -> str:
    """把系統語系（例如 ja_JP、zh_TW、en_US）對應到支援的語言；不支援的用英文。"""
    name = locale_name.replace("-", "_").lower()
    if name.startswith("ja"):
        return JA
    if name.startswith("zh"):
        return ZH_TW
    return EN


def has(key: str) -> bool:
    return key in MESSAGES


def tr(key: str, **params: object) -> str:
    texts = MESSAGES[key]
    # 用 in 判斷而不是 or：空字串是合法翻譯（例如英文的數量不需要單位）
    text = texts[_current] if _current in texts else texts[DEFAULT_LANGUAGE]
    return text.format(**params) if params else text


def months_text(n: int) -> str:
    return tr("fmt.months", n=n)


def _m(zh: str, en: str, ja: str) -> dict[str, str]:
    return {ZH_TW: zh, EN: en, JA: ja}


MESSAGES: dict[str, dict[str, str]] = {
    # ---------------------------------------------------------------- 視窗與上方列
    "window.title": _m("Twitch 訂閱抽獎器", "Twitch Sub Raffle", "Twitch サブスク抽選"),
    "ui.label_theme": _m("主題：", "Theme:", "テーマ："),
    "ui.label_language": _m("語言：", "Language:", "言語："),
    "theme.system": _m("跟隨系統", "System", "システム設定"),
    "theme.light": _m("淺色", "Light", "ライト"),
    "theme.dark": _m("深色", "Dark", "ダーク"),
    # ---------------------------------------------------------------- 訂閱名單
    "ui.group_subs": _m("訂閱名單", "Subscribers", "サブスクライバー"),
    "ui.btn_load_subs": _m("匯入名單…", "Import list…", "名簿を読み込む…"),
    "ui.btn_load_subs.tip": _m(
        "匯入 Twitch 創作者後台下載的訂閱者名單 CSV",
        "Import the subscriber list CSV downloaded from the Twitch Creator Dashboard",
        "Twitch クリエイターダッシュボードからダウンロードしたサブスクライバー一覧 CSV を読み込みます",
    ),
    "ui.label_broadcaster": _m("排除實況主：", "Exclude broadcaster:", "除外する配信者："),
    "ui.edit_broadcaster.placeholder": _m(
        "匯入名單後自動判斷", "Detected after import", "読み込み後に自動判定"
    ),
    "ui.edit_broadcaster.tip": _m(
        "此帳號不會參加抽獎。匯入名單時會以訂閱日期最早的帳號自動判斷，判斷錯誤可手動修改。",
        "This account never wins. On import it is guessed as the account with the earliest "
        "subscribe date — edit it if the guess is wrong.",
        "このアカウントは抽選対象外です。読み込み時にサブスク日が最も古いアカウントを"
        "自動判定します。間違っている場合は手動で修正してください。",
    ),
    "ui.label_mode": _m("月數依據：", "Count months by:", "月数の基準："),
    "ui.radio_tenure": _m("總訂閱時間", "Total (tenure)", "累計月数"),
    "ui.radio_streak": _m("連續訂閱時間", "Streak", "連続月数"),
    "ui.label_sub_count": _m("尚未匯入名單", "No list imported yet", "名簿が未読み込みです"),
    "subs.count": _m(
        "可抽獎 {drawable} 人／名單 {total} 筆",
        "{drawable} eligible / {total} rows",
        "抽選対象 {drawable} 人／名簿 {total} 件",
    ),
    "ui.edit_search.placeholder": _m("輸入完整 ID", "Exact ID", "ID を完全一致で入力"),
    "ui.btn_search": _m("搜尋", "Find", "検索"),
    "msg.search_not_found": _m(
        "找不到「{id}」：{reason}",
        "“{id}” not found: {reason}",
        "「{id}」が見つかりません：{reason}",
    ),
    "search.missing": _m(
        "名單中沒有這個 ID", "this ID is not in the list", "名簿にこの ID はありません"
    ),
    "search.broadcaster": _m(
        "這是實況主帳號，已排除",
        "it is the broadcaster account, which is excluded",
        "配信者のアカウントのため除外されています",
    ),
    "search.drawn": _m(
        "已經中獎（或已捐出），不在抽獎名單中",
        "already won (or gave a prize back), so it is no longer in the draw",
        "すでに当選済み（または辞退済み）のため対象外です",
    ),
    "search.filtered": _m(
        "不符合目前的篩選條件（層級、月數或排除設定）",
        "it does not match the current filters (tier, months or exclusions)",
        "現在の条件（ティア・月数・除外設定）に該当しません",
    ),
    "header.id": _m("ID", "ID", "ID"),
    "header.months": _m("月份", "Months", "月数"),
    "header.tier": _m("層級", "Tier", "ティア"),
    "header.type": _m("類別", "Type", "種類"),
    # ---------------------------------------------------------------- 獎品
    "ui.group_prizes": _m("獎品清單", "Prizes", "景品"),
    "ui.edit_prize_name.placeholder": _m("獎品名稱", "Prize name", "景品名"),
    "ui.spin_prize_count.suffix": _m(" 個", "", " 個"),
    "ui.btn_prize_add": _m("新增", "Add", "追加"),
    "ui.btn_prize_load": _m("匯入獎品…", "Import prizes…", "景品を読み込む…"),
    "ui.btn_prize_load.tip": _m(
        "匯入文字檔，每行一個獎品：獎品名稱,數量",
        "Import a text file with one prize per line: name,count",
        "テキストファイルを読み込みます（1 行に 1 景品：景品名,数量）",
    ),
    "header.prize": _m("獎品", "Prize", "景品"),
    "header.count": _m("數量", "Qty", "数量"),
    # ---------------------------------------------------------------- 層級與倍率
    "ui.group_tiers": _m("訂閱階級與倍率", "Tiers and multipliers", "ティアと倍率"),
    "ui.chk_free_trial": _m(
        "排除免費試用訂閱", "Exclude free-trial subs", "無料体験サブスクを除外"
    ),
    "ui.btn_tier_all": _m("全選", "Select all", "すべて選択"),
    "ui.btn_tier_reset": _m("倍率歸 1", "Reset to ×1", "倍率を 1 に戻す"),
    # ---------------------------------------------------------------- 訂閱時間
    "ui.group_months": _m("訂閱時間", "Subscription length", "サブスク期間"),
    "ui.chk_gift": _m(
        "排除被送訂閱且月數未滿（不含）",
        "Exclude gifted subs with fewer than",
        "ギフトサブで次の月数未満を除外",
    ),
    "ui.spin_gift_months.suffix": _m(" 個月", " months", " か月"),
    "header.start": _m("開始月份", "From", "開始月"),
    "header.end": _m("結束月份", "To", "終了月"),
    "header.rate": _m("倍率", "Multiplier", "倍率"),
    "ui.btn_range_add": _m("新增", "Add", "追加"),
    "ui.btn_range_add.tip": _m(
        "把最後一個區段切出 3 個月，後面接一個新區段",
        "Split 3 months off the last range and add a new range after it",
        "最後の区間から 3 か月を切り出し、その後ろに新しい区間を追加します",
    ),
    "ui.btn_range_del": _m("刪除", "Delete", "削除"),
    "ui.btn_range_del.tip": _m(
        "刪除最後一個區段", "Delete the last range", "最後の区間を削除します"
    ),
    "ui.btn_range_all": _m("全選", "Select all", "すべて選択"),
    "ui.btn_range_default": _m("預設", "Defaults", "初期値"),
    # ---------------------------------------------------------------- 抽獎
    "ui.group_draw": _m("分子在這裡", "Winners", "当選者"),
    "ui.btn_draw": _m("分子滾出來", "Draw one", "1 人抽選"),
    "ui.btn_draw.tip": _m(
        "從選取的獎品抽出一位",
        "Draw one winner for the selected prize",
        "選択した景品の当選者を 1 人抽選します",
    ),
    "ui.btn_draw_all": _m("分子全滾出來", "Draw all", "まとめて抽選"),
    "ui.btn_draw_all.tip": _m(
        "把選取的獎品全部抽完",
        "Draw winners for every remaining unit of the selected prize",
        "選択した景品の残りをすべて抽選します",
    ),
    "ui.btn_donate": _m("捐出來", "Give back", "辞退"),
    "ui.btn_donate.tip": _m(
        "選取的得獎者放棄獎品：獎品回到獎品清單（名稱加上「- 捐出來」），此人不會再被抽到",
        "The selected winner gives the prize back: it returns to the prize list "
        "(marked “- Given back”) and this person will not be drawn again",
        "選択した当選者が景品を辞退します：景品は景品リストに戻り（「- 辞退」付き）、"
        "この人は再度抽選されません",
    ),
    "ui.btn_redraw": _m("重抽", "Redraw", "再抽選"),
    "ui.btn_redraw.tip": _m(
        "取消選取的得獎者：獎品回到獎品清單（名稱加上「- 重抽」），此人重新加入抽獎",
        "Cancel the selected win: the prize returns to the prize list (marked “- Redraw”) "
        "and this person can be drawn again",
        "選択した当選を取り消します：景品は景品リストに戻り（「- 再抽選」付き）、"
        "この人は再び抽選対象になります",
    ),
    "prize.mark.donate": _m("捐出來", "Given back", "辞退"),
    "prize.mark.redraw": _m("重抽", "Redraw", "再抽選"),
    "banner.hint": _m(
        "選好獎品後按「分子滾出來」",
        "Select a prize, then click “Draw one”",
        "景品を選んで「1 人抽選」を押してください",
    ),
    "banner.winner": _m(
        "🎉 {user} 抽中 {prize}", "🎉 {user} won {prize}", "🎉 {user} さんが {prize} に当選"
    ),
    "header.award": _m("獎項", "Prize", "景品"),
    "header.winner": _m("中獎者", "Winner", "当選者"),
    "header.length": _m("訂閱時間", "Months", "期間"),
    "ui.btn_winners_clear": _m("清除名單", "Clear", "クリア"),
    "ui.btn_winners_clear.tip": _m(
        "清除中獎名單，中獎者會重新加入抽獎",
        "Clear the winners; they become eligible again",
        "当選者一覧をクリアし、当選者を抽選対象に戻します",
    ),
    "ui.btn_winners_save": _m("儲存名單…", "Save…", "保存…"),
    "fmt.months": _m("{n} months", "{n} months", "{n} か月"),
    # ---------------------------------------------------------------- 對話框
    "dlg.open_subs": _m("開啟訂閱者名單", "Open subscriber list", "サブスクライバー一覧を開く"),
    "dlg.open_prizes": _m("開啟獎品清單", "Open prize list", "景品リストを開く"),
    "dlg.save_winners": _m("儲存中獎名單", "Save winners", "当選者一覧を保存"),
    "filter.subs": _m(
        "訂閱者名單 (*.csv)", "Subscriber list (*.csv)", "サブスクライバー一覧 (*.csv)"
    ),
    "filter.csv": _m("CSV 檔 (*.csv)", "CSV file (*.csv)", "CSV ファイル (*.csv)"),
    "filter.txt": _m("文字檔 (*.txt)", "Text file (*.txt)", "テキストファイル (*.txt)"),
    "msg.notice": _m("提示", "Notice", "お知らせ"),
    "msg.error": _m("錯誤", "Error", "エラー"),
    "msg.read_failed": _m("讀取失敗", "Could not read file", "読み込み失敗"),
    "msg.read_subs_failed": _m(
        "無法讀取訂閱者名單：\n{error}",
        "Could not read the subscriber list:\n{error}",
        "サブスクライバー一覧を読み込めません：\n{error}",
    ),
    "msg.read_prizes_failed": _m(
        "無法讀取獎品清單：\n{error}",
        "Could not read the prize list:\n{error}",
        "景品リストを読み込めません：\n{error}",
    ),
    "msg.save_failed": _m("存檔失敗", "Save failed", "保存失敗"),
    "msg.save_failed_body": _m(
        "無法儲存檔案：\n{error}",
        "Could not save the file:\n{error}",
        "ファイルを保存できません：\n{error}",
    ),
    "msg.saved": _m("成功", "Saved", "保存完了"),
    "msg.saved_body": _m("存檔成功", "Saved successfully.", "保存しました。"),
    # ---------------------------------------------------------------- 檢查更新
    "update.title": _m("有新版本", "Update available", "新しいバージョン"),
    "update.body": _m(
        "有新版本 {latest} 可以下載（目前是 {current}）。",
        "Version {latest} is available (you have {current}).",
        "新しいバージョン {latest} があります（現在は {current}）。",
    ),
    "update.hint": _m(
        "要前往下載頁面嗎？",
        "Open the download page?",
        "ダウンロードページを開きますか？",
    ),
    "update.download": _m("前往下載", "Download", "ダウンロード"),
    "update.skip": _m("略過這個版本", "Skip this version", "このバージョンをスキップ"),
    "update.later": _m("稍後提醒", "Remind me later", "後で通知"),
    "msg.no_candidates": _m(
        "沒有可以抽獎的訂閱者了（或倍率都是 0）",
        "No one left to draw (or every multiplier is 0).",
        "抽選できる人がいません（または倍率がすべて 0 です）。",
    ),
    "msg.cannot_add": _m("無法新增", "Cannot add", "追加できません"),
    "msg.cannot_add_body": _m(
        "最後一個區段已經不到 {max} 個月",
        "The last range is too short to split (limit: {max} months).",
        "最後の区間が短すぎて分割できません（上限 {max} か月）。",
    ),
    "msg.last_range": _m(
        "再刪乾脆別抽獎啦~~~",
        "You need at least one range!",
        "区間は最低 1 つ必要です！",
    ),
    # ---------------------------------------------------------------- 檔案格式錯誤
    "err.missing_columns": _m(
        "缺少欄位：{columns}", "Missing columns: {columns}", "列がありません：{columns}"
    ),
    "err.bad_row": _m(
        "第 {line} 行資料格式錯誤：{error}",
        "Line {line} is invalid: {error}",
        "{line} 行目の形式が正しくありません：{error}",
    ),
    "err.unknown_tier": _m(
        "未知的訂閱層級「{tier}」", "Unknown tier “{tier}”", "不明なティア「{tier}」"
    ),
    "err.prize_format": _m(
        "第 {line} 行格式應為「獎品名稱,數量」：{text}",
        "Line {line} should be “name,count”: {text}",
        "{line} 行目は「景品名,数量」の形式にしてください：{text}",
    ),
    "err.prize_count_int": _m(
        "第 {line} 行的數量不是整數：{text}",
        "Line {line}: the count is not a whole number: {text}",
        "{line} 行目の数量が整数ではありません：{text}",
    ),
    "err.prize_count_positive": _m(
        "第 {line} 行的數量必須大於 0",
        "Line {line}: the count must be greater than 0",
        "{line} 行目の数量は 1 以上にしてください",
    ),
    "err.bad_extension": _m(
        "不支援的副檔名：{ext}，請用 .csv 或 .txt",
        "Unsupported file type: {ext}. Use .csv or .txt.",
        "対応していない拡張子です：{ext}（.csv または .txt を使用してください）",
    ),
    "err.no_extension": _m("（無）", "(none)", "（なし）"),
    # ---------------------------------------------------------------- 匯出欄位
    "export.prize": _m("獎項", "Prize", "景品"),
    "export.winner": _m("中獎者", "Winner", "当選者"),
    "export.tier": _m("層級", "Tier", "ティア"),
    "export.months": _m("訂閱月份", "Months", "月数"),
}

# twitch_raffle

Twitch 訂閱抽獎器：匯入訂閱者名單後，可以依訂閱層級和訂閱月數設定抽獎倍率。

| 淺色 | 深色 |
|---|---|
| ![淺色主畫面](docs/screenshot-light.png) | ![深色主畫面](docs/screenshot-dark.png) |

（截圖使用隨機產生的假資料）

## 操作示範

用 `examples/` 的假資料示範如何設定倍率、抽獎、捐出與重抽。[觀看高畫質 MP4](docs/demo.mp4)

日本語版：[demo-ja.mp4](docs/demo-ja.mp4) / [GIF](docs/demo-ja.gif)

![從匯入名單到抽獎、搜尋訂閱者與切換介面語言](docs/demo.gif)

## 使用方式

1. 到 Twitch 創作者後台：**分析 → 收益 → 訂閱**，下載訂閱者名單 CSV。
2. 開啟抽獎器，按「匯入名單」選擇該 CSV。
   - 程式會以訂閱日期最早的帳號推測實況主本人，顯示在「排除實況主」欄位並排除；判斷錯誤可以直接修改。
3. 設定抽獎條件：
   - **訂閱階級**：勾選參加的層級，並設定各層級倍率。可勾選「排除免費試用訂閱」。
   - **訂閱時間**：選擇看「總訂閱時間」或「連續訂閱時間」，並設定各月數區段的倍率。
   - **排除被送訂閱**：送禮訂閱且月數未滿（不含）設定值的人不參加抽獎。
4. 新增獎品，或用「匯入獎品」讀取文字檔（每行 `獎品名稱,數量`）。
5. 選擇獎品後按「分子滾出來」抽一位，或「分子全滾出來」抽完該獎品。中獎者不會再被抽到。
6. 在中獎名單選取一位得獎者，可以按右上角的：
   - **捐出來**：得獎者放棄獎品。獎品回到獎品清單（名稱加上「- 捐出來」），此人不會再被抽到。
   - **重抽**：取消這次中獎。獎品回到獎品清單（名稱加上「- 重抽」），此人重新加入抽獎。
7. 「儲存名單」可把中獎名單存成 CSV 或 TXT。

訂閱名單上方的搜尋欄可以輸入**完整 ID**（不分大小寫）跳到該位置；同一個 ID 有多筆時，再按一次搜尋會跳到下一筆。找不到時會說明原因（不在名單、是實況主、已中獎或不符合篩選條件）。

右上角可以切換**語言**（繁體中文／English／日本語）和**主題**（跟隨系統／淺色／深色）。選擇會記在本機，下次開啟沿用；第一次開啟時語言依系統語系決定。

每次開啟程式會到 [GitHub Releases](https://github.com/birsbear/twitch_raffle/releases) 查詢有沒有新版本，有的話跳出提醒，可以選擇**前往下載**、**略過這個版本**（之後只會提醒更新的版本）或**稍後提醒**。這個檢查只讀取最新版本號，不會傳送任何使用者或名單資料；沒有網路時會直接略過。

每位訂閱者的中獎權重 = 層級倍率 × 月數區段倍率，使用作業系統的密碼學亂數來源（`random.SystemRandom`）抽出。

## 開發

需要 [uv](https://docs.astral.sh/uv/)。

```sh
uv sync                 # 建立虛擬環境並安裝依賴
uv run twitch-raffle    # 執行程式
uv run pytest           # 執行測試
uv run ruff check .     # 程式碼檢查
uv run ruff format .    # 自動排版
```

### 試玩用的假資料

`examples/` 有可以直接匯入的假資料：

- `mock-subscribers.csv`：200 筆假訂閱者名單，實況主是 `birsbear`（出現兩次，和實際匯出的名單一樣），涵蓋 Tier 1–3、recurring／gift／prime、Founder 與免費試用。
- `mock-prizes.txt`：繁體中文假獎品清單。
- `mock-prizes-ja.txt`：日文假獎品清單，數量和繁體中文版相同。

重新產生 `mock-subscribers.csv` 和 `mock-prizes.txt`（固定亂數種子，結果相同）：

```sh
uv run python scripts/mock_data.py
```

### 更新 README 截圖

```sh
uv run python scripts/demo_screenshot.py
```

用隨機產生的假名單截圖，存到 `docs/screenshot-light.png` 與 `docs/screenshot-dark.png`。

以下指令會用 `examples/` 的假資料重新錄製 `docs/demo.mp4` 與 `docs/demo.gif`。

```sh
uv run --no-sync --with imageio-ffmpeg python scripts/demo_video.py
```

加上 `--language ja` 會用日文介面與日文獎品清單錄製 `docs/demo-ja.mp4` 和 `docs/demo-ja.gif`。

```sh
uv run --no-sync --with imageio-ffmpeg python scripts/demo_video.py --language ja
```

### 打包成 exe

```sh
uv run pyinstaller twitch_raffle.spec --noconfirm
```

產出 `dist/TwitchRaffle.exe`，不需要安裝 Python 即可執行。

### 發佈新版本

檢查更新是比對 GitHub 最新 Release 的 tag 與程式內的版本號：

1. 同時修改 `pyproject.toml` 的 `version` 與 `src/twitch_raffle/__init__.py` 的 `__version__`（測試會檢查兩者一致）。
2. 打包 exe。
3. 在 GitHub 建立 Release，tag 用 `v` 加版本號（例如 `v3.1.0`），附上 `TwitchRaffle.exe`，Release 說明會顯示在提醒對話框的「顯示詳情」。草稿與 pre-release 不會觸發提醒。

### 專案結構

```
src/twitch_raffle/
  models.py      資料結構（Subscriber、MonthRange、Prize、Winner）
  loader.py      讀取 Twitch 訂閱者名單 CSV、推測實況主
  raffle.py      抽獎規則：篩選資格、計算權重、加權抽獎
  prizes.py      獎品清單匯入、中獎名單匯出
  updates.py     開啟時檢查 GitHub 有沒有新版本
  app.py         PySide6 主視窗（只處理 UI）
  i18n.py        介面文字（繁中／英／日），新增文字時三種語言都要填
  ui/main_window.ui   介面檔，可用 Qt Designer（pyside6-designer）編輯
tests/           pytest 測試，使用假資料
examples/        試玩用的假名單與假獎品清單
scripts/         產生假資料、README 截圖與示範影片的腳本
```

> 真實的訂閱者名單含有觀眾帳號，請勿提交到 repo（`.gitignore` 已排除 `subscriber-list*.csv`）。

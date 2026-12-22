# PyInstaller 打包設定：uv run pyinstaller twitch_raffle.spec
# 產出 dist/TwitchRaffle.exe（單一執行檔，免安裝 Python）

a = Analysis(
    ["src/twitch_raffle/__main__.py"],
    pathex=["src"],
    datas=[
        ("src/twitch_raffle/ui/main_window.ui", "twitch_raffle/ui"),
        ("src/twitch_raffle/resources/icon.ico", "twitch_raffle/resources"),
    ],
    hiddenimports=["PySide6.QtUiTools", "PySide6.QtXml"],
    excludes=["tkinter", "PySide6.QtWebEngineCore", "PySide6.Qt3DCore", "PySide6.QtQuick"],
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    name="TwitchRaffle",
    icon="src/twitch_raffle/resources/icon.ico",
    console=False,
    upx=False,
)

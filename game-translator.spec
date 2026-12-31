# Makes dist/game-translator.exe: uv run pyinstaller --noconfirm game-translator.spec
from PyInstaller.utils.hooks import collect_data_files

analysis = Analysis(
    ["src/game_translator/__main__.py"],
    datas=collect_data_files("game_translator"),  # The page, its font and the game plugins.
)
EXE(
    PYZ(analysis.pure),
    analysis.scripts,
    analysis.binaries,
    analysis.datas,
    name="game-translator",
    icon="src/game_translator/ui/icon.ico",
    console=False,
)

"""Install the in-game text plugin into Unreal games, and take it out again."""

import configparser
import io
import json
import os
import re
import shutil
from collections.abc import Mapping
from pathlib import Path

from game_translator.games import Game
from game_translator.model import Progress
from game_translator.unity_mod import RECORD, ModError, Package, fetch, unpack

# Raise this when the installed files or settings change, so older installs are renewed.
_VERSION = 1
_UE4SS = "https://github.com/UE4SS-RE/RE-UE4SS/releases/download/v4.0.0"
# Downloaded, not shipped with the app: parts of it fall under Epic's license terms.
UE4SS = Package(
    f"{_UE4SS}/UE4SS_v4.0.0.zip",
    "251ad0d1381a241750e036f5918cbf2b5d7ec58ebc608cb2dd09d459d0c81e45",
)
# Settings by the UE4SS project for games whose developers changed the engine.
GAME_CONFIGS = Package(
    f"{_UE4SS}/zCustomGameConfigs.zip",
    "1fd90a875138534cc11a7aee802bfb4b4f08e8614ff1709796fb363e2dab9c2d",
)
# Its titles that differ from the names on Steam.
_STEAM_NAMES = {
    "Crash Bandicoot 4": "Crash Bandicoot 4: It's About Time",
    "CthulhuTCA": "Cthulhu: The Cosmic Abyss",
    "Final Fantasy 7 Rebirth": "FINAL FANTASY VII REBIRTH",
    "Final Fantasy 7 Remake": "FINAL FANTASY VII REMAKE INTERGRADE",
    "Kingdom Hearts 3": "KINGDOM HEARTS III + Re Mind (DLC)",
    "MetalGearSolidDelta": "METAL GEAR SOLID Δ: SNAKE EATER",
    "MortalShell2": "Mortal Shell II",
    "Stalker2": "S.T.A.L.K.E.R. 2: Heart of Chornobyl",
    "The Outer Worlds Spacer's Choice": "The Outer Worlds: Spacer's Choice Edition",
    "TitanQuest2": "Titan Quest II",
    "Walking Dead Saints & Sinners": "The Walking Dead: Saints & Sinners",
    "Wukong": "Black Myth: Wukong",
}
_SETTINGS = "ue4ss/UE4SS-settings.ini"
# The sample mods are left out: they add cheats and a console to the game.
_UE4SS_FILES = ("dwmapi.dll", "ue4ss/UE4SS.dll", "ue4ss/LICENSE")
_PLUGIN = Path(__file__).parent / "plugins/unreal/main.lua"
_FOLDER = "ue4ss/Mods/GameTranslator"

_WINDOWS = Path(os.environ.get("SYSTEMROOT", r"C:\Windows"))
# The font for letters that the game's own fonts lack, and a letter to test those fonts with.
_FONTS = {
    "ko": ("malgun.ttf", "뷁"),
    "en": ("malgun.ttf", "A"),
    "ja": ("YuGothM.ttc", "ゑ"),
    "zh": ("msyh.ttc", "龙"),
}


def exchange_folder(game: Game) -> Path:
    """Return the folder of the files through which the running plugin asks for translations."""
    return _exe_folder(game) / _FOLDER


def installed_language(game: Game) -> str | None:
    """Return the target language of a complete, up-to-date install, or None."""
    path = game.folder / RECORD
    if not path.exists():
        return None
    record = json.loads(path.read_text(encoding="utf-8"))
    if record.get("version") != _VERSION:
        return None
    # Virus scanners and game updates change files too.
    files = (*_UE4SS_FILES, _SETTINGS, f"{_FOLDER}/Scripts/main.lua")
    complete = all((_exe_folder(game) / name).exists() for name in files)
    return record["target"] if complete else None


def check_supported(game: Game) -> None:
    if game.anti_cheat:
        raise ModError(f"계정이 정지될 수 있어 번역하지 않습니다. 이유: {game.anti_cheat}")
    folder = _exe_folder(game)
    if not (folder / _FOLDER).exists() and any(
        (folder / name).exists() for name in ("dwmapi.dll", "UE4SS.dll", "ue4ss")
    ):
        raise ModError("다른 모드 도구(UE4SS)가 이미 있는 게임은 아직 번역할 수 없습니다.")
    if not (_WINDOWS / "System32/msvcp140_atomic_wait.dll").exists():
        raise ModError("먼저 'Microsoft Visual C++ 재배포 가능 패키지(x64)'를 설치해 주세요.")
    try:
        str(folder).encode("mbcs", "strict")
    except UnicodeEncodeError as error:
        # UE4SS opens its files by names in the code page of Windows.
        raise ModError("게임 폴더 이름에 이 Windows에서 쓸 수 없는 글자가 있습니다.") from error


def install(
    game: Game,
    downloads: Path,
    *,
    port: int,
    target: str,
    official: Mapping[str, str],
    progress: Progress = lambda done, total: None,
) -> None:
    """Add the plugin to a closed game. It only adds files, so no game file changes.

    port and official are not needed: the plugin exchanges texts through files.
    """
    check_supported(game)
    if game.running:
        raise ModError("게임을 먼저 꺼 주세요.")
    # Fetched before anything changes, so a failed download does not cost a working install.
    ue4ss = unpack(fetch(UE4SS, downloads))
    changes = _game_config(game, unpack(fetch(GAME_CONFIGS, downloads)))
    font, sample = _FONTS[target]
    config = (
        f'return {{ font = "{(_WINDOWS / "Fonts" / font).as_posix()}", sample = "{sample}" }}\n'
    )
    # The plugin first, as its folder shows that the rest is ours. The loader last, so that an
    # interrupted install does not start with the game.
    files = {
        f"{_FOLDER}/enabled.txt": b"",
        f"{_FOLDER}/Scripts/main.lua": _PLUGIN.read_bytes(),
        f"{_FOLDER}/Scripts/config.lua": config.encode(),
        **changes,
        _SETTINGS: _settings(ue4ss[_SETTINGS], changes.get(_SETTINGS, b"")),
        **{name: ue4ss[name] for name in reversed(_UE4SS_FILES)},
    }
    uninstall(game)
    folder = _exe_folder(game)
    # The record goes first, so an interrupted install can still be undone.
    record = {"target": target, "folder": folder.relative_to(game.folder).as_posix()}
    _write_record(game, record)
    for name, data in files.items():
        path = folder / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
    # Only a complete install has a version, so an interrupted one is done again.
    _write_record(game, record | {"version": _VERSION})


def uninstall(game: Game) -> None:
    """Remove the plugin and, unless the player has added mods to it, UE4SS with its log and cache."""
    if game.running:
        raise ModError("게임을 먼저 꺼 주세요.")
    path = game.folder / RECORD
    if not path.exists():
        return
    folder = game.folder / json.loads(path.read_text(encoding="utf-8"))["folder"]
    mods = folder / "ue4ss/Mods"
    if not (folder / _FOLDER).exists():
        remove = []  # What is there now is not ours.
    elif len(list(mods.iterdir())) > 1:
        remove = [folder / _FOLDER]
    else:
        # In the reverse order of the install, in case that a file is locked.
        others = [each for each in (folder / "ue4ss").iterdir() if each != mods]
        remove = [folder / "dwmapi.dll", *others, folder / "ue4ss"]
    for each in remove:
        if each.is_dir():
            shutil.rmtree(each)
        else:
            each.unlink(missing_ok=True)
    path.unlink()


def _exe_folder(game: Game) -> Path:
    if game.exe is None:
        raise ModError("게임의 실행 파일을 찾지 못했습니다.")
    return game.exe.parent


def _write_record(game: Game, record: Mapping[str, object]) -> None:
    # Moved into place when complete, so there is never a record that cannot be read.
    partial = game.folder / f"{RECORD}.part"
    partial.write_text(json.dumps(record, indent=1), encoding="utf-8")
    partial.replace(game.folder / RECORD)


def _game_config(game: Game, configs: Mapping[str, bytes]) -> dict[str, bytes]:
    """Return the files that UE4SS needs for this game, or {} for the many that need none."""

    def key(name: str) -> str:
        return re.sub(r"[\W_]", "", name).lower()

    names = {key(game.name), key(game.folder.name)}
    files = {}
    for path, data in configs.items():
        title, _, name = path.partition("/")
        if key(_STEAM_NAMES.get(title, title)) not in names or not name.endswith((".ini", ".lua")):
            continue
        if not name.startswith("gamepass/"):  # Some titles have one folder for each store.
            files[f"ue4ss/{name.removeprefix('steam/')}"] = data
    return files


def _settings(default: bytes, changes: bytes) -> bytes:
    settings, own = (configparser.ConfigParser(interpolation=None, strict=False) for _ in range(2))
    for parser, part in ((settings, default), (own, changes)):
        parser.optionxform = str  # Keeps the case of names.
        parser.read_string(part.decode("utf-8-sig"))
    for section in own.sections():  # Written for older versions, whose empty values mean less.
        settings.read_dict({section: {key: value for key, value in own.items(section) if value}})
    # The plugin needs one hook. Each other one is a risk of its own in an unknown game.
    for name in settings["Hooks"]:
        if name.startswith("Hook"):
            settings["Hooks"][name] = "0"
    settings["Hooks"]["HookEngineTick"] = "1"
    settings["CrashDump"]["EnableDumping"] = "0"
    settings["General"]["EnableHotReloadSystem"] = "0"
    settings["General"]["bUseUObjectArrayCache"] = "false"
    for name in ("ConsoleEnabled", "GuiConsoleEnabled", "GuiConsoleVisible"):
        settings["Debug"][name] = "0"
    text = io.StringIO()
    settings.write(text)
    return text.getvalue().encode()

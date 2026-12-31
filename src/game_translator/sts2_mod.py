"""Install the in-game text mod into Slay the Spire 2, and read the game's official translations."""

import json
import os
import re
import shutil
import struct
from collections import Counter, defaultdict
from collections.abc import Collection, Mapping
from pathlib import Path
from typing import BinaryIO

from game_translator.games import Game
from game_translator.unity_mod import RECORD, ModError

# Built from plugins/sts2.
_PLUGIN = Path(__file__).parent / "plugins/sts2"
_FILES = ("GameTranslator.dll", "GameTranslator.json")
_FOLDER = "mods/GameTranslator"
_PCK = "SlayTheSpire2.pck"
_LANGUAGES = {"ko": "kor", "en": "eng", "ja": "jpn", "zh": "zhs"}
_SOURCES = ("eng", "zhs", "zht", "jpn")
_SAVES = Path(os.environ.get("APPDATA", "")) / "SlayTheSpire2"


def is_slay_the_spire_2(game_folder: Path) -> bool:
    return (game_folder / "data_sts2_windows_x86_64/sts2.dll").exists()


def check_supported(game: Game) -> None:
    if game.anti_cheat:
        raise ModError(f"계정이 정지될 수 있어 번역하지 않습니다. 이유: {game.anti_cheat}")
    if not is_slay_the_spire_2(game.folder):
        raise ModError("Slay the Spire 2가 아닙니다.")


def mods_allowed(saves: Path = _SAVES) -> bool:
    """Return whether the player already lets the game load mods.

    If not, the game asks once after its next start, and has to be started again.
    """
    return any(mods.get("mods_enabled") for _, mods in _read_mod_settings(saves))


def returns_to_old_progress(saves: Path = _SAVES) -> bool:
    """Return whether the player's progress would seem lost once this mod is installed.

    The game keeps the progress made with mods apart from the progress without them. It starts it
    as a copy, but only once: a player who stopped using mods gets the progress of that time back.
    """
    return any(
        (account / "modded").is_dir()
        # What the game loaded when it ran last.
        and not (
            mods.get("mods_enabled")
            and any(mod.get("is_enabled") for mod in mods.get("mod_list") or [])
        )
        for account, mods in _read_mod_settings(saves)
    )


def _read_mod_settings(saves: Path) -> list[tuple[Path, dict]]:
    """Return the folder and the mod settings of every account that has played on this computer."""
    paths = saves.glob("*/*/settings.save")
    settings = [(path.parent, json.loads(path.read_text(encoding="utf-8"))) for path in paths]
    return [(account, each.get("mod_settings") or {}) for account, each in settings]


def installed_language(game: Game) -> str | None:
    """Return the target language of an install with this app's version of the mod, or None."""
    path = game.folder / RECORD
    if not path.exists():
        return None
    for name in _FILES:
        installed = game.folder / _FOLDER / name
        if not installed.exists() or installed.read_bytes() != (_PLUGIN / name).read_bytes():
            return None
    return json.loads(path.read_text(encoding="utf-8"))["target"]


def install(
    game: Game, downloads: Path, *, port: int, target: str, official: Mapping[str, str]
) -> None:
    """Add the mod to a closed game. It uses the game's mod support, so no game file changes.

    downloads and official are not needed: the mod ships with the app, and the game shows its
    official translations itself.
    """
    check_supported(game)
    if game.running:
        raise ModError("게임을 먼저 꺼 주세요.")
    uninstall(game)
    added = [f"{_FOLDER}/{name}" for name in (*_FILES, "config.txt")]
    # The record goes first, so an interrupted install can still be undone.
    record = {"target": target, "added": added, "made_mods": not (game.folder / "mods").exists()}
    (game.folder / RECORD).write_text(json.dumps(record, indent=1), encoding="utf-8")
    folder = game.folder / _FOLDER
    folder.mkdir(parents=True, exist_ok=True)
    for name in _FILES:
        shutil.copyfile(_PLUGIN / name, folder / name)
    (folder / "config.txt").write_text(f"port={port}\ntarget={target}\n", encoding="utf-8")


def uninstall(game: Game) -> None:
    """Remove the mod, and nothing else in the game's mods folder."""
    if game.running:
        raise ModError("게임을 먼저 꺼 주세요.")
    record_path = game.folder / RECORD
    if not record_path.exists():
        return
    record = json.loads(record_path.read_text(encoding="utf-8"))
    for name in record["added"]:
        (game.folder / name).unlink(missing_ok=True)
    folders = [game.folder / _FOLDER, *([game.folder / "mods"] if record["made_mods"] else [])]
    for folder in folders:
        if folder.exists() and not any(folder.iterdir()):
            folder.rmdir()
    record_path.unlink()


def read_official_text(game_folder: Path, target: str) -> dict[str, str]:
    """Return {source text: official target text} for every text the game ships in both languages.

    Texts are matched by their key in the game's tables. Of several translations of one source
    text, the one used for most keys counts, or else the one in the lines that contain the source
    text ("格挡" is "방어도" on hundreds of cards). Without a clear winner it is left out.
    """
    with (game_folder / _PCK).open("rb") as file:
        tables = _read_tables(file, {*_SOURCES, _LANGUAGES[target]})
    official = tables.pop(_LANGUAGES[target])
    found: defaultdict[str, Counter[str]] = defaultdict(Counter)
    for texts in tables.values():
        for key, source in texts.items():
            translation = official.get(key, "")
            if source.strip() and translation.strip() and source != translation:
                found[source][translation] += 1
    result = {}
    for source, translations in found.items():
        [(translation, count)] = translations.most_common(1)
        if count * 2 > translations.total():
            result[source] = translation
        elif used := _find_used(source, translations, found):
            result[source] = used
    return result


def _find_used(
    source: str, translations: Collection[str], official: Mapping[str, Collection[str]]
) -> str | None:
    """Return the translation of source that the longer official lines agree on, or None."""
    word = re.compile(rf"(?<![A-Za-z]){re.escape(source)}(?![A-Za-z])")
    lines = [
        line
        for text, targets in official.items()
        if source in text and text != source and word.search(text)
        for line in targets
    ]
    uses = Counter({text: sum(text in line for line in lines) for text in translations})
    [(translation, count), (_, runner_up)] = uses.most_common(2)
    # Few lines prove little: 4 of 5 with "关闭" are about switching off, but it also means "close".
    agreed = len(lines) >= 10 and count >= 0.75 * len(lines) and count >= 5 * runner_up
    return translation if agreed else None


def _read_tables(file: BinaryIO, languages: set[str]) -> dict[str, dict[tuple[str, str], str]]:
    """Read {language: {(table, key): text}} from localization/<language>/<table>.json in a PCK."""
    # Godot's pack format 3: a header with the file area and the directory, 64 reserved bytes.
    magic, version, _, _, _, flags, files, directory = struct.unpack("<4s4IIQQ", file.read(40))
    encrypted_directory = 1
    if magic != b"GDPC" or version != 3 or flags & encrypted_directory:
        raise ModError(f"{_PCK}의 형식을 읽을 수 없습니다. 게임이 업데이트됐을 수 있습니다.")
    file.seek(directory)
    entries = []
    for _ in range(struct.unpack("<I", file.read(4))[0]):
        (size,) = struct.unpack("<I", file.read(4))
        name = file.read(size).rstrip(b"\0").decode()
        offset, length, _md5, _flags = struct.unpack("<QQ16sI", file.read(36))
        path = re.fullmatch(r"(?:res://)?localization/(\w+)/(\w+)\.json", name)
        if path and path[1] in languages:
            entries.append((path[1], path[2], files + offset, length))
    tables: dict[str, dict[tuple[str, str], str]] = {language: {} for language in languages}
    for language, table, offset, length in entries:
        file.seek(offset)
        for key, text in json.loads(file.read(length)).items():
            tables[language][table, key] = text
    return tables

import dataclasses
import json
import struct

import pytest

from game_translator import sts2_mod
from game_translator.games import inspect_game
from game_translator.sts2_mod import (
    check_supported,
    install,
    installed_language,
    mods_allowed,
    read_official_text,
    returns_to_old_progress,
    uninstall,
)
from game_translator.unity_mod import ModError

OPTIONS = {"port": 5000, "target": "ko", "official": {}}


def snapshot(folder):
    return {
        path.relative_to(folder).as_posix(): path.read_bytes() if path.is_file() else None
        for path in folder.rglob("*")
    }


def write_pck(path, files, version=3):
    data = b"".join(files.values())
    header = struct.pack("<4s4IIQQ", b"GDPC", version, 4, 5, 1, 2, 104, 104 + len(data)) + bytes(64)
    directory = struct.pack("<I", len(files))
    offset = 0
    for name, content in files.items():
        padded = name.encode() + bytes(-len(name) % 4)
        directory += struct.pack("<I", len(padded)) + padded
        directory += struct.pack("<QQ16sI", offset, len(content), bytes(16), 0)
        offset += len(content)
    path.write_bytes(header + data + directory)


@pytest.fixture
def game_folder(tmp_path):
    folder = tmp_path / "Slay the Spire 2"
    (folder / "data_sts2_windows_x86_64").mkdir(parents=True)
    (folder / "data_sts2_windows_x86_64/sts2.dll").write_bytes(b"game")
    write_pck(folder / "SlayTheSpire2.pck", {})
    return folder


@pytest.mark.parametrize("other_mod", [False, True])
def test_uninstall_restores_the_exact_folder(game_folder, tmp_path, other_mod):
    if other_mod:
        (game_folder / "mods/Other").mkdir(parents=True)
        (game_folder / "mods/Other/Other.dll").write_bytes(b"other")
    before = snapshot(game_folder)
    game = inspect_game(game_folder)

    install(game, tmp_path, **OPTIONS)
    assert installed_language(game) == "ko"
    config = (game_folder / "mods/GameTranslator/config.txt").read_text(encoding="utf-8")
    assert config == "port=5000\ntarget=ko\n"
    install(game, tmp_path, **OPTIONS)  # Installing again must not lose track of the original.
    uninstall(game)

    assert snapshot(game_folder) == before
    assert installed_language(game) is None


def test_the_game_can_load_the_shipped_mod(game_folder, tmp_path):
    install(inspect_game(game_folder), tmp_path, **OPTIONS)
    folder = game_folder / "mods/GameTranslator"
    # The game reads every .json in a mod's folder as a manifest, and loads <id>.dll.
    [manifest_path] = folder.rglob("*.json")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    assert (folder / f"{manifest['id']}.dll").read_bytes().startswith(b"MZ")
    assert manifest["has_dll"] and not manifest["has_pck"]
    assert manifest["affects_gameplay"] is False


def test_an_older_mod_counts_as_not_installed(game_folder, tmp_path):
    game = inspect_game(game_folder)
    install(game, tmp_path, **OPTIONS)
    (game_folder / "mods/GameTranslator/GameTranslator.dll").write_bytes(b"old")
    assert installed_language(game) is None


def test_refuses_running_and_other_games(game_folder, tmp_path):
    game = inspect_game(game_folder)
    running = dataclasses.replace(game, running=True)
    with pytest.raises(ModError):
        install(running, tmp_path, **OPTIONS)
    with pytest.raises(ModError):
        uninstall(running)
    with pytest.raises(ModError):
        check_supported(dataclasses.replace(game, anti_cheat="BattlEye"))
    with pytest.raises(ModError):
        check_supported(inspect_game(tmp_path))


def test_official_text_is_matched_by_key(game_folder):
    tables = {
        "eng/cards": {"A": "Deal {D:diff()} damage", "B": "Claw", "C": "Claw", "NEW": "New"},
        "zhs/cards": {
            "A": "造成{D:diff()}点伤害",
            "SAME": "100%",
            **{f"USE{index}": f"获得{index}点格挡" for index in range(10)},
        },
        "zhs/tips": {"BLOCK": "格挡"},
        "zhs/vfx": {"BLOCKED": "格挡"},
        "zhs/ui": {"OFF": "关闭", "CLOSE": "关闭"},
        "fra/cards": {"A": "Infligez"},
        "kor/cards": {
            "A": "피해를 {D:diff()} 줍니다",
            "B": "후벼 파기",
            "C": "잡아찢기",
            "SAME": "100%",
            **{f"USE{index}": f"방어도를 {index} 얻습니다" for index in range(10)},
            # Used often, but never for a line with "关闭".
            **{f"OTHER{index}": f"비활성화 {index}" for index in range(10)},
        },
        "kor/tips": {"BLOCK": "방어도"},
        "kor/vfx": {"BLOCKED": "방어됨"},
        "kor/ui": {"OFF": "비활성화", "CLOSE": "닫기"},
    }
    files = {f"localization/{name}.json": json.dumps(t).encode() for name, t in tables.items()}
    write_pck(game_folder / "SlayTheSpire2.pck", files)

    official = read_official_text(game_folder, "ko")
    assert {text: official[text] for text in official if not text.startswith("获得")} == {
        "Deal {D:diff()} damage": "피해를 {D:diff()} 줍니다",
        "造成{D:diff()}点伤害": "피해를 {D:diff()} 줍니다",
        "格挡": "방어도",
    }


def test_unknown_pack_format_is_reported(game_folder):
    write_pck(game_folder / "SlayTheSpire2.pck", {}, version=4)
    with pytest.raises(ModError):
        read_official_text(game_folder, "ko")


def test_knows_whether_the_player_allowed_mods(tmp_path):
    assert not mods_allowed(tmp_path)
    settings = tmp_path / "steam/1/settings.save"
    settings.parent.mkdir(parents=True)
    settings.write_text('{"mod_settings": null}', encoding="utf-8")
    assert not mods_allowed(tmp_path)
    settings.write_text('{"mod_settings": {"mods_enabled": true}}', encoding="utf-8")
    assert mods_allowed(tmp_path)


@pytest.mark.parametrize(
    ("mods", "returns"),
    [
        (None, True),
        ({"mods_enabled": True, "mod_list": []}, True),
        ({"mods_enabled": True, "mod_list": [{"id": "A", "is_enabled": False}]}, True),
        ({"mods_enabled": False, "mod_list": [{"id": "A", "is_enabled": True}]}, True),
        ({"mods_enabled": True, "mod_list": [{"id": "A", "is_enabled": True}]}, False),
    ],
)
def test_knows_when_the_game_would_return_to_old_progress(tmp_path, mods, returns):
    account = tmp_path / "steam/1"
    account.mkdir(parents=True)
    settings = json.dumps({"mod_settings": mods})
    (account / "settings.save").write_text(settings, encoding="utf-8")
    # Without a folder from earlier mods, the game starts it with a copy of the progress.
    assert not returns_to_old_progress(tmp_path)
    (account / "modded").mkdir()
    assert returns_to_old_progress(tmp_path) is returns


def test_every_target_language_of_the_app_is_known():
    assert set(sts2_mod._LANGUAGES) == {"ko", "en", "ja", "zh"}

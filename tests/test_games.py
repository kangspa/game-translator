import contextlib
import ctypes
import os
import struct
import sys
from pathlib import Path

import pytest

from game_translator import games
from game_translator.games import Engine, inspect_game, process_ids, processes_in


@pytest.mark.parametrize("content", [b"", b"MZ" + bytes(58) + struct.pack("<I", 200)])
def test_a_program_for_dos_is_not_a_reason_to_fail(tmp_path, content):
    (tmp_path / "game.exe").write_bytes(content)
    assert not inspect_game(tmp_path).is_64bit


def test_finds_processes_without_a_window(tmp_path):
    assert os.getpid() in process_ids()
    assert os.getpid() in processes_in(Path(sys.base_prefix))
    assert processes_in(tmp_path) == set()


@pytest.mark.parametrize("project", ["Project", "WindowsNoEditor/Project"])
def test_finds_the_real_program_of_an_unreal_game(tmp_path, project):
    folder = tmp_path / project / "Binaries/Win64"
    folder.mkdir(parents=True)
    (folder / "Project-Win64-Shipping.exe").write_bytes(b"the real program")
    (folder.parents[2] / "Project.exe").write_bytes(b"starter")
    game = inspect_game(tmp_path)
    assert (game.engine, game.exe) == (Engine.UNREAL, folder / "Project-Win64-Shipping.exe")
    assert game.anti_cheat is None
    (folder / "EasyAntiCheat").mkdir()
    assert inspect_game(tmp_path).anti_cheat == "Easy Anti-Cheat"


def test_other_programs_next_to_the_game_are_not_the_game(tmp_path):
    folder = tmp_path / "CrashBandicoot4/Binaries/Win64"
    folder.mkdir(parents=True)
    (folder / "CrashBandicoot4-Win64-Shipping.exe").write_bytes(b"game")
    for name in ("CrashReportClient", "UnityCrashHandler64", "crashpad_handler"):
        (folder / f"{name}.exe").write_bytes(b"larger than the game")
    assert inspect_game(tmp_path).exe == folder / "CrashBandicoot4-Win64-Shipping.exe"
    (folder / "AntiCheatExpert").mkdir()
    assert inspect_game(tmp_path).anti_cheat == "Anti-Cheat Expert"


def test_steam_games_can_be_started_by_their_number(tmp_path, monkeypatch):
    apps = tmp_path / "steamapps"
    (apps / "common/Some Game").mkdir(parents=True)
    library = str(tmp_path).replace("\\", "\\\\")
    (apps / "libraryfolders.vdf").write_text(f'"path"  "{library}"', encoding="utf-8")
    manifest = '"name"  "Some: Game"\n"installdir"  "Some Game"'
    (apps / "appmanifest_1296610.acf").write_text(manifest, encoding="utf-8")
    monkeypatch.setattr(games.winreg, "OpenKey", lambda *_: contextlib.nullcontext())
    monkeypatch.setattr(games.winreg, "QueryValueEx", lambda *_: (str(tmp_path), 1))
    opened = []
    kernel32 = ctypes.WinDLL("kernel32")

    def dll_folder():
        buffer = ctypes.create_unicode_buffer(300)
        kernel32.GetDllDirectoryW(300, buffer)
        return buffer.value

    monkeypatch.setattr(games.os, "startfile", lambda link: opened.append((link, dll_folder())))
    [game] = games.steam_games()
    assert game.name == "Some: Game"
    assert games.steam_games(only_running=True) == []
    # As in the packed app, whose own DLLs are not for Steam.
    monkeypatch.setattr(games.sys, "_MEIPASS", str(tmp_path), raising=False)
    kernel32.SetDllDirectoryW(str(tmp_path))
    try:
        games.launch(game)
        assert opened == [("steam://rungameid/1296610", "")]
        assert dll_folder() == str(tmp_path)
    finally:
        kernel32.SetDllDirectoryW(None)

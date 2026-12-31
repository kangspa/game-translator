import os
import struct
import sys
from pathlib import Path

import pytest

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

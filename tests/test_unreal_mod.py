import hashlib
import io
import shutil
import zipfile
from dataclasses import replace

import pytest

from game_translator import unreal_mod
from game_translator.games import inspect_game
from game_translator.unity_mod import ModError, Package

OPTIONS = {"port": 5000, "target": "ko", "official": {}}
SETTINGS = """\ufeff[General]
EnableHotReloadSystem = 1
bUseUObjectArrayCache = true
DefaultFNameToStringMethod = Scan
[EngineVersionOverride]
; Leave empty to detect it.
MajorVersion =
[Debug]
ConsoleEnabled = 1
[Hooks]
HookProcessInternal = 1
HookEngineTick = 0
FExecVTableOffsetInLocalPlayer = 0x28
[CrashDump]
EnableDumping = 1
"""


def snapshot(folder):
    return {
        path.relative_to(folder).as_posix(): path.read_bytes() if path.is_file() else None
        for path in folder.rglob("*")
    }


@pytest.fixture
def game(tmp_path, monkeypatch):
    windows = tmp_path / "Windows"
    (windows / "System32").mkdir(parents=True)
    (windows / "System32/msvcp140_atomic_wait.dll").touch()
    monkeypatch.setattr(unreal_mod, "_WINDOWS", windows)
    folder = tmp_path / "My Game"
    (folder / "Game/Binaries/Win64").mkdir(parents=True)
    (folder / "Game/Binaries/Win64/Game-Win64-Shipping.exe").write_bytes(b"the real program")
    (folder / "Game.exe").write_bytes(b"starter")
    return inspect_game(folder)


@pytest.fixture
def downloads(tmp_path, monkeypatch):
    folder = tmp_path / "downloads"
    folder.mkdir()

    def package(name, files):
        data = io.BytesIO()
        with zipfile.ZipFile(data, "w") as archive:
            for path, content in files.items():
                archive.writestr(path, content)
        (folder / name).write_bytes(data.getvalue())
        return Package(f"https://invalid/{name}", hashlib.sha256(data.getvalue()).hexdigest())

    ue4ss = {
        "dwmapi.dll": "proxy",
        "ue4ss/UE4SS.dll": "core",
        "ue4ss/LICENSE": "MIT",
        "ue4ss/UE4SS-settings.ini": SETTINGS.encode(),
        "ue4ss/Mods/CheatManagerEnablerMod/enabled.txt": "",
    }
    configs = {
        "Readme.md": "",
        "MyGame/Readme.md": "",
        "MyGame/UE4SS-settings.ini": "[EngineVersionOverride]\nMajorVersion = 4\n"
        "[General]\nDefaultFNameToStringMethod =\n[Hooks]\nHookLoadMap = 1\n",
        "MyGame/UE4SS_Signatures/FText_Constructor.lua": "signature",
        "Stalker2/gamepass/UE4SS_Signatures/GMalloc.lua": "gamepass",
        "Stalker2/steam/UE4SS_Signatures/GMalloc.lua": "steam",
    }
    monkeypatch.setattr(unreal_mod, "UE4SS", package("ue4ss.zip", ue4ss))
    monkeypatch.setattr(unreal_mod, "GAME_CONFIGS", package("configs.zip", configs))
    return folder


def test_uninstall_restores_the_exact_folder(game, downloads):
    before = snapshot(game.folder)
    unreal_mod.install(game, downloads, **OPTIONS)
    assert unreal_mod.installed_language(game) == "ko"
    folder = game.exe.parent
    assert (folder / "dwmapi.dll").read_bytes() == b"proxy"
    assert not (folder / "ue4ss/Mods/CheatManagerEnablerMod").exists()
    # What UE4SS and the plugin write while the game runs.
    (folder / "ue4ss/UE4SS.log").touch()
    (unreal_mod.exchange_folder(game) / "answers.txt").touch()
    unreal_mod.uninstall(game)
    assert unreal_mod.installed_language(game) is None
    assert snapshot(game.folder) == before


def test_the_plugin_is_told_which_font_to_use(game, downloads):
    for target, font in (("ko", "malgun.ttf"), ("ja", "YuGothM.ttc")):
        unreal_mod.install(game, downloads, **OPTIONS | {"target": target})
        config = unreal_mod.exchange_folder(game) / "Scripts/config.lua"
        assert f"Fonts/{font}" in config.read_text(encoding="utf-8")


def read_settings(game):
    return (game.exe.parent / "ue4ss/UE4SS-settings.ini").read_text(encoding="utf-8").splitlines()


def test_only_the_hook_that_the_plugin_needs_is_on(game, downloads):
    unreal_mod.install(replace(game, name="Other", folder=game.folder), downloads, **OPTIONS)
    settings = read_settings(game)
    assert "HookEngineTick = 1" in settings
    assert "HookProcessInternal = 0" in settings
    assert "FExecVTableOffsetInLocalPlayer = 0x28" in settings
    assert "ConsoleEnabled = 0" in settings


def test_a_changed_engine_gets_the_settings_made_for_that_game(game, downloads):
    unreal_mod.install(replace(game, name="My Game™"), downloads, **OPTIONS)
    settings = read_settings(game)
    assert "MajorVersion = 4" in settings
    assert "DefaultFNameToStringMethod = Scan" in settings  # An empty value changes nothing.
    assert "HookLoadMap = 0" in settings
    signature = game.exe.parent / "ue4ss/UE4SS_Signatures/FText_Constructor.lua"
    assert signature.read_bytes() == b"signature"
    assert not (game.exe.parent / "ue4ss/Readme.md").exists()


def test_settings_are_found_by_the_name_on_steam_and_made_for_steam(game, downloads):
    game = replace(game, name="S.T.A.L.K.E.R. 2: Heart of Chornobyl")
    unreal_mod.install(game, downloads, **OPTIONS)
    signature = game.exe.parent / "ue4ss/UE4SS_Signatures/GMalloc.lua"
    assert signature.read_bytes() == b"steam"
    assert not (game.exe.parent / "ue4ss/gamepass").exists()


@pytest.mark.parametrize("name", ["dwmapi.dll", "UE4SS.dll", "ue4ss"])
def test_a_mod_loader_of_the_player_is_left_alone(game, downloads, name):
    (game.exe.parent / name).mkdir()
    before = snapshot(game.folder)
    with pytest.raises(ModError, match="UE4SS"):
        unreal_mod.install(game, downloads, **OPTIONS)
    unreal_mod.uninstall(game)
    assert snapshot(game.folder) == before


def test_mods_that_the_player_adds_later_stay(game, downloads):
    unreal_mod.install(game, downloads, **OPTIONS)
    folder = game.exe.parent
    (folder / "ue4ss/Mods/Other").mkdir()
    unreal_mod.uninstall(game)
    assert not unreal_mod.exchange_folder(game).exists()
    assert (folder / "ue4ss/Mods/Other").exists()
    assert (folder / "dwmapi.dll").exists()
    with pytest.raises(ModError, match="UE4SS"):  # From now on it is the player's mod loader.
        unreal_mod.check_supported(game)


def test_a_mod_loader_that_replaced_ours_stays(game, downloads):
    unreal_mod.install(game, downloads, **OPTIONS)
    folder = game.exe.parent
    shutil.rmtree(folder / "ue4ss")
    (folder / "dwmapi.dll").write_bytes(b"another one")
    unreal_mod.uninstall(game)
    assert (folder / "dwmapi.dll").read_bytes() == b"another one"
    assert not (game.folder / unreal_mod.RECORD).exists()


def test_an_interrupted_install_can_be_undone(game, downloads, monkeypatch):
    before = snapshot(game.folder)
    write, written = unreal_mod.Path.write_bytes, []

    def fill_the_disk(path, data):
        if len(written) == 2:
            raise OSError("disk full")
        written.append(path)
        return write(path, data)

    with monkeypatch.context() as patch:
        patch.setattr(unreal_mod.Path, "write_bytes", fill_the_disk)
        with pytest.raises(OSError, match="disk full"):
            unreal_mod.install(game, downloads, **OPTIONS)
    assert unreal_mod.installed_language(game) is None
    unreal_mod.uninstall(game)
    assert snapshot(game.folder) == before


def test_a_damaged_install_is_done_again(game, downloads):
    unreal_mod.install(game, downloads, **OPTIONS)
    (game.exe.parent / "dwmapi.dll").unlink()  # As virus scanners do.
    assert unreal_mod.installed_language(game) is None
    unreal_mod.install(game, downloads, **OPTIONS)
    assert unreal_mod.installed_language(game) == "ko"


def test_games_that_cannot_work_are_refused(game, downloads, monkeypatch):
    with pytest.raises(ModError, match="계정"):
        unreal_mod.check_supported(replace(game, anti_cheat="Easy Anti-Cheat"))
    with pytest.raises(ModError, match="먼저 꺼"):
        unreal_mod.install(replace(game, running=True), downloads, **OPTIONS)
    strange = game.folder.parent / "\U0001f3ae" / "Game.exe"
    with pytest.raises(ModError, match="쓸 수 없는 글자"):
        unreal_mod.check_supported(replace(game, exe=strange))
    monkeypatch.setattr(unreal_mod, "_WINDOWS", game.folder)
    with pytest.raises(ModError, match="재배포"):
        unreal_mod.check_supported(game)

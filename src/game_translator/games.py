"""Find games and work out how their text can be replaced."""

import contextlib
import ctypes
import os
import re
import sys
import winreg
from collections.abc import Mapping
from ctypes import wintypes
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path


class Engine(StrEnum):
    UNITY_MONO = "Unity (Mono)"
    UNITY_IL2CPP = "Unity (IL2CPP)"
    GODOT = "Godot"
    UNREAL = "Unreal"
    UNKNOWN = "알 수 없음"


@dataclass(frozen=True)
class Game:
    name: str
    folder: Path
    exe: Path | None
    engine: Engine
    is_64bit: bool
    anti_cheat: str | None
    running: bool = False
    app_id: str = ""  # Steam's number for the game.


# Files and folders that anti-cheat products leave next to a game.
_ANTI_CHEAT = {
    "EasyAntiCheat": "Easy Anti-Cheat",
    "EasyAntiCheat_EOS": "Easy Anti-Cheat",
    "start_protected_game.exe": "Easy Anti-Cheat",
    "BattlEye": "BattlEye",
    "XIGNCODE": "XIGNCODE3",
    "x3.xem": "XIGNCODE3",
    "Xem": "XIGNCODE3",
    "GameGuard": "nProtect GameGuard",
    "AntiCheatExpert": "Anti-Cheat Expert",
    # Leaves no trace of its protection, but is played online only.
    "EternalReturn.exe": "온라인 대전 게임",
}


def inspect_game(
    folder: Path, name: str | None = None, *, running: bool = False, app_id: str = ""
) -> Game:
    exe = _main_exe(folder)
    return Game(
        name=name or folder.name,
        folder=folder,
        exe=exe,
        engine=_detect_engine(folder),
        is_64bit=exe is None or _is_64bit(exe),
        anti_cheat=_detect_anti_cheat(folder),
        running=running,
        app_id=app_id,
    )


def steam_games(*, only_running: bool = False) -> list[Game]:
    """Return the games installed through Steam, or an empty list without Steam. Looking into the
    folder of every game takes a fifth of a second; only_running leaves out the others."""
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Valve\Steam") as key:
            steam = Path(winreg.QueryValueEx(key, "SteamPath")[0])
        libraries = (steam / "steamapps/libraryfolders.vdf").read_text(encoding="utf-8")
    except OSError:
        return []
    running = _exes(_windowed_ids())
    games = []
    for library in re.findall(r'"path"\s+"([^"]+)"', libraries):
        steamapps = Path(library.replace("\\\\", "\\")) / "steamapps"
        for manifest in steamapps.glob("appmanifest_*.acf"):
            # What Steam is installing or updating can be read a moment later.
            with contextlib.suppress(OSError):
                values = dict(
                    re.findall(
                        r'"(name|installdir)"\s+"([^"]*)"',
                        manifest.read_text(encoding="utf-8", errors="replace"),
                    )
                )
                folder = steamapps / "common" / values.get("installdir", "")
                # Steam lists its shared runtime files like a game.
                shared = values.get("installdir", "") in ("", "Steamworks Shared")
                if not shared and folder.is_dir():
                    is_running = _holds(folder, running)
                    if only_running and not is_running:
                        continue
                    app_id = manifest.stem.removeprefix("appmanifest_")
                    name = values.get("name")
                    games.append(inspect_game(folder, name, running=is_running, app_id=app_id))
    return sorted(games, key=lambda game: (not game.running, game.name.lower()))


def launch(game: Game) -> None:
    """Ask Steam to start a game, which also starts Steam if needed."""
    set_dll_folder = ctypes.WinDLL("kernel32").SetDllDirectoryW
    # Steam and its games would look for DLLs in the packed app's own folder, which the app deletes.
    set_dll_folder(None)
    try:
        os.startfile(f"steam://rungameid/{game.app_id}")
    finally:
        set_dll_folder(getattr(sys, "_MEIPASS", None))


def is_running(folder: Path) -> bool:
    """Return whether a game shows its window."""
    return _holds(folder, _exes(_windowed_ids()))


def processes_in(folder: Path) -> set[int]:
    """Return the processes started from folder. A game that has just closed its window still has
    one for a while, and its files are locked until that ends."""
    root = folder.resolve()
    return {pid for pid, exe in _exes(process_ids()).items() if exe.is_relative_to(root)}


def process_ids() -> set[int]:
    ids, size = (wintypes.DWORD * 65536)(), wintypes.DWORD()
    ctypes.WinDLL("kernel32").K32EnumProcesses(ids, ctypes.sizeof(ids), ctypes.byref(size))
    return {*ids[: size.value // ctypes.sizeof(wintypes.DWORD)]}


def _holds(folder: Path, exes: Mapping[int, Path]) -> bool:
    root = folder.resolve()
    return any(exe.is_relative_to(root) for exe in exes.values())


def _main_exe(folder: Path) -> Path | None:
    for data in folder.glob("*_Data"):
        exe = folder / f"{data.name.removesuffix('_Data')}.exe"
        if exe.exists():
            return exe
    candidates = [
        path
        for path in (*folder.glob("*.exe"), *_unreal_exes(folder))
        if not re.search(
            r"crash.?(?:report|handler|pad|send|upload)|unins|setup|redist|launcher|protected",
            path.name,
            re.I,
        )
    ]
    return max(candidates, key=lambda path: path.stat().st_size, default=None)


def _unreal_exes(folder: Path) -> list[Path]:
    # Some games come in the folder that Unreal packs them into, such as WindowsNoEditor.
    return [path for depth in ("*", "*/*") for path in folder.glob(f"{depth}/Binaries/Win64/*.exe")]


def _detect_engine(folder: Path) -> Engine:
    if any(folder.glob("*_Data")):
        if (folder / "GameAssembly.dll").exists():
            return Engine.UNITY_IL2CPP
        if any(folder.glob("*_Data/Managed")):
            return Engine.UNITY_MONO
    if any(folder.glob("*.pck")):
        return Engine.GODOT
    if _unreal_exes(folder):
        return Engine.UNREAL
    return Engine.UNKNOWN


def _detect_anti_cheat(folder: Path) -> str | None:
    # Checks known places only: listing every subfolder of a big game takes seconds.
    subfolders = [path for path in folder.iterdir() if path.is_dir()]
    unreal = {exe.parent for exe in _unreal_exes(folder)}
    for parent in (folder, *subfolders, *unreal, *folder.glob("*_Data/StreamingAssets")):
        for marker, product in _ANTI_CHEAT.items():
            if (parent / marker).exists():
                return product
    return None


def _is_64bit(exe: Path) -> bool:
    with exe.open("rb") as file:
        file.seek(0x3C)
        header = int.from_bytes(file.read(4), "little")
        file.seek(header + 4)
        # Empty in a program for DOS, which some old games come with.
        return file.read(2) == b"\x64\x86"


def _windowed_ids() -> set[int]:
    """Return every process that shows a titled window."""
    user32 = ctypes.WinDLL("user32")
    pids: set[int] = set()

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def visit(window: int, _: int) -> bool:
        if user32.IsWindowVisible(window) and user32.GetWindowTextLengthW(window):
            pid = wintypes.DWORD()
            user32.GetWindowThreadProcessId(window, ctypes.byref(pid))
            pids.add(pid.value)
        return True

    user32.EnumWindows(visit, 0)
    return pids


def _exes(pids: set[int]) -> dict[int, Path]:
    """Return the exe of each process that Windows lets this app look at."""
    kernel32 = ctypes.WinDLL("kernel32")
    kernel32.OpenProcess.restype = wintypes.HANDLE
    kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
    kernel32.QueryFullProcessImageNameW.argtypes = [
        wintypes.HANDLE,
        wintypes.DWORD,
        wintypes.LPWSTR,
        ctypes.POINTER(wintypes.DWORD),
    ]
    exes = {}
    for pid in pids:
        query_limited_information = 0x1000
        process = kernel32.OpenProcess(query_limited_information, False, pid)
        if not process:
            continue
        buffer = ctypes.create_unicode_buffer(32768)
        size = wintypes.DWORD(len(buffer))
        if kernel32.QueryFullProcessImageNameW(process, 0, buffer, ctypes.byref(size)):
            exes[pid] = Path(buffer.value).resolve()
        kernel32.CloseHandle(process)
    return exes

"""Run the plugin's patches on the game's own code and Mono, without starting the game.

uv run python plugins/teamcherry/tests/run_patches.py <dotnet.exe> <game folder> <BepInEx folder>
"""

import ctypes
import os
import socket
import subprocess
import sys
from pathlib import Path

import run

run.OFFICIAL |= {
    "Other pages<page>two": "한 쪽",
    "One page": "첫 쪽<hpage>다음 쪽",
    "Now<page>two pages": "이제 한 쪽",
    "Also<hpage>me": "또한<hpage>나",
    "Before<hpage>after": "앞<hpage>뒤",
    "Too late<hpage>for this": "이미 늦음",
}
TESTS = Path(__file__).parent
PROGRAM = TESTS / "patches/bin/Release/netstandard2.1/Patches.dll"
# The engine does not run, so its functions return 0.
ENGINE = (
    "UnityEngine.Object::GetOffsetOfInstanceIDInCPlusPlusObject",
    "UnityEngine.Object::GetName_Injected",
    "UnityEngine.Bindings.BindingsAllocator::Free",
    "UnityEngine.Physics2D::get_queriesHitTriggers",
    "UnityEngine.Application::get_isPlaying",
    "UnityEngine.ResourcesAPIInternal::Load_Injected",
)


def host(game: Path, bepinex: Path, port: str) -> None:
    """Run the test program in this process on the game's Mono."""
    mono = ctypes.CDLL(str(game / "MonoBleedingEdge/EmbedRuntime/mono-2.0-bdwgc.dll"))
    pointer = ctypes.c_void_p
    mono.mono_jit_init_version.restype = mono.mono_domain_assembly_open.restype = pointer
    managed = game / "Hollow Knight Silksong_Data/Managed"
    folders = ";".join(str(folder) for folder in (managed, bepinex / "core", PROGRAM.parent))
    mono.mono_set_dirs(folders.encode(), str(game / "MonoBleedingEdge/etc").encode())
    mono.mono_set_assemblies_path(folders.encode())
    domain = pointer(mono.mono_jit_init_version(b"test", b"v4.0.30319"))
    stub = ctypes.CFUNCTYPE(pointer)(lambda: 0)
    for name in ENGINE:
        mono.mono_add_internal_call(name.encode(), stub)
    arguments = (ctypes.c_char_p * 2)(str(PROGRAM).encode(), port.encode())
    program = pointer(mono.mono_domain_assembly_open(domain, arguments[0]))
    code = mono.mono_jit_exec(domain, program, len(arguments), arguments)
    # Mono's threads do not end with the program.
    os._exit(code)


def main(dotnet: str, game: str, bepinex: str) -> None:
    build = [dotnet, "build", str(TESTS / "patches"), "-c", "Release", "-v", "q", "--nologo"]
    subprocess.run([*build, f"-p:GameDir={game}", f"-p:BepInExDir={bepinex}"], check=True)
    with socket.create_server(("127.0.0.1", 0)) as probe:
        port = probe.getsockname()[1]
    run.run([sys.executable, __file__, "host", game, bepinex], port)


if __name__ == "__main__":
    if sys.argv[1] == "host":
        host(Path(sys.argv[2]), Path(sys.argv[3]), sys.argv[4])
    else:
        main(*sys.argv[1:])

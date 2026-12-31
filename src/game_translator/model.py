"""Download and run the local translation models."""

import ctypes
import hashlib
import io
import os
import socket
import subprocess
import time
import urllib.error
import urllib.request
import zipfile
from collections.abc import Callable
from ctypes import wintypes
from dataclasses import dataclass
from pathlib import Path

DATA = Path(os.environ["LOCALAPPDATA"]) / "game-translator"

RUNTIME_URL = (
    "https://github.com/ggml-org/llama.cpp/releases/download/b13815/"
    "llama-b13815-bin-win-vulkan-x64.zip"
)
RUNTIME_SHA256 = "c030a95651ca5daf5d8a56636f00d94f67fc97779bd26741fb53b320a956a07b"

Progress = Callable[[int, int], None]


@dataclass(frozen=True)
class Model:
    """A translation model that the user can choose."""

    url: str
    sha256: str
    size: int  # In bytes, to say how long the download is.
    takes_instructions: bool = True  # Translation models know only the requests of their training.


# Only models that passed the comparison described in README.md. The first one is the default.
MODELS = {
    "plamo-3-translate-2b": Model(
        "https://huggingface.co/pfnet/plamo-3-translate-2b-GGUF/resolve/main/"
        "plamo-3-translate-2b-Q4_K_M.gguf",
        "1ffd9073afcc70e35ccc942428aa2b73d7aa2b9ea779bf504b775369e0276c13",
        1_807_203_040,
        takes_instructions=False,
    ),
    "gemma-4-e4b": Model(
        "https://huggingface.co/unsloth/gemma-4-E4B-it-GGUF/resolve/main/"
        "gemma-4-E4B-it-Q4_K_M.gguf",
        "85a896a047553e842f25297ee5b031d64ff30147d9c4af17b1e4b394cd1fab87",
        4_977_171_584,
    ),
}
DEFAULT = next(iter(MODELS))

# For requests to this computer: Windows would send even those to a proxy the user has set.
open_local = urllib.request.build_opener(urllib.request.ProxyHandler({})).open


class ModelError(Exception):
    """The model cannot be prepared or started; the message is shown to the user."""


def model_path(name: str, data: Path = DATA) -> Path:
    return data / "models" / MODELS[name].url.rsplit("/", 1)[1]


def server_path(data: Path = DATA) -> Path:
    return data / "runtime" / "llama" / "llama-server.exe"


def is_ready(name: str, data: Path = DATA) -> bool:
    return model_path(name, data).exists() and _has_runtime(data)


def _has_runtime(data: Path) -> bool:
    # The archive is deleted last, so with it there the runtime is only half unpacked.
    return server_path(data).exists() and not (data / "runtime.zip").exists()


def download(name: str, progress: Progress, data: Path = DATA) -> None:
    """Fetch whatever is missing. Safe to call again after an interruption."""
    if not _has_runtime(data):
        archive = data / "runtime.zip"
        _download(RUNTIME_URL, RUNTIME_SHA256, archive, lambda done, total: None)
        with zipfile.ZipFile(io.BytesIO(archive.read_bytes())) as runtime:
            runtime.extractall(server_path(data).parent)
        archive.unlink()
    if not model_path(name, data).exists():
        _download(MODELS[name].url, MODELS[name].sha256, model_path(name, data), progress)


def _download(url: str, sha256: str, path: Path, progress: Progress) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    partial = path.with_name(path.name + ".part")
    start = partial.stat().st_size if partial.exists() else 0
    request = urllib.request.Request(url, headers={"Range": f"bytes={start}-"} if start else {})
    try:
        with urllib.request.urlopen(request, timeout=60) as response:
            if response.status != 206:  # The server ignored the resume request.
                start = 0
            total = start + int(response.headers["Content-Length"])
            with partial.open("ab" if start else "wb") as file:
                while chunk := response.read(1 << 20):
                    file.write(chunk)
                    progress(file.tell(), total)
                if file.tell() < total:
                    raise ModelError("연결이 끊겼습니다. 다시 시도하면 이어서 받습니다.")
    except urllib.error.HTTPError as error:
        if error.code != 416:  # 416: the partial file is already complete.
            raise
    with partial.open("rb") as file:
        actual = hashlib.file_digest(file, "sha256").hexdigest()
    if actual != sha256:
        partial.unlink()
        raise ModelError("내려받은 파일이 손상됐습니다. 다시 시도해 주세요.")
    partial.replace(path)


class ModelServer:
    """A llama.cpp server process that never outlives this app."""

    def __init__(self, name: str, data: Path = DATA) -> None:
        with socket.socket() as probe:
            probe.bind(("127.0.0.1", 0))
            port = probe.getsockname()[1]
        self.url = f"http://127.0.0.1:{port}"
        command = [server_path(data), "-m", model_path(name, data), "--host", "127.0.0.1"]
        command += ["--port", str(port), "-ngl", "99", "-c", "4096", "-np", "1", "--no-webui"]
        # Without the first, Gemma reads its sliding window again for every line. The second keeps
        # llama.cpp from filling up to 8 GB of RAM with old prompts, and must go with the first:
        # together with that cache some builds changed answers (llama.cpp issue 36076).
        command += ["--swa-full", "--cache-ram", "0"]
        self._process = subprocess.Popen(
            command,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            creationflags=subprocess.CREATE_NO_WINDOW,
        )
        self._job = _kill_with_this_process(self._process)

    def wait_until_ready(self, timeout: float = 120) -> None:
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            if not self.is_running():
                raise ModelError("번역 모델이 시작하다가 멈췄습니다. 다시 시도해 주세요.")
            try:
                with open_local(f"{self.url}/health", timeout=2):
                    return
            except OSError:  # Refused or 503 until the model is loaded.
                time.sleep(0.2)
        raise ModelError("번역 모델이 제시간에 시작되지 않았습니다. 다시 시도해 주세요.")

    def is_running(self) -> bool:
        return self._process.poll() is None

    def stop(self) -> None:
        self._process.terminate()
        self._process.wait(10)


def _kill_with_this_process(process: subprocess.Popen[bytes]) -> int:
    """Put process in a job that Windows ends when this app exits, even after a crash."""

    class Limits(ctypes.Structure):
        # JOBOBJECT_EXTENDED_LIMIT_INFORMATION; only LimitFlags is used.
        _fields_ = (
            ("times", ctypes.c_int64 * 2),
            ("flags", wintypes.DWORD),
            ("rest", ctypes.c_size_t * 15),
        )

    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.CreateJobObjectW.restype = wintypes.HANDLE
    kernel32.SetInformationJobObject.argtypes = [
        wintypes.HANDLE,
        ctypes.c_int,
        ctypes.c_void_p,
        wintypes.DWORD,
    ]
    kernel32.AssignProcessToJobObject.argtypes = [wintypes.HANDLE, wintypes.HANDLE]
    job = kernel32.CreateJobObjectW(None, None)
    kill_on_close, extended_limits = 0x2000, 9
    limits = Limits(flags=kill_on_close)
    if not kernel32.SetInformationJobObject(
        job, extended_limits, ctypes.byref(limits), ctypes.sizeof(limits)
    ) or not kernel32.AssignProcessToJobObject(job, int(process._handle)):
        process.terminate()
        raise ctypes.WinError(ctypes.get_last_error())
    return job

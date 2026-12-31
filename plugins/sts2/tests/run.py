"""Run the mod's queue against the app's real server, with a fake translator.

uv run python plugins/sts2/tests/run.py <path to the .NET 9 SDK's dotnet.exe>
"""

import re
import socket
import subprocess
import sys
import threading
import time
from pathlib import Path

from game_translator.server import TranslationServer


class FakeTranslator:
    def __init__(self) -> None:
        self.requests: list[str] = []
        self.active = self.most_active = 0
        self._lock = threading.Lock()

    def translate(self, text: str) -> str:
        with self._lock:
            self.requests.append(text)
            self.active += 1
            self.most_active = max(self.most_active, self.active)
        try:
            if "慢" in text:
                time.sleep(0.4)
            if text == "坏":
                raise OSError("model stopped")
            if text == "留":
                return text
            return re.sub(
                r"(\{[^{}]*\}|\[[^\]]*\])|[一-鿿]|([A-Za-z]+)",
                lambda match: match[1] or ("나" if match[2] else "가"),
                text,
            )
        finally:
            with self._lock:
                self.active -= 1


def main(dotnet: str) -> None:
    with socket.create_server(("127.0.0.1", 0)) as probe:
        port = probe.getsockname()[1]
    translator = FakeTranslator()
    server = None
    build = [dotnet, "build", str(Path(__file__).parent), "-c", "Release", "-v", "q", "--nologo"]
    subprocess.run(build, check=True)
    program = Path(__file__).parent / "bin/Release/net9.0/Tests.dll"
    with subprocess.Popen(
        [dotnet, str(program), str(port)],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        encoding="utf-8",
    ) as process:
        for line in process.stdout:
            match line.strip():
                case "start":
                    server = TranslationServer(port, hold_seconds=0.3)
                case "connect":
                    server.connect(translator, lambda *_: None)
                case "done":
                    server.close()
                case other:
                    print(other)
            process.stdin.write("\n")
            process.stdin.flush()
    if process.returncode:
        sys.exit(process.returncode)

    sent = [text for text in translator.requests if text != "坏"]
    assert len(sent) == len(set(sent)), f"asked twice: {sent}"
    assert translator.most_active == 1, "more than one request at a time"
    sent_back = [text for text in sent if re.search("[가-힣]", text) and text != "获得 가시"]
    assert not sent_back, f"translations were sent back: {sent_back}"
    assert "造成 {Damage:diff()} 点伤害" in sent
    assert not any("造成 7" in text for text in sent), "a filled-in template was sent"
    assert "一个字一" not in sent, "a half-typed line was sent"
    print(f"ok: {len(sent)} texts, {len(translator.requests)} requests")


if __name__ == "__main__":
    main(sys.argv[1])

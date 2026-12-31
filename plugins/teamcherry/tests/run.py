"""Run the plugin's queue against the app's real server, with a fake translator.

uv run python plugins/teamcherry/tests/run.py <path to the .NET 9 SDK's dotnet.exe>
"""

import re
import socket
import subprocess
import sys
import threading
import time
from pathlib import Path

from game_translator.server import TranslationServer

OFFICIAL = {
    "Bone Bottom": "뼈바닥",
    "First line\nsecond line": "첫 줄\n둘째 줄",
    "Use {0}?": "{0} 사용?",
    "Flea Brew": "벼룩주",
    "Marrow": "골수",
    "A quest.<page>Its end.": "임무.<page>그 끝.",
    "<hpage>Who are you?<page=S>A bug.<page>Bye.": "<hpage>누구?<page=S>벌레.<page>안녕.",
    "Take {0} now": "지금 받기",
    "undrawable": "뷁",
    "same": "same",
    "<page>long talk<hpage>I see": "<page>long talk<hpage>I see",
}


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
            if text.startswith("slow"):
                time.sleep(0.4)
            if text == "broken":
                raise OSError("model stopped")
            if text.startswith("official "):
                return text.replace("official", "공식")
            return OFFICIAL.get(text) or re.sub("[A-Za-z]+", "나", text)
        finally:
            with self._lock:
                self.active -= 1


def run(command: list[str], port: int) -> None:
    translator = FakeTranslator()
    server = None
    with subprocess.Popen(
        [*command, str(port)], stdin=subprocess.PIPE, stdout=subprocess.PIPE, encoding="utf-8"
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
                    continue
            process.stdin.write("\n")
            process.stdin.flush()
    if process.returncode:
        sys.exit(process.returncode)

    sent = [text for text in translator.requests if text != "broken"]
    assert len(sent) == len(set(sent)), f"asked twice: {sent}"
    assert translator.most_active == 1, "more than one request at a time"
    assert not {"Space", "The", "Use Flea Brew?", "First line second line"} & set(sent)
    print(f"ok: {len(sent)} texts, {len(translator.requests)} requests")


def main(dotnet: str) -> None:
    tests = Path(__file__).parent
    build = [dotnet, "build", str(tests), "-c", "Release", "-v", "q", "--nologo"]
    subprocess.run(build, check=True)
    with socket.create_server(("127.0.0.1", 0)) as probe:
        port = probe.getsockname()[1]
    run([dotnet, str(tests / "bin/Release/net9.0/Tests.dll")], port)


if __name__ == "__main__":
    main(sys.argv[1])

"""Where in-game plugins get their translations: a local HTTP endpoint, or two files.

The endpoint follows XUnity.AutoTranslator's CustomTranslate protocol:
GET /translate?from=ja&to=ko&text=... answers with the translated text only.
"""

import contextlib
import os
import re
import threading
from collections import Counter
from collections.abc import Callable
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from game_translator.translator import Translator

OnLine = Callable[[str, str], None]

# A text that fails this often is left alone until the app is started again.
_TRIES = 3


class TranslationServer:
    """Listens from app start, and answers once a translator is connected.

    Games start asking before the user has picked them. The plugin turns itself off after five
    failed requests, but it waits up to 145 seconds for an answer, so early requests are held.
    After five failures, on_plugin_off is called.
    """

    def __init__(
        self,
        port: int,
        hold_seconds: float = 130,
        on_plugin_off: Callable[[], None] = lambda: None,
    ) -> None:
        self._hold_seconds = hold_seconds
        self._on_plugin_off = on_plugin_off
        self._failures = 0
        self._changed = threading.Condition()
        self._translator: Translator | None = None
        self._on_line: OnLine = lambda *_: None
        # Loopback only: other machines must not reach the translator.
        self._http = ThreadingHTTPServer(("127.0.0.1", port), self._make_handler())
        self.port = self._http.server_port
        threading.Thread(target=self._http.serve_forever, daemon=True).start()

    def connect(self, translator: Translator, on_line: OnLine) -> None:
        with self._changed:
            self._translator, self._on_line = translator, on_line
            self._changed.notify_all()

    def disconnect(self) -> None:
        with self._changed:
            self._translator = None

    def close(self) -> None:
        self._http.shutdown()
        self._http.server_close()

    def _answer(self, text: str) -> tuple[int, str]:
        status, result = self._translate(text)
        with self._changed:
            self._failures = 0 if status == 200 else self._failures + 1
            if plugin_off := self._failures == 5:
                self._failures = 0  # The next request can only come from another start of a game.
        if plugin_off:
            self._on_plugin_off()
        return status, result

    def _translate(self, text: str) -> tuple[int, str]:
        with self._changed:
            self._changed.wait_for(lambda: self._translator is not None, self._hold_seconds)
            translator, on_line = self._translator, self._on_line
        if translator is None:
            return 503, "no game is being translated"
        try:
            result = translator.translate(text)
        except OSError as error:
            # An error status lets the plugin retry later instead of keeping a bad result.
            return 503, f"translation model unavailable: {error}"
        on_line(text, result)
        return 200, result

    def _make_handler(self) -> type[BaseHTTPRequestHandler]:
        answer = self._answer

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self) -> None:
                url = urlsplit(self.path)
                text = parse_qs(url.query).get("text", [""])[0]
                if url.path != "/translate" or not text:
                    self.send_error(400, "expected /translate?text=...")
                    return
                status, message = answer(text)
                body = message.encode()
                self.send_response(status)
                self.send_header("Content-Type", "text/plain; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, format: str, *args: object) -> None:
                pass  # A windowed exe has no console to log to.

        return Handler


class FileExchange:
    """Answers a plugin that cannot open connections, through two files in its folder.

    The plugin starts requests.txt anew with each start of the game and appends one text per line.
    Answers are appended to answers.txt as "source<TAB>translation", which the plugin also reads
    when the game starts. The first request starts with a tab, as no text does: it is the plugin's
    state, "ready" or "unsupported".
    """

    def __init__(self, folder: Path, translator: Translator, on_line: OnLine) -> None:
        self._requests, self._answers = folder / "requests.txt", folder / "answers.txt"
        self._translator, self._on_line = translator, on_line
        self.plugin_state = ""  # Empty until the plugin has started.
        self.error: Exception | None = None  # What ended the exchange.
        # A running plugin keeps this file open. If it can be deleted, it is from an earlier game.
        with contextlib.suppress(PermissionError):
            self._requests.unlink(missing_ok=True)
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._work, daemon=True)
        self._thread.start()

    def close(self) -> None:
        self._stop.set()
        self._thread.join()

    def _work(self) -> None:
        try:
            self._run()
        except Exception as error:  # Nobody sees this thread end, so the owner has to look.
            self.error = error

    def _run(self) -> None:
        pairs = [line.split("\t") for line in _read_lines(self._answers, 0)[0]]
        # A text that kept its original may get a translation this time.
        answered = {pair[0] for pair in pairs if pair[0] != pair[-1]}
        tries: Counter[str] = Counter()
        waiting: list[str] = []
        done = 0
        while not self._stop.is_set():
            lines, done = _read_lines(self._requests, done)
            for line in lines:
                if line.startswith("\t"):
                    self.plugin_state = line[1:]
            new = [line for line in lines if line[:1] != "\t" and line not in answered]
            waiting = new + waiting  # What appeared last is what the player is looking at.
            if not waiting:
                self._stop.wait(0.01)
                continue
            text = _unescape(waiting[0])
            try:
                result = self._translator.translate(text)
                with self._answers.open("a", encoding="utf-8", newline="") as file:
                    file.write(f"{_escape(text)}\t{_escape(result)}\n")
            except OSError:  # The model has ended or fails on this text, or the file is locked.
                self._stop.wait(1)
                tries[waiting[0]] += 1
                line = waiting.pop(0)
                if tries[line] < _TRIES:
                    waiting.append(line)
                continue
            answered.add(waiting.pop(0))
            self._on_line(text, result)


def _read_lines(path: Path, start: int) -> tuple[list[str], int]:
    """Return the complete lines after byte start, and where they end."""
    try:
        with path.open("rb") as file:
            if file.seek(0, os.SEEK_END) < start:
                start = 0  # The game was started again.
            file.seek(start)
            data = file.read()
    except FileNotFoundError:
        return [], 0
    except PermissionError:  # A virus scanner looks at the file.
        return [], start
    data = data[: data.rfind(b"\n") + 1]
    return data.decode(errors="replace").split("\n")[:-1], start + len(data)


_ESCAPES = {"\\": "\\\\", "\n": "\\n", "\r": "\\r", "\t": "\\t"}
_UNESCAPES = {escaped[1]: character for character, escaped in _ESCAPES.items()}


def _escape(text: str) -> str:
    return re.sub(r"[\\\n\r\t]", lambda match: _ESCAPES[match[0]], text)


def _unescape(text: str) -> str:
    return re.sub(r"\\(.)", lambda match: _UNESCAPES.get(match[1], match[1]), text)

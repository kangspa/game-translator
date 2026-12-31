import threading
import time
import urllib.error
import urllib.parse
import urllib.request

import pytest

from game_translator import server as server_module
from game_translator.glossary import Glossary
from game_translator.server import FileExchange, TranslationServer
from game_translator.translator import Translator


@pytest.fixture
def server():
    server = TranslationServer(port=0, hold_seconds=0.3)
    yield server
    server.close()


def ask(server, **query):
    url = f"http://127.0.0.1:{server.port}/translate?{urllib.parse.urlencode(query)}"
    with urllib.request.urlopen(url) as response:
        return response.read().decode()


def connect(server, complete, on_line=lambda *_: None):
    server.connect(Translator(complete, Glossary({})), on_line)


def test_answers_like_custom_translate(server):
    lines = []
    connect(server, lambda system, user: "안녕", lambda *line: lines.append(line))
    assert ask(server, **{"from": "auto", "to": "ko", "text": "こんにちは"}) == "안녕"
    assert lines == [("こんにちは", "안녕")]


def test_early_request_waits_for_the_user_to_pick_a_game(server):
    server._hold_seconds = 5
    timer = threading.Timer(0.2, connect, (server, lambda system, user: "안녕"))
    timer.start()
    start = time.monotonic()
    assert ask(server, text="Hello") == "안녕"
    assert time.monotonic() - start < 3


def test_request_fails_when_no_game_is_picked(server):
    with pytest.raises(urllib.error.HTTPError) as error:
        ask(server, text="Hello")
    assert error.value.code == 503


def test_missing_text_is_rejected(server):
    with pytest.raises(urllib.error.HTTPError) as error:
        ask(server)
    assert error.value.code == 400


def test_model_down_is_an_error_not_a_translation(server):
    def down(system, user):
        raise ConnectionRefusedError("no server")

    connect(server, down)
    with pytest.raises(urllib.error.HTTPError) as error:
        ask(server, text="Hello")
    assert error.value.code == 503


@pytest.fixture
def exchange(tmp_path):
    """Start an exchange in tmp_path with a function as its model."""
    opened = []

    def start(complete, on_line=lambda *_: None):
        opened.append(FileExchange(tmp_path, Translator(complete, Glossary({})), on_line))
        return opened[-1]

    yield start
    for each in opened:
        each.close()


def wait_until(done):
    end = time.monotonic() + 5
    while not done():
        assert time.monotonic() < end
        time.sleep(0.01)


def read(path):
    return path.read_text(encoding="utf-8") if path.exists() else ""


def test_answers_through_files(exchange, tmp_path):
    lines = []
    with (tmp_path / "requests.txt").open("wb") as plugin:
        plugin.write(b"\tready\n" + "a\\\\b\\nこんにちは\nhal".encode())
        plugin.flush()
        started = exchange(lambda system, user: "안녕\t하세요", lambda *line: lines.append(line))
        wait_until(lambda: lines)
        assert started.plugin_state == "ready"
        assert lines == [("a\\b\nこんにちは", "안녕\t하세요\n안녕\t하세요")]
        answer = "a\\\\b\\nこんにちは\t안녕\\t하세요\\n안녕\\t하세요\n"
        assert read(tmp_path / "answers.txt") == answer
        plugin.write(b"f\n")  # The rest of a line that was not complete.
        plugin.flush()
        wait_until(lambda: len(lines) == 2)
        assert lines[1][0] == "half"


def test_a_file_from_an_earlier_game_does_not_count(exchange, tmp_path):
    (tmp_path / "requests.txt").write_bytes(b"\tready\nold\n")
    started = exchange(lambda system, user: "낡음")
    assert started.plugin_state == ""
    assert not (tmp_path / "requests.txt").exists()
    with (tmp_path / "requests.txt").open("wb") as plugin:
        plugin.write(b"\tready\n")
        plugin.flush()
        wait_until(lambda: started.plugin_state == "ready")
    assert read(tmp_path / "answers.txt") == ""


def test_known_answers_are_not_written_again(exchange, tmp_path):
    (tmp_path / "answers.txt").write_text("old\t낡음\n", encoding="utf-8")
    with (tmp_path / "requests.txt").open("wb") as plugin:
        plugin.write(b"old\nnew\n")
        plugin.flush()
        exchange(lambda system, user: "새로움")
        wait_until(lambda: "new" in read(tmp_path / "answers.txt"))
    assert read(tmp_path / "answers.txt") == "old\t낡음\nnew\t새로움\n"


def test_a_text_is_asked_again_after_the_model_failed(exchange, tmp_path):
    tries = []

    def fail_once(system, user):
        tries.append(user)
        if len(tries) == 1:
            raise ConnectionError
        return "안녕"

    with (tmp_path / "requests.txt").open("wb") as plugin:
        plugin.write(b"Hello\n")
        plugin.flush()
        exchange(fail_once)
        wait_until(lambda: read(tmp_path / "answers.txt") == "Hello\t안녕\n")


def test_a_text_that_always_fails_does_not_stop_the_others(exchange, tmp_path, monkeypatch):
    monkeypatch.setattr(server_module, "_TRIES", 1)
    tries = []

    def fail(system, user):
        tries.append(user)
        if "Bad" in user:
            raise TimeoutError
        return "안녕"

    with (tmp_path / "requests.txt").open("wb") as plugin:
        plugin.write(b"Bad\nHello\n")
        plugin.flush()
        started = exchange(fail)
        wait_until(lambda: read(tmp_path / "answers.txt") == "Hello\t안녕\n")
        time.sleep(0.1)
    assert len(tries) == 2
    assert started.error is None


def test_a_text_that_kept_its_original_is_tried_again(exchange, tmp_path):
    (tmp_path / "answers.txt").write_bytes(b"Hello\tHello\n")
    with (tmp_path / "requests.txt").open("wb") as plugin:
        plugin.write(b"Hello\n")
        plugin.flush()
        exchange(lambda system, user: "안녕")
        wait_until(lambda: read(tmp_path / "answers.txt") == "Hello\tHello\nHello\t안녕\n")


def test_the_owner_can_see_what_ended_the_exchange(exchange, tmp_path):
    def fail(system, user):
        raise ValueError("odd answer")

    with (tmp_path / "requests.txt").open("wb") as plugin:
        plugin.write(b"Hello\n")
        plugin.flush()
        started = exchange(fail)
        wait_until(lambda: started.error is not None)
    assert "odd answer" in str(started.error)


def test_a_file_that_is_locked_for_a_moment_is_read_later(tmp_path, monkeypatch):
    path = tmp_path / "requests.txt"
    path.write_bytes(b"old\nnew\n")

    def refuse(*_):
        raise PermissionError

    with monkeypatch.context() as patch:
        patch.setattr(server_module.Path, "open", refuse)
        lines, done = server_module._read_lines(path, 4)
    assert (lines, done) == ([], 4)
    assert server_module._read_lines(path, done) == (["new"], 8)

import hashlib
import io
import threading
import zipfile
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

from game_translator import model


@pytest.fixture
def server():
    """Serves the bytes in server.content, but only the first server.sends of each answer."""

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            start = int(self.headers.get("Range", "bytes=0-")[6:-1])
            rest = http_server.content[start:]
            self.send_response(206 if start else 200)
            self.send_header("Content-Length", str(len(rest)))
            self.end_headers()
            self.wfile.write(rest[: http_server.sends])

        def log_message(self, *_):
            pass

    with HTTPServer(("127.0.0.1", 0), Handler) as http_server:
        http_server.sends = None
        http_server.url = f"http://127.0.0.1:{http_server.server_port}/file.bin"
        threading.Thread(target=http_server.serve_forever, daemon=True).start()
        yield http_server
        http_server.shutdown()


def test_a_download_that_breaks_off_goes_on_where_it_stopped(server, tmp_path):
    server.content, server.sends = bytes(range(256)) * 20, 3000
    path = tmp_path / "file.bin"
    options = (server.url, hashlib.sha256(server.content).hexdigest(), path, lambda *_: None)
    with pytest.raises(model.ModelError, match="이어서"):
        model._download(*options)
    assert path.with_name("file.bin.part").stat().st_size == 3000
    model._download(*options)
    assert path.read_bytes() == server.content


def test_half_a_runtime_is_not_ready(server, tmp_path, monkeypatch):
    data = io.BytesIO()
    with zipfile.ZipFile(data, "w") as archive:
        archive.writestr("llama-server.exe", "server")
        archive.writestr("llama.dll", "library")
    server.content = data.getvalue()
    monkeypatch.setattr(model, "RUNTIME_URL", server.url)
    monkeypatch.setattr(model, "RUNTIME_SHA256", hashlib.sha256(server.content).hexdigest())
    name = model.DEFAULT
    model.model_path(name, tmp_path).parent.mkdir()
    model.model_path(name, tmp_path).touch()

    def fail(self, folder):
        (folder / "llama-server.exe").parent.mkdir(parents=True)
        (folder / "llama-server.exe").touch()
        raise OSError("No space left on device")

    with monkeypatch.context() as patch, pytest.raises(OSError):
        patch.setattr(zipfile.ZipFile, "extractall", fail)
        model.download(name, lambda *_: None, tmp_path)
    assert not model.is_ready(name, tmp_path)

    model.download(name, lambda *_: None, tmp_path)
    assert model.is_ready(name, tmp_path)
    assert (model.server_path(tmp_path).parent / "llama.dll").read_text() == "library"


def test_requests_to_this_computer_skip_the_proxy(server, monkeypatch):
    server.content = b"ok"
    monkeypatch.setenv("http_proxy", "http://127.0.0.1:1")
    monkeypatch.delenv("no_proxy", raising=False)
    with model.open_local(server.url, timeout=5) as response:
        assert response.read() == b"ok"

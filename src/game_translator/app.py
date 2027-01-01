"""The app's window and tray icon."""

import ctypes
from collections.abc import Callable
from ctypes import wintypes
from dataclasses import asdict
from pathlib import Path
from typing import Any

import webview

from game_translator import model
from game_translator.controller import Controller, Step, explain
from game_translator.glossary import plain, read_json, write_json
from game_translator.translator import LANGUAGES
from game_translator.unity_mod import ModError

TITLE = "게임 번역기"
_UI = Path(__file__).parent / "ui"
# window: what it does while a game is translated.
_DEFAULTS = {"target": "ko", "window": "hide", "model": model.DEFAULT}


class Page:
    """What the page in the window can ask for. pywebview runs every call in its own thread."""

    def __init__(self, controller: Controller, data: Path = model.DATA) -> None:
        self._controller = controller
        self._data = data
        self._settings = _load_settings(data / "settings.json")
        self._folder = ""
        self._hide: Callable[[], None] = lambda: None
        self._notify: Callable[[str], None] = lambda message: None

    def games(self, only_running: bool = False) -> list[dict[str, Any]]:
        return [
            asdict(game) | {"folder": str(game.folder)}
            for game in self._controller.games(only_running)
        ]

    def models(self) -> dict[str, int]:
        """Return the models to choose from, each with the size of its download or 0 if it is here."""
        return {
            name: 0 if model.is_ready(name, self._data) else each.size
            for name, each in model.MODELS.items()
        }

    def state(self, after: int) -> dict[str, Any]:
        lines = [
            {
                "number": line.number,
                "source": _readable(line.source),
                "result": _readable(line.result),
            }
            for line in self._controller.lines(after)
        ]
        return asdict(self._controller.status()) | {"folder": self._folder, "lines": lines}

    def start(self, folder: str, launches: bool = True) -> None:
        self._folder = folder
        names = {str(game.folder): game.name for game in self._controller.games()}
        settings = self._settings
        self._controller.start(
            Path(folder),
            names.get(folder, ""),
            settings["target"],
            settings["model"],
            launches=launches,
        )

    def stop(self) -> None:
        self._controller.stop()

    def remove(self, folder: str) -> str:
        """Return why the plugin could not be taken out, or an empty string."""
        try:
            self._controller.remove(Path(folder))
        except (OSError, ModError) as error:
            return explain(error)
        return ""

    def settings(self) -> dict[str, str]:
        return self._settings

    def save(self, settings: dict[str, str]) -> None:
        self._settings = settings
        write_json(self._data / "settings.json", settings)

    def hide(self) -> None:
        self._hide()

    def notify(self, message: str) -> None:
        self._notify(message)


def run() -> None:
    """Show the window until the user quits. A second start only shows the first one's window."""
    if _show_running_app():
        return
    controller = Controller()
    page = Page(controller)
    window = webview.create_window(
        TITLE, str(_UI / "index.html"), js_api=page, width=960, height=640, min_size=(380, 380)
    )
    page._hide = window.hide
    quitting = False

    def on_closing() -> bool | None:
        if quitting or controller.status().step in (Step.IDLE, Step.FAILED):
            return None
        window.hide()  # The game still needs the app.
        return False

    def quit_app() -> None:
        nonlocal quitting
        quitting = True
        window.destroy()

    window.events.closing += on_closing
    window.events.shown += lambda: _add_tray_icon(window, page, quit_app)
    webview.start(icon=str(_UI / "icon.ico"))
    controller.close()


def _load_settings(path: Path) -> dict[str, str]:
    try:
        saved = read_json(path)
    except (OSError, ValueError):  # Missing on the first start, or damaged.
        return _DEFAULTS
    settings = _DEFAULTS | saved
    for name, choices in (("target", LANGUAGES), ("model", model.MODELS)):
        if settings[name] not in choices:  # A later version may no longer offer a model.
            settings[name] = _DEFAULTS[name]
    return settings


def _readable(text: str) -> str:
    """Return a line of the game without its markup; ○ stands for a number the game fills in."""
    return plain(text, "○").strip()


def _show_running_app() -> bool:
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.CreateMutexW(None, False, "game-translator")  # Windows frees it when the app exits.
    already_exists = 183
    if ctypes.get_last_error() != already_exists:
        return False
    user32 = ctypes.WinDLL("user32")
    user32.FindWindowW.restype = wintypes.HWND
    window = wintypes.HWND(user32.FindWindowW(None, TITLE))
    restore = 9
    user32.ShowWindow(window, restore)
    user32.SetForegroundWindow(window)
    return True


def _add_tray_icon(window: webview.Window, page: Page, quit_app: Callable[[], None]) -> None:
    # .NET modules exist only after pywebview has started.
    from System import Action
    from System.Drawing import Icon
    from System.Windows.Forms import (
        ContextMenuStrip,
        Form,
        MouseButtons,
        NotifyIcon,
        ToolTipIcon,
    )

    def show() -> None:
        window.show()
        window.restore()

    def add() -> None:
        menu = ContextMenuStrip()
        menu.Items.Add("창 열기").Click += lambda *_: show()
        menu.Items.Add("끝내기").Click += lambda *_: quit_app()
        icon = NotifyIcon()
        icon.Icon = Icon(str(_UI / "icon.ico"))
        icon.Text = TITLE
        icon.ContextMenuStrip = menu
        icon.MouseClick += lambda _, click: show() if click.Button == MouseButtons.Left else None
        icon.BalloonTipClicked += lambda *_: show()
        icon.Visible = True

        def notify(message: str) -> None:
            if Form.ActiveForm is None:  # Otherwise the user is looking at the page.
                icon.ShowBalloonTip(10000, TITLE, message, ToolTipIcon.Warning)

        page._notify = lambda message: window.native.Invoke(Action(lambda: notify(message)))
        window.native.Disposed += lambda *_: icon.Dispose()

    # Windows sends the icon's clicks to the thread that made it, which has to be the window's.
    window.native.Invoke(Action(add))

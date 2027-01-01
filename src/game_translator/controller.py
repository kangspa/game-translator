"""The app's state: which game is being translated, and what the user has to do next."""

import re
import threading
import time
import urllib.error
from collections import deque
from collections.abc import Callable
from dataclasses import dataclass, replace
from enum import StrEnum
from pathlib import Path
from types import ModuleType

from game_translator import model, sts2_mod, unity_mod, unreal_mod
from game_translator.games import (
    Engine,
    Game,
    inspect_game,
    is_running,
    launch,
    process_ids,
    processes_in,
    steam_games,
)
from game_translator.glossary import Glossary, LearnedTerms, official_terms, plain
from game_translator.official_text import OfficialText, read_official_text
from game_translator.server import FileExchange, TranslationServer
from game_translator.translator import OWN_NAMES, LlamaServer, PlamoPrompts, Prompts, Translator

# Written into each game's plugin settings at install time, so it cannot change per run.
PORT = 47811
# A model that ends sooner by itself would only do so again.
_MIN_SECONDS = 60
# UE4SS searches a game that it does not know for up to 120 seconds.
_PLUGIN_SECONDS = 150
# Steam may have to start first. Later than this, a game is one that the player opened.
_LAUNCH_SECONDS = 60


class Step(StrEnum):
    IDLE = "idle"
    CLOSE_GAME = "close_game"  # The plugin loads only when a game starts.
    OPEN_GAME = "open_game"
    OPENING_GAME = "opening_game"  # The app has asked Steam to start it.
    DOWNLOADING = "downloading"
    LOADING = "loading"
    TRANSLATING = "translating"
    FAILED = "failed"


@dataclass(frozen=True)
class Status:
    step: Step = Step.IDLE
    game: str = ""
    message: str = ""
    progress: float = 0.0


@dataclass(frozen=True)
class GameEntry:
    name: str
    folder: Path
    running: bool
    installed: bool  # The plugin is in the game's folder.
    problem: str  # Why the game cannot be translated, or "".
    opened: bool = False  # The player has just opened it, so it needs no click.


@dataclass(frozen=True)
class Line:
    number: int
    source: str
    result: str


class Controller:
    def __init__(self, port: int = PORT, data: Path = model.DATA) -> None:
        self._data = data
        # Processes that ran while nobody answered. A Unity plugin turns itself off then, until its
        # game is started again.
        self._unanswered = process_ids()
        self._server = TranslationServer(port, on_plugin_off=self._remember_processes)
        self._status = Status()
        self._lines: deque[Line] = deque(maxlen=200)
        self._line_count = 0
        self._stop = threading.Event()
        self._worker: threading.Thread | None = None
        self._model = model.DEFAULT
        self._folder: Path | None = None
        self._lock = threading.RLock()  # A click and an opened game can start at the same time.
        # Games that are not to start by themselves until they have been closed: they ran before the
        # app, or it has dealt with them. The time is until when one may still be about to appear.
        self._known = {game.folder: 0.0 for game in steam_games() if game.running}

    def games(self, only_running: bool = False) -> list[GameEntry]:
        self._unanswered.intersection_update(process_ids())  # Windows uses the numbers again.
        self._forget_closed_games()
        entries = [_entry(game) for game in steam_games(only_running=only_running)]
        return [
            replace(each, opened=each.folder not in self._known)
            if each.running and each.installed and not each.problem
            else each
            for each in entries
        ]

    def _forget_closed_games(self) -> None:
        worker = self._worker
        for folder, until in list(self._known.items()):
            if folder == self._folder and worker is not None and worker.is_alive():
                continue  # The worker itself notices when the game is opened again.
            if processes_in(folder):
                self._known[folder] = 0.0
            elif time.monotonic() > until:
                self._known.pop(folder, None)  # The page may ask twice at the same time.

    def status(self) -> Status:
        return self._status

    def lines(self, after: int = 0) -> list[Line]:
        """Return the lines translated since line number after, oldest first."""
        return [line for line in list(self._lines) if line.number > after]

    def start(
        self,
        folder: Path,
        name: str,
        target: str,
        model_name: str = model.DEFAULT,
        *,
        launches: bool = True,
    ) -> None:
        """Begin translating a game. Progress and problems show up in status(). launches: open the
        game too if it is closed, which only a player who asked for it expects."""
        with self._lock:
            self.stop()
            self._folder = folder
            self._known[folder] = 0.0
            self._lines.clear()
            self._line_count = 0
            self._stop = threading.Event()
            self._status = Status(Step.LOADING, name)
            self._model = model_name
            self._worker = threading.Thread(
                target=self._run, args=(folder, name, target, launches), daemon=True
            )
            self._worker.start()

    def stop(self) -> None:
        with self._lock:
            self._stop.set()
            if self._worker is not None:
                self._worker.join()
                self._worker = None
            self._status = Status()

    def remove(self, folder: Path) -> None:
        """Take the plugin out of a closed game and restore its files."""
        if processes_in(folder):
            raise unity_mod.ModError("게임이 완전히 꺼진 뒤에 다시 눌러 주세요.")
        game = self._find(folder)
        _mod_for(game).uninstall(game)

    def close(self) -> None:
        self.stop()
        self._server.close()

    def _run(self, folder: Path, name: str, target: str, launches: bool) -> None:
        try:
            self._prepare(folder, name, target, launches)
        except Exception as error:  # The app has no console: here is where every problem surfaces.
            self._status = Status(Step.FAILED, name, explain(error))

    def _prepare(self, folder: Path, name: str, target: str, launches: bool) -> None:
        ends = is_running(folder)  # Without being asked to, a running game ends for good.
        game = self._find(folder)
        mod = _mod_for(game)
        mod.check_supported(game)
        read_official = sts2_mod.read_official_text if mod is sts2_mod else read_official_text
        official = {
            source: text
            for source, text in read_official(folder, target).items()
            # Games keep each language's own name under one key, which pairs "English" with "한국어".
            if text != OWN_NAMES[target]
        }
        notice = ""
        opened_early: set[int] = set()
        # The plugins keep what they have shown, so a new model starts with a new install.
        used = self._data / "games" / _file_name(folder.name) / "model.txt"
        last = used.read_text(encoding="utf-8") if used.exists() else ""
        if mod.installed_language(game) != target or last != self._model:
            if not self._wait_until_closed(folder, name):
                return
            ends = False
            game = self._find(folder)
            options = {"port": PORT, "target": target, "official": official}
            if mod is sts2_mod:
                notice = _progress_notice()  # Before the install, which changes the answer.
            else:
                self._status = Status(Step.DOWNLOADING, name)
                options["progress"] = self._show_progress
                if game.engine is Engine.UNITY_IL2CPP:
                    notice = "이번 한 번은 게임이 켜지는 데 1분쯤 걸립니다."
                elif mod is unreal_mod:
                    notice = (
                        "Steam에서 직접 켜도 켜지지 않거나 멈추면, 게임을 끄고 목록에서 "
                        "'원래대로 되돌리기'를 눌러 주세요."
                    )
            mod.install(game, self._data / "downloads", **options)
            used.parent.mkdir(parents=True, exist_ok=True)
            used.write_text(self._model, encoding="utf-8")
            opened_early = processes_in(folder)  # During the download: it runs without the plugin.
        if not model.is_ready(self._model, self._data):
            self._status = Status(Step.DOWNLOADING, name)
            model.download(self._model, self._show_progress, self._data)
        without_plugin = opened_early | (self._unanswered if mod is unity_mod else set())
        message = "준비가 끝나기 전에 켠 게임은 다시 켜야 번역됩니다."
        if processes_in(folder) & without_plugin:
            if not self._wait_until_closed(folder, name, message):
                return
            ends = False
        step = Step.OPEN_GAME
        # What Slay the Spire 2 will do differently has to be read before it covers this window.
        launches = launches and not ends and not (mod is sts2_mod and notice)
        if launches and game.app_id and not processes_in(folder) and not self._stop.is_set():
            self._known[folder] = time.monotonic() + _LAUNCH_SECONDS
            launch(game)
            step = Step.OPENING_GAME
        while self._wait(step, name, lambda: is_running(folder), notice):
            self._known[folder] = 0.0  # Steam has opened it.
            notice = self._translate(game, name, target, official)
            step = Step.OPEN_GAME  # The player has closed it, and may not want it back.

    def _translate(self, game: Game, name: str, target: str, official: dict[str, str]) -> str:
        """Answer the game until it is closed, or the model ends by itself and has to be started
        again. The model holds video memory only that long. Return what the user should know before
        the next start."""
        self._status = Status(Step.LOADING, name)
        server = model.ModelServer(self._model, self._data)
        exchange = None
        try:
            server.wait_until_ready()
            glossary = Glossary(official_terms(official))
            saved = self._data / "games" / _file_name(game.folder.name) / self._model
            translator = Translator(
                LlamaServer(server.url),
                glossary,
                target,
                saved / f"{target}.json",
                OfficialText(official),
                LearnedTerms(glossary, saved / f"{target}.terms.json"),
                Prompts() if model.MODELS[self._model].takes_instructions else PlamoPrompts(),
            )
            self._server.connect(translator, self._remember)
            ready = time.monotonic()
            if _mod_for(game) is unreal_mod:
                folder = unreal_mod.exchange_folder(game)
                exchange = FileExchange(folder, translator, self._remember)

            def is_over() -> bool:
                failed = exchange is not None and exchange.error is not None
                return failed or not server.is_running() or not processes_in(game.folder)

            started: float | None = None  # Until then only a launcher of the game may be running.

            def is_decided() -> bool:
                nonlocal started
                if started is None and processes_in(game.exe.parent):
                    started = time.monotonic()
                late = started is not None and time.monotonic() - started > _PLUGIN_SECONDS
                return exchange.plugin_state != "" or late or is_over()

            if exchange is not None:
                message = "게임이 다 켜지기를 기다리고 있습니다."
                self._wait(Step.LOADING, name, is_decided, message)
            works = exchange is None or exchange.plugin_state == "ready"
            if works:
                self._wait(Step.TRANSLATING, name, is_over)
            if not server.is_running() and time.monotonic() - ready < _MIN_SECONDS:
                raise model.ModelError(
                    "번역 모델이 켜지자마자 멈췄습니다. 그래픽 메모리가 부족할 수 있습니다. "
                    "게임의 그래픽 설정을 낮추고 다시 시도해 주세요."
                )
            if exchange is not None and exchange.error is not None and server.is_running():
                raise exchange.error
            if works or not server.is_running() or self._stop.is_set():
                return ""
            # Unlike in Unity, only running a game shows whether the plugin works there.
            if exchange.plugin_state == "" and not processes_in(game.folder):
                return (
                    "번역 기능이 켜지기 전에 게임이 꺼졌습니다. 저절로 꺼졌다면 목록에서 "
                    "'원래대로 되돌리기'를 눌러 주세요."
                )
            raise unity_mod.ModError(
                "이 게임에서는 번역 기능이 켜지지 않았습니다. 게임을 껐다 켜도 같으면 아직 번역할 수 "
                "없는 게임이니, 목록에서 '원래대로 되돌리기'를 눌러 주세요."
            )
        finally:
            self._server.disconnect()
            server.stop()  # Before the exchange, which may still wait for an answer.
            if exchange is not None:
                exchange.close()

    def _wait_until_closed(self, folder: Path, name: str, message: str = "") -> bool:
        return self._wait(Step.CLOSE_GAME, name, lambda: not processes_in(folder), message)

    def _wait(self, step: Step, name: str, done: Callable[[], bool], message: str = "") -> bool:
        """Show step until done. Return False if the user stopped."""
        while not self._stop.is_set():
            if done():
                return True
            self._status = Status(step, name, message)
            self._stop.wait(1)
        return False

    def _find(self, folder: Path) -> Game:
        for game in steam_games():
            if game.folder == folder:
                return game
        return inspect_game(folder)

    def _show_progress(self, done: int, total: int) -> None:
        if self._stop.is_set():
            raise model.ModelError("다운로드를 멈췄습니다. 다음에 이어서 받습니다.")
        self._status = replace(self._status, progress=done / total)

    def _remember_processes(self) -> None:
        self._unanswered = process_ids()

    def _remember(self, source: str, result: str) -> None:
        if not any(letter.isalpha() for letter in plain(source, "")):
            return  # Scores and prices change all the time and have nothing to read.
        self._line_count += 1
        self._lines.append(Line(self._line_count, source, result))


def explain(error: Exception) -> str:
    """Return what the user can do about error."""
    if isinstance(error, urllib.error.URLError):
        return "파일을 내려받지 못했습니다. 인터넷 연결을 확인하고 다시 시도해 주세요."
    if isinstance(error, PermissionError):
        return (
            f"파일을 바꿀 권한이 없습니다: {error.filename}\n"
            "게임이 꺼져 있는지 확인하고 다시 시도해 주세요."
        )
    if isinstance(error, (OSError, unity_mod.ModError, model.ModelError)):
        return str(error)
    return f"예상하지 못한 문제가 생겼습니다. 다시 시도해 주세요.\n{type(error).__name__}: {error}"


def _entry(game: Game) -> GameEntry:
    mod, problem = _mod_for(game), ""
    try:
        mod.check_supported(game)
    except unity_mod.ModError as error:
        problem = str(error)
    except OSError:
        problem = "게임 파일을 읽지 못했습니다. 업데이트 중이면 끝난 뒤에 다시 확인합니다."
    installed = (game.folder / mod.RECORD).exists()
    return GameEntry(game.name, game.folder, game.running, installed, problem)


def _mod_for(game: Game) -> ModuleType:
    if sts2_mod.is_slay_the_spire_2(game.folder):
        return sts2_mod
    return unreal_mod if game.engine is Engine.UNREAL else unity_mod


def _progress_notice() -> str:
    """Tell a player who used no mods until now what Slay the Spire 2 does when one is added."""
    if sts2_mod.returns_to_old_progress():
        return (
            "이 게임은 모드를 쓸 때의 진행 상황을 따로 저장합니다. 그래서 마지막으로 모드를 썼을 때의 "
            "진행 상황이 보입니다. 지금 진행 상황은 그대로 남아 있고, 모드를 빼면 다시 나옵니다."
        )
    if not sts2_mod.mods_allowed():
        return "게임이 모드를 불러올지 물으면 허용하고, 게임을 다시 켜 주세요."
    return ""


def _file_name(name: str) -> str:
    return re.sub(r"[^\w-]+", "-", name).strip("-")

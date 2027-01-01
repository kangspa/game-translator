import threading
import time

import pytest

from game_translator import controller, model, sts2_mod, unity_mod, unreal_mod
from game_translator.controller import Controller, Step
from game_translator.games import Engine, Game
from game_translator.translator import PlamoPrompts


class FakeModelServer:
    url = "http://127.0.0.1:1"

    def __init__(self, name, data):
        pass

    def wait_until_ready(self):
        pass

    def is_running(self):
        return True

    def stop(self):
        pass


@pytest.fixture
def installs(monkeypatch):
    """Record which module installs, instead of touching a game or starting a model."""
    calls = []
    for mod in (sts2_mod, unity_mod, unreal_mod):
        monkeypatch.setattr(mod, "check_supported", lambda game: None)
        monkeypatch.setattr(mod, "installed_language", lambda game: None)
        monkeypatch.setattr(
            mod, "install", lambda *_, mod=mod, **options: calls.append((mod, options))
        )
    monkeypatch.setattr(
        sts2_mod, "read_official_text", lambda *_: {"Block": "방어도", "English": "한국어"}
    )
    monkeypatch.setattr(controller, "read_official_text", lambda *_: {})
    monkeypatch.setattr(model, "is_ready", lambda *_: True)
    monkeypatch.setattr(model, "ModelServer", FakeModelServer)
    monkeypatch.setattr(controller, "steam_games", lambda **_: [])
    monkeypatch.setattr(
        controller,
        "inspect_game",
        lambda folder: Game("Game", folder, None, Engine.UNKNOWN, True, None),
    )
    return calls


@pytest.fixture
def game(monkeypatch):
    """The processes of the game. Its window shows as soon as it has one."""
    pids = set()
    monkeypatch.setattr(controller, "processes_in", lambda folder: set(pids))
    monkeypatch.setattr(controller, "is_running", lambda folder: bool(pids))
    return pids


def wait_for(app, step):
    end = time.monotonic() + 5
    while app.status().step is not step and time.monotonic() < end:
        time.sleep(0.01)
    assert app.status().step is step
    return app.status()


def run_until_open_game(folder, data):
    app = Controller(port=0, data=data)
    try:
        app.start(folder, "Game", "ko")
        return wait_for(app, Step.OPEN_GAME)
    finally:
        app.close()


def test_slay_the_spire_2_gets_its_own_mod_and_a_warning(installs, tmp_path, monkeypatch):
    (tmp_path / "data_sts2_windows_x86_64").mkdir()
    (tmp_path / "data_sts2_windows_x86_64/sts2.dll").touch()
    monkeypatch.setattr(sts2_mod, "returns_to_old_progress", lambda: True)
    status = run_until_open_game(tmp_path, tmp_path / "data")
    assert [mod for mod, _ in installs] == [sts2_mod]
    assert installs[0][1]["official"] == {"Block": "방어도"}
    assert "진행 상황" in status.message


def test_other_games_get_the_unity_plugin(installs, tmp_path):
    status = run_until_open_game(tmp_path, tmp_path / "data")
    assert [mod for mod, _ in installs] == [unity_mod]
    assert status.step is Step.OPEN_GAME
    assert status.message == ""


@pytest.fixture
def unreal(installs, tmp_path, monkeypatch):
    """The folder through which the plugin of an Unreal game asks."""
    folder = tmp_path / "Game/Binaries/Win64/ue4ss/Mods/GameTranslator"
    folder.mkdir(parents=True)
    exe = folder.parents[2] / "Game-Win64-Shipping.exe"
    monkeypatch.setattr(
        controller,
        "inspect_game",
        lambda folder: Game("Game", folder, exe, Engine.UNREAL, True, None),
    )
    return folder


def test_an_unreal_game_asks_through_files(installs, unreal, game, tmp_path):
    app = Controller(port=0, data=tmp_path / "data")
    try:
        app.start(tmp_path, "Game", "ko")
        assert "되돌리기" in wait_for(app, Step.OPEN_GAME).message
        assert [mod for mod, _ in installs] == [unreal_mod]
        game.add(1)
        wait_for(app, Step.LOADING)
        with (unreal / "requests.txt").open("wb") as plugin:
            plugin.write(b"\tready\n")
            plugin.flush()
            wait_for(app, Step.TRANSLATING)
        game.clear()
        wait_for(app, Step.OPEN_GAME)
    finally:
        app.close()


@pytest.mark.parametrize("why", ["too late", "unsupported"])
def test_an_unreal_game_without_the_plugin_is_a_problem(unreal, game, tmp_path, monkeypatch, why):
    monkeypatch.setattr(controller, "_PLUGIN_SECONDS", 0 if why == "too late" else 60)
    app = Controller(port=0, data=tmp_path / "data")
    try:
        app.start(tmp_path, "Game", "ko")
        wait_for(app, Step.OPEN_GAME)
        game.add(1)
        if why == "unsupported":
            wait_for(app, Step.LOADING)
            time.sleep(0.1)
            (unreal / "requests.txt").write_bytes(b"\tunsupported\n")
        assert "되돌리기" in wait_for(app, Step.FAILED).message
    finally:
        app.close()


def test_an_unreal_game_may_close_before_the_plugin_is_ready(unreal, game, tmp_path, monkeypatch):
    monkeypatch.setattr(controller, "_PLUGIN_SECONDS", 0)
    # Only a launcher in the folder above runs, which may take as long as the player wants.
    monkeypatch.setattr(
        controller, "processes_in", lambda folder: set(game) if folder == tmp_path else set()
    )
    app = Controller(port=0, data=tmp_path / "data")
    try:
        app.start(tmp_path, "Game", "ko")
        wait_for(app, Step.OPEN_GAME)
        game.add(1)
        wait_for(app, Step.LOADING)
        time.sleep(1.2)
        assert app.status().step is Step.LOADING
        game.clear()
        assert "저절로 꺼졌다면" in wait_for(app, Step.OPEN_GAME).message
    finally:
        app.close()


def test_a_problem_while_answering_an_unreal_game_is_shown(unreal, game, tmp_path, monkeypatch):
    def fail(translator, text):
        raise ValueError("odd answer")

    monkeypatch.setattr(controller.Translator, "translate", fail)
    app = Controller(port=0, data=tmp_path / "data")
    try:
        app.start(tmp_path, "Game", "ko")
        wait_for(app, Step.OPEN_GAME)
        game.add(1)
        wait_for(app, Step.LOADING)
        time.sleep(0.1)
        (unreal / "requests.txt").write_bytes(b"\tready\nHello\n")
        assert "odd answer" in wait_for(app, Step.FAILED).message
    finally:
        app.close()


def test_the_model_runs_only_while_the_game_does(installs, game, tmp_path, monkeypatch):
    stopped = []
    monkeypatch.setattr(FakeModelServer, "stop", lambda self: stopped.append(self))
    app = Controller(port=0, data=tmp_path / "data")
    try:
        app.start(tmp_path, "Game", "ko")
        wait_for(app, Step.OPEN_GAME)
        game.add(1)
        wait_for(app, Step.TRANSLATING)
        assert not stopped
        game.clear()
        wait_for(app, Step.OPEN_GAME)
        assert len(stopped) == 1
        game.add(2)
        wait_for(app, Step.TRANSLATING)
        app.stop()
        assert len(stopped) == 2
        assert app.status().step is Step.IDLE
    finally:
        app.close()


@pytest.fixture
def launches(installs, game, monkeypatch):
    """Let Steam know the game, and record how often the app starts it."""
    calls = []
    monkeypatch.setattr(
        controller,
        "inspect_game",
        lambda folder: Game("Game", folder, None, Engine.UNITY_MONO, True, None, app_id="7"),
    )
    monkeypatch.setattr(controller, "launch", lambda each: calls.append((each.app_id, *installs)))
    return calls


def test_a_closed_game_is_started_once_with_the_plugin_in(installs, game, launches, tmp_path):
    app = Controller(port=0, data=tmp_path / "data")
    try:
        app.start(tmp_path, "Game", "ko")
        wait_for(app, Step.OPENING_GAME)
        assert launches == [("7", *installs)]
        assert len(installs) == 1
        game.add(1)
        wait_for(app, Step.TRANSLATING)
        game.clear()
        wait_for(app, Step.OPEN_GAME)
        assert len(launches) == 1
    finally:
        app.close()


@pytest.mark.parametrize(("asked", "step"), [(True, "opening_game"), (False, "open_game")])
def test_a_game_closed_for_the_install_is_started_again(game, launches, tmp_path, asked, step):
    game.add(1)
    app = Controller(port=0, data=tmp_path / "data")
    try:
        app.start(tmp_path, "Game", "ko", launches=asked)
        wait_for(app, Step.CLOSE_GAME)
        assert launches == []
        game.clear()
        wait_for(app, Step(step))
        assert len(launches) == asked
    finally:
        app.close()


@pytest.fixture
def prepared(installs, tmp_path, monkeypatch):
    """Let the game have the plugin already, with the settings that the tests use."""
    monkeypatch.setattr(unity_mod, "installed_language", lambda _: "ko")
    used = tmp_path / "data/games" / tmp_path.name / "model.txt"
    used.parent.mkdir(parents=True)
    used.write_text(model.DEFAULT, encoding="utf-8")
    record = tmp_path / unity_mod.RECORD
    record.parent.mkdir(parents=True, exist_ok=True)
    record.touch()


def test_stopping_during_the_preparation_starts_no_game(launches, prepared, tmp_path, monkeypatch):
    app = Controller(port=0, data=tmp_path / "data")
    monkeypatch.setattr(controller, "read_official_text", lambda *_: app._stop.wait(5) and {})
    app.start(tmp_path, "Game", "ko")
    app.close()
    assert launches == []


def test_a_game_that_ends_during_the_preparation_stays_closed(
    game, launches, prepared, tmp_path, monkeypatch
):
    game.add(1)
    monkeypatch.setattr(controller, "read_official_text", lambda *_: game.clear() or {})
    app = Controller(port=0, data=tmp_path / "data")
    try:
        app.start(tmp_path, "Game", "ko")
        wait_for(app, Step.OPEN_GAME)
        assert launches == []
    finally:
        app.close()


def test_a_game_opened_by_the_player_needs_no_click(
    game, launches, prepared, tmp_path, monkeypatch
):
    windows = set()
    monkeypatch.setattr(controller, "is_running", lambda folder: bool(windows))
    monkeypatch.setattr(
        controller,
        "steam_games",
        lambda **_: [
            Game("Game", tmp_path, None, Engine.UNITY_MONO, True, None, bool(windows), "7")
        ],
    )

    def show(*pids, window=True):
        game.clear()
        game.update(pids)
        windows.clear()
        windows.update(pids if window else ())
        return app.games()[0].opened

    windows.add(1)
    game.add(1)
    app = Controller(port=0, data=tmp_path / "data")
    try:
        assert not show(1)  # It ran before the app.
        assert not show()
        assert show(2)

        app.start(tmp_path, "Game", "ko", launches=False)
        wait_for(app, Step.TRANSLATING)
        assert not show(2)
        app.stop()
        assert not show(2)  # The player has stopped it.
        assert not show(2, window=False)
        assert not show(2)
        assert not show()
        assert show(3)

        show()
        app.start(tmp_path, "Game", "ko")
        wait_for(app, Step.OPENING_GAME)
        assert not show()
        app.stop()
        assert not show()  # Steam may still be about to open it.
        assert not show(4)
        assert not show()
        assert show(5)
        assert len(launches) == 1

        show()
        app.start(tmp_path, "Game", "ko")
        wait_for(app, Step.OPENING_GAME)
        show(6)
        wait_for(app, Step.TRANSLATING)
        app.stop()
        assert not show()
        assert show(7)  # However soon after the launch.
    finally:
        app.close()


def test_two_starts_at_the_same_time_leave_one_game_at_work(game, launches, prepared, tmp_path):
    app = Controller(port=0, data=tmp_path / "data")
    try:
        for _ in range(5):
            starts = [
                threading.Thread(target=app.start, args=(tmp_path, "Game", "ko")) for _ in range(4)
            ]
            for each in starts:
                each.start()
            for each in starts:
                each.join()
            wait_for(app, Step.OPENING_GAME)
    finally:
        app.close()


def test_the_number_of_an_ended_process_may_come_back(
    game, launches, prepared, tmp_path, monkeypatch
):
    monkeypatch.setattr(controller, "process_ids", lambda: {1, 2})
    app = Controller(port=0, data=tmp_path / "data")
    monkeypatch.setattr(controller, "process_ids", lambda: {2})
    app.games()
    try:
        game.add(1)
        app.start(tmp_path, "Game", "ko", launches=False)
        wait_for(app, Step.TRANSLATING)
    finally:
        app.close()


def test_a_game_that_failed_is_tried_again_only_when_it_is_opened_again(
    game, launches, prepared, tmp_path, monkeypatch
):
    monkeypatch.setattr(
        controller,
        "steam_games",
        lambda **_: [Game("Game", tmp_path, None, Engine.UNITY_MONO, True, None, bool(game), "7")],
    )
    monkeypatch.setattr(FakeModelServer, "is_running", lambda self: False)
    app = Controller(port=0, data=tmp_path / "data")
    try:
        game.add(1)
        assert app.games()[0].opened
        app.start(tmp_path, "Game", "ko", launches=False)
        wait_for(app, Step.FAILED)
        assert not app.games()[0].opened
        game.clear()
        assert not app.games()[0].opened
        game.add(2)
        assert app.games()[0].opened
    finally:
        app.close()


def test_a_running_game_that_is_ready_is_not_started(installs, game, launches, prepared, tmp_path):
    app = Controller(port=0, data=tmp_path / "data")
    game.add(1)
    try:
        app.start(tmp_path, "Game", "ko")
        wait_for(app, Step.TRANSLATING)
        assert launches == installs == []
    finally:
        app.close()


@pytest.mark.parametrize(("old_progress", "step"), [(True, "open_game"), (False, "opening_game")])
def test_a_warning_about_progress_is_read_before_the_game_starts(
    launches, tmp_path, monkeypatch, old_progress, step
):
    (tmp_path / "data_sts2_windows_x86_64").mkdir()
    (tmp_path / "data_sts2_windows_x86_64/sts2.dll").touch()
    monkeypatch.setattr(sts2_mod, "returns_to_old_progress", lambda: old_progress)
    monkeypatch.setattr(sts2_mod, "mods_allowed", lambda: True)
    app = Controller(port=0, data=tmp_path / "data")
    try:
        app.start(tmp_path, "Game", "ko")
        wait_for(app, Step(step))
        assert len(launches) == (not old_progress)
    finally:
        app.close()


def test_a_game_opened_during_the_install_has_to_be_opened_again(
    installs, game, tmp_path, monkeypatch
):
    monkeypatch.setattr(unity_mod, "install", lambda *_, **__: game.add(1))
    app = Controller(port=0, data=tmp_path / "data")
    try:
        app.start(tmp_path, "Game", "ko")
        assert "다시 켜야" in wait_for(app, Step.CLOSE_GAME).message
        game.clear()
        wait_for(app, Step.OPEN_GAME)
    finally:
        app.close()


@pytest.mark.parametrize(
    ("before_app", "failures", "step"),
    [(True, 0, "close_game"), (False, 5, "close_game"), (False, 4, "translating")],
)
def test_a_plugin_that_nobody_answered_needs_a_restart(
    installs, game, tmp_path, monkeypatch, before_app, failures, step
):
    monkeypatch.setattr(unity_mod, "installed_language", lambda _: "ko")
    used = tmp_path / "data/games" / tmp_path.name / "model.txt"
    used.parent.mkdir(parents=True)
    used.write_text(model.DEFAULT, encoding="utf-8")
    monkeypatch.setattr(controller, "process_ids", lambda: {1} if before_app else {2})
    app = Controller(port=0, data=tmp_path / "data")
    monkeypatch.setattr(controller, "process_ids", lambda: {1, 2})
    game.add(1)
    app._server._hold_seconds = 0
    for _ in range(failures):
        assert app._server._answer("text")[0] == 503
    try:
        app.start(tmp_path, "Game", "ko")
        wait_for(app, Step(step))
        assert installs == []
    finally:
        app.close()


def test_a_new_model_replaces_what_the_plugin_kept(installs, game, tmp_path, monkeypatch):
    monkeypatch.setattr(unity_mod, "installed_language", lambda _: "ko")
    app = Controller(port=0, data=tmp_path / "data")
    first, second = model.MODELS
    try:
        for name, expected in ((first, 1), (first, 1), (second, 2), (first, 3)):
            app.start(tmp_path, "Game", "ko", name)
            wait_for(app, Step.OPEN_GAME)
            assert len(installs) == expected
    finally:
        app.close()


@pytest.mark.parametrize("name", model.MODELS)
def test_each_model_keeps_its_own_translations(installs, game, tmp_path, monkeypatch, name):
    made = []
    monkeypatch.setattr(controller, "Translator", lambda *options: made.append(options))
    app = Controller(port=0, data=tmp_path / "data")
    try:
        app.start(tmp_path, "Game", "ko", name)
        wait_for(app, Step.OPEN_GAME)
        game.add(1)
        wait_for(app, Step.TRANSLATING)
    finally:
        app.close()
    _, _, _, cache, _, _, prompts = made[0]
    assert (cache.parent.name, cache.name) == (name, "ko.json")
    assert isinstance(prompts, PlamoPrompts) != model.MODELS[name].takes_instructions


def test_a_model_that_ends_by_itself_is_started_again(installs, game, tmp_path, monkeypatch):
    servers = []
    monkeypatch.setattr(FakeModelServer, "wait_until_ready", lambda self: servers.append(self))
    monkeypatch.setattr(FakeModelServer, "is_running", lambda self: len(servers) > 1)
    monkeypatch.setattr(controller, "_MIN_SECONDS", 0)
    app = Controller(port=0, data=tmp_path / "data")
    try:
        app.start(tmp_path, "Game", "ko")
        wait_for(app, Step.OPEN_GAME)
        game.add(1)
        wait_for(app, Step.TRANSLATING)
        assert len(servers) == 2
    finally:
        app.close()


def test_a_model_that_ends_at_once_is_a_problem(installs, game, tmp_path, monkeypatch):
    monkeypatch.setattr(FakeModelServer, "is_running", lambda self: False)
    app = Controller(port=0, data=tmp_path / "data")
    try:
        app.start(tmp_path, "Game", "ko")
        wait_for(app, Step.OPEN_GAME)
        game.add(1)
        assert "그래픽 메모리" in wait_for(app, Step.FAILED).message
    finally:
        app.close()


def test_slay_the_spire_2_may_be_opened_while_the_model_downloads(
    installs, game, tmp_path, monkeypatch
):
    (tmp_path / "data_sts2_windows_x86_64").mkdir()
    (tmp_path / "data_sts2_windows_x86_64/sts2.dll").touch()
    monkeypatch.setattr(sts2_mod, "returns_to_old_progress", lambda: False)
    monkeypatch.setattr(model, "is_ready", lambda *_: False)
    monkeypatch.setattr(model, "download", lambda *_: game.add(1))
    app = Controller(port=0, data=tmp_path / "data")
    try:
        app.start(tmp_path, "Game", "ko")
        wait_for(app, Step.TRANSLATING)
    finally:
        app.close()


def test_stopping_while_the_model_loads_never_shows_translating(
    installs, game, tmp_path, monkeypatch
):
    app = Controller(port=0, data=tmp_path / "data")
    seen = []
    monkeypatch.setattr(FakeModelServer, "wait_until_ready", lambda self: app._stop.set())
    monkeypatch.setattr(FakeModelServer, "stop", lambda self: seen.append(app.status().step))
    try:
        app.start(tmp_path, "Game", "ko")
        wait_for(app, Step.OPEN_GAME)
        game.add(1)
        app._worker.join(5)
        assert seen == [Step.LOADING]
    finally:
        app.close()


def test_an_unexpected_problem_is_shown(installs, tmp_path, monkeypatch):
    def fail(*_):
        raise ValueError("odd file")

    monkeypatch.setattr(controller, "read_official_text", fail)
    app = Controller(port=0, data=tmp_path / "data")
    try:
        app.start(tmp_path, "Game", "ko")
        assert "odd file" in wait_for(app, Step.FAILED).message
    finally:
        app.close()


def test_nothing_is_removed_while_the_game_is_still_closing(game, tmp_path):
    game.add(1)
    app = Controller(port=0, data=tmp_path / "data")
    try:
        with pytest.raises(unity_mod.ModError, match="완전히 꺼진 뒤"):
            app.remove(tmp_path)
    finally:
        app.close()


def test_numbers_are_not_listed_even_with_markup(tmp_path):
    app = Controller(port=0, data=tmp_path / "data")
    try:
        app._remember("<b>120</b>", "<b>120</b>")
        app._remember("{Damage:diff()}", "{Damage:diff()}")
        app._remember("<b>Fire</b>", "<b>불</b>")
        assert [line.result for line in app.lines()] == ["<b>불</b>"]
    finally:
        app.close()


def test_a_game_that_cannot_be_read_does_not_hide_the_others(tmp_path, monkeypatch):
    def check(game):
        if game.name == "Updating":
            raise PermissionError(13, "in use")

    games = [
        Game(name, tmp_path, None, Engine.UNITY_MONO, True, None) for name in ("Updating", "Fine")
    ]
    monkeypatch.setattr(controller, "steam_games", lambda **_: games)
    monkeypatch.setattr(unity_mod, "check_supported", check)
    updating, fine = Controller(port=0, data=tmp_path / "data").games()
    assert "읽지 못했습니다" in updating.problem
    assert fine.problem == ""


def test_games_say_why_they_cannot_be_translated(tmp_path, monkeypatch):
    game = Game("Game", tmp_path, None, Engine.GODOT, True, None)
    monkeypatch.setattr(controller, "steam_games", lambda **_: [game])
    (entry,) = Controller(port=0, data=tmp_path / "data").games()
    assert "Godot" in entry.problem
    assert not entry.installed

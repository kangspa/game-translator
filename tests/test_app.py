import json
import re

import pytest

from game_translator import app, model
from game_translator.app import Page
from game_translator.controller import Line, Status, Step
from game_translator.unity_mod import ModError


class FakeController:
    def __init__(self, lines=()):
        self._lines = list(lines)

    def status(self):
        return Status(Step.TRANSLATING, "Peglin")

    def lines(self, after):
        return [line for line in self._lines if line.number > after]

    def remove(self, folder):
        raise ModError("게임을 먼저 꺼 주세요.")


def test_page_gets_lines_without_markup_as_json(tmp_path):
    source = "Deal {Damage:diff()} [gold]damage[/gold]."
    page = Page(FakeController([Line(1, "Old", "옛 줄"), Line(2, source, "피해")]), tmp_path)
    state = json.loads(json.dumps(page.state(1)))
    assert state["step"] == "translating"
    assert [line["number"] for line in state["lines"]] == [2]
    assert state["lines"][0]["source"].split() == ["Deal", "○", "damage."]


def test_settings_survive_a_restart(tmp_path):
    settings = {"target": "ja", "window": "stay", "model": list(model.MODELS)[-1]}
    Page(FakeController(), tmp_path).save(settings)
    assert Page(FakeController(), tmp_path).settings() == settings


@pytest.mark.parametrize("content", ["", "[]", '{"target": "xx"}'])
def test_unusable_settings_fall_back_to_the_defaults(tmp_path, content):
    (tmp_path / "settings.json").write_text(content, encoding="utf-8")
    settings = Page(FakeController(), tmp_path).settings()
    assert settings == {"target": "ko", "window": "hide", "model": model.DEFAULT}


@pytest.mark.parametrize("saved", [{}, {"model": "taken-out-again"}])
def test_other_settings_stay_when_the_model_is_unknown(tmp_path, saved):
    content = json.dumps({"target": "ja", "window": "stay"} | saved)
    (tmp_path / "settings.json").write_text(content, encoding="utf-8")
    settings = Page(FakeController(), tmp_path).settings()
    assert settings == {"target": "ja", "window": "stay", "model": model.DEFAULT}


def test_page_knows_how_long_each_download_is(tmp_path, monkeypatch):
    monkeypatch.setattr(model, "is_ready", lambda name, data: name == model.DEFAULT)
    sizes = Page(FakeController(), tmp_path).models()
    assert list(sizes) == list(model.MODELS)
    assert sizes.pop(model.DEFAULT) == 0
    assert all(sizes.values())


def test_failed_removal_is_explained(tmp_path):
    assert Page(FakeController(), tmp_path).remove("C:/Game") == "게임을 먼저 꺼 주세요."


def test_page_offers_every_target_language():
    page = (app._UI / "app.js").read_text(encoding="utf-8")
    languages = page.split("const LANGUAGES = {")[1].split("}")[0]
    assert {part.split(":")[0].strip() for part in languages.split(",")} == set(app.LANGUAGES)


def test_page_offers_every_model():
    page = (app._UI / "app.js").read_text(encoding="utf-8")
    models = page.split("const MODELS = {")[1].split("}")[0]
    assert re.findall(r'"([^"]+)":', models) == list(model.MODELS)

"""Run the Lua plugin for Unreal games on a stand-in for the engine and the mod loader."""

from pathlib import Path

import pytest
from lupa.lua54 import LuaRuntime

PLUGIN = Path(__file__).parents[1] / "src/game_translator/plugins/unreal/main.lua"
ENGINE = """
package.preload.config = function() return { font = "C:/font.ttf", sample = "x" } end
objects, tick, cancelled, calls_work, next_address = {}, nil, false, true, 0

function FText(text) return { ToString = function() return text end } end
function FName(name) return { ToString = function() return name end } end
local missing = { IsValid = function() return false end }

function add(text, class)
    next_address = next_address + 1
    local widget = { alive = true, shown = true, address = next_address, writes = 0 }
    widget.Text = FText(text)
    widget.TextDelegate = { FunctionName = FName("None") }
    widget.Font = { FontObject = missing }
    function widget:IsValid() return self.alive end
    function widget:GetAddress() return self.address end
    function widget:IsVisible() return self.shown end
    function widget:GetParent() return self.parent or missing end
    function widget:GetOuter() return self.outer or missing end
    function widget:IsA() return self.in_viewport ~= nil end
    function widget:IsInViewport() return self.in_viewport end
    function widget:SetText(value) self.Text = value; self.writes = self.writes + 1 end
    objects[class or "TextBlock"] = objects[class or "TextBlock"] or {}
    table.insert(objects[class or "TextBlock"], widget)
    return widget
end
function write(widget, text) widget.Text = FText(text) end
function read(widget) return widget.Text:ToString() end
function bind(widget) widget.TextDelegate.FunctionName = FName("GetTime") end

-- As CreateWidget does with another widget as the owner.
function put_into(widget, owner)
    local class = { GetFName = function() return FName("WidgetTree") end }
    widget.in_viewport = false
    widget.outer = {
        IsValid = function() return true end,
        GetClass = function() return class end,
        GetOuter = function() return owner end,
    }
end
-- A font whose own fallback lacks the letter "x".
function give_font(widget)
    local fallback = { FontFilename = "old.ttf" }
    local typeface = { Typeface = { Fonts = { { Font = fallback } } } }
    local font = { FontCacheType = 1, CompositeFont = { FallbackTypeface = typeface } }
    function font:IsValid() return true end
    function font:GetAddress() return -1 end
    objects.Font = { font }
    font.alive = true
    widget.Font.FontObject = font
    function widget:ForceLayoutPrepass() end
    function widget:GetDesiredSize() return { X = 1 } end
    return fallback
end

function FindAllOf(class)
    local found = {}
    for _, object in ipairs(objects[class] or {}) do
        if object.alive then found[#found + 1] = object end
    end
    return found[1] and found
end
function StaticFindObject()
    return {
        IsValid = function() return true end,
        Len = function(_, text) return calls_work and #text or 0 end,
    }
end
function LoopInGameThreadWithDelay(_, callback) tick = callback; return 1 end
function CancelDelayedAction() cancelled = true end
log = ""
function print(line) log = log .. line end
"""


class Plugin:
    def __init__(self, folder: Path) -> None:
        self.lua = LuaRuntime()
        self.lua.execute(ENGINE)
        self.engine = self.lua.globals()
        self._folder = folder

    def start(self) -> None:
        self.lua.execute(PLUGIN.read_text(encoding="utf-8"))

    def run(self, times: int = 1) -> None:
        for _ in range(times):
            self.engine.tick()

    def requests(self) -> list[str]:
        return (self._folder / "requests.txt").read_text(encoding="utf-8").splitlines()

    def answer(self, line: str) -> None:
        with (self._folder / "answers.txt").open("a", encoding="utf-8", newline="") as file:
            file.write(line)


@pytest.fixture
def plugin(tmp_path, monkeypatch):
    folder = tmp_path / "ue4ss/Mods/GameTranslator"
    folder.mkdir(parents=True)
    monkeypatch.chdir(tmp_path)  # Unreal starts in the folder of the exe.
    plugin = Plugin(folder)
    yield plugin
    assert plugin.engine.log == ""  # The plugin only logs its own errors.


def test_shows_the_answer_in_place_of_the_text(plugin):
    widget = plugin.engine.add("Two\nlines\\")
    rich = plugin.engine.add("Bye", "RichTextBlock")
    plugin.start()
    plugin.run(3)
    assert plugin.requests() == ["\tready", "Two\\nlines\\\\", "Bye"]
    plugin.answer("Two\\nlines\\\\\t두\\n줄\nBye\t안")
    plugin.run()
    assert plugin.engine.read(widget) == "두\n줄"
    assert plugin.engine.read(rich) == "Bye"  # The app is still writing that line.
    plugin.answer("녕\n")
    plugin.run(5)
    assert plugin.engine.read(rich) == "안녕"
    assert (widget.writes, rich.writes) == (1, 1)
    assert len(plugin.requests()) == 3


def test_known_answers_are_shown_without_asking(plugin):
    plugin.answer("Hello\t안녕\n")
    widget = plugin.engine.add("Hello")
    plugin.start()
    plugin.run()
    assert plugin.engine.read(widget) == "안녕"
    assert plugin.requests() == ["\tready"]


def test_a_sentence_that_is_typed_is_sent_once(plugin):
    widget = plugin.engine.add("")
    plugin.start()
    sentence = "I am here."
    for end in range(1, len(sentence) + 1):
        plugin.engine.write(widget, sentence[:end])
        plugin.run(1 if end > 1 else 5)  # The first letter often stands alone for a while.
    plugin.run(10)
    assert plugin.requests() == ["\tready", sentence]


def test_hidden_texts_wait_until_they_are_shown(plugin):
    widget = plugin.engine.add("Hello")
    widget.shown = False
    plugin.start()
    plugin.run(5)
    assert plugin.requests() == ["\tready"]
    widget.shown = True
    plugin.run(2)
    assert plugin.requests() == ["\tready", "Hello"]


def test_a_widget_on_the_screen_may_belong_to_a_hidden_one(plugin):
    owner = plugin.engine.add("")
    owner.shown = False
    window = plugin.engine.add("Hello")
    plugin.engine.put_into(window, owner)
    plugin.start()
    plugin.run(3)
    assert plugin.requests() == ["\tready"]
    window.in_viewport = True
    plugin.run(3)
    assert plugin.requests() == ["\tready", "Hello"]


def test_numbers_and_single_letters_are_not_sent(plugin):
    for text in ("", "12:30", "E", "100%", "word " * 201):
        plugin.engine.add(text)
    plugin.engine.add("攻")
    plugin.start()
    plugin.run(10)
    assert plugin.requests() == ["\tready", "攻"]


def test_a_changed_number_needs_no_new_answer(plugin):
    score, hits = plugin.engine.add("Score: 10 / 30"), plugin.engine.add("Deal 3 damage 3 times")
    gain = plugin.engine.add("Gain 3 gold")
    plugin.start()
    plugin.run(3)
    plugin.answer("Score: 10 / 30\t점수: 10 / 30\n")
    plugin.answer("Deal 3 damage 3 times\t3번 3 피해\nGain 3 gold\t골드 3을 얻음\n")
    plugin.run()
    plugin.engine.write(score, "Score: 25 / 40")
    plugin.engine.write(hits, "Deal 4 damage 2 times")  # The order of equal numbers is unknown.
    plugin.engine.write(gain, "Gain 5 gold")  # 3을, but 5를.
    plugin.run(3)
    assert plugin.engine.read(score) == "점수: 25 / 40"
    assert plugin.requests()[4:] == ["Deal 4 damage 2 times", "Gain 5 gold"]


def test_what_kept_its_original_is_asked_again_in_the_next_game(plugin):
    plugin.answer("Hello\tHello\n")
    plugin.engine.add("Hello")
    plugin.start()
    plugin.run(3)
    assert plugin.requests() == ["\tready", "Hello"]
    plugin.answer("Hello\tHello\n")
    plugin.run(3)
    assert plugin.requests() == ["\tready", "Hello"]


def test_a_font_without_the_letters_gets_them_once_the_text_is_seen(plugin):
    widget = plugin.engine.add("Hello")
    widget.shown = False
    fallback = plugin.engine.give_font(widget)
    plugin.answer("Hello\t안녕\n")
    plugin.start()
    plugin.run(3)
    assert plugin.engine.read(widget) == "안녕"
    assert fallback.FontFilename == "old.ttf"
    widget.shown = True
    plugin.run(3)
    assert fallback.FontFilename == "C:/font.ttf"
    assert plugin.engine.read(widget) == "안녕"


def test_text_that_the_game_computes_is_left_alone(plugin):
    widget = plugin.engine.add("Time")
    plugin.engine.bind(widget)
    plugin.answer("Time\t시간\n")
    plugin.start()
    plugin.run(3)
    assert widget.writes == 0


def test_different_texts_in_a_row_are_all_shown(plugin):
    widget = plugin.engine.add("a0")
    plugin.answer("".join(f"text {c}\t글 {c}\n" for c in "abcdefghij"))
    plugin.start()
    for letter in "abcdefghij":
        plugin.engine.write(widget, f"text {letter}")
        plugin.run()
        assert plugin.engine.read(widget) == f"글 {letter}"


def test_gives_up_on_a_text_that_the_game_keeps_writing(plugin):
    widget = plugin.engine.add("Hello")
    plugin.answer("Hello\t안녕\n")
    plugin.start()
    for _ in range(100):
        plugin.run()
        plugin.engine.write(widget, "Hello")
    assert widget.writes < 10


def test_thousands_of_widgets_take_turns(plugin):
    widgets = [plugin.engine.add(f"{'ab'[i % 2]} text") for i in range(2000)]
    late = plugin.engine.add("late")
    plugin.answer("a text\t가\nb text\t나\n")
    plugin.start()
    runs = 0
    while plugin.engine.read(late) == "late" and runs < 200:
        plugin.run()
        runs += 1
        if "late" in plugin.requests():
            plugin.answer("late\t늦음\n")
    assert 5 < runs < 200
    assert plugin.engine.read(widgets[1999]) == "나"


def test_a_widget_that_is_gone_is_no_problem(plugin):
    widget = plugin.engine.add("Hello")
    other = plugin.engine.add("Other")
    plugin.start()
    plugin.run(2)
    widget.alive = False
    plugin.answer("Hello\t안녕\nOther\t다른 것\n")
    plugin.run(3)
    assert plugin.engine.read(widget) == "Hello"
    assert plugin.engine.read(other) == "다른 것"


def test_an_engine_with_another_order_of_functions_is_reported(plugin):
    plugin.engine.add("Hello")
    plugin.engine.calls_work = False
    plugin.start()
    plugin.run()
    assert plugin.requests() == ["\tunsupported"]
    assert plugin.engine.cancelled

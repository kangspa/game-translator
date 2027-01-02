import io
import json

import pytest

from game_translator import translator
from game_translator.glossary import Glossary, LearnedTerms
from game_translator.official_text import OfficialText
from game_translator.translator import LlamaServer, PlamoPrompts, Translator


class FakeModel:
    def __init__(self, *answers: str) -> None:
        self.answers = list(answers)
        self.prompts: list[str] = []

    def __call__(self, system: str, user: str) -> str:
        self.prompts.append(user)
        return self.answers.pop(0)


GLOSSARY = Glossary({"Block": "방어도"})


def test_uses_glossary_and_caches():
    model = FakeModel("방어도를 {n} 얻습니다.")
    translator = Translator(model, GLOSSARY)
    assert translator.translate("Gain {n} Block.") == "방어도를 {n} 얻습니다."
    assert translator.translate("Gain {n} Block.") == "방어도를 {n} 얻습니다."
    assert len(model.prompts) == 1
    assert "Block = 방어도" in model.prompts[0]


def test_term_alone_needs_no_model():
    assert Translator(FakeModel(), GLOSSARY).translate("Block") == "방어도"


def test_retries_once_when_a_term_is_wrong():
    model = FakeModel("벽돌을 얻습니다.", "방어도를 얻습니다.")
    assert Translator(model, GLOSSARY).translate("Gain Block.") == "방어도를 얻습니다."
    assert model.prompts[1].endswith("Text:\nGain Block.")


def test_names_inside_placeholders_are_not_terms():
    model = FakeModel("{Block:diff()} 획득")
    assert Translator(model, GLOSSARY).translate("Gain {Block:diff()}") == "{Block:diff()} 획득"


@pytest.mark.parametrize("bad", ["벽돌", "방어도", "", "[b]방어도[/b]"])
def test_keeps_original_when_result_stays_broken(bad):
    text = "[b]Block[/b] {n}"
    assert Translator(FakeModel(bad, bad, bad), GLOSSARY).translate(text) == text


@pytest.mark.parametrize(
    "text", ["12/30", "{n}", "<b></b>", "...", "이미 한국어 Lv", "{Up:show:강화|기본}", "{A:3|2}"]
)
def test_skips_text_with_nothing_to_translate(text):
    assert Translator(FakeModel(), GLOSSARY).translate(text) == text


def test_rejects_unknown_target():
    with pytest.raises(ValueError):
        Translator(FakeModel(), GLOSSARY, target="xx")


def test_translates_what_is_left_around_korean_words():
    model = FakeModel("힘을 {#0} 얻습니다")
    assert Translator(model, GLOSSARY).translate("获得5点힘") == "힘을 5 얻습니다"


@pytest.mark.parametrize(
    "kept", ["{A:{B}}", "{Energy:energyIcons()}", "[img]res://a b.png[/img]", "{Up:show:3|2}"]
)
def test_keeps_nested_placeholders_and_images_whole(kept):
    text = f"Gain {kept} now"
    assert Translator(FakeModel(f"{kept} 획득"), GLOSSARY).translate(text) == f"{kept} 획득"
    broken = f"{kept[:-1]} 획득"
    assert Translator(FakeModel(broken, broken), GLOSSARY).translate(text) == text


def test_keeps_line_breaks_around_the_text():
    assert Translator(FakeModel("안녕"), GLOSSARY).translate("\nHello\n") == "\n안녕\n"


def test_words_inside_a_condition_are_translated_with_their_sentence():
    model = FakeModel("{D} 피해를 두 번 줍니다.", "{D} 피해를 한 번 줍니다.")
    text = "Deal {D} damage {Up:show:twice|once}."
    # Only the changed words are inside, as the game colours that part.
    assert Translator(model, GLOSSARY).translate(text) == "{D} 피해를 {Up:show:두|한} 번 줍니다."
    assert [prompt.split("Text:\n")[1] for prompt in model.prompts] == [
        "Deal {D} damage twice.",
        "Deal {D} damage once.",
    ]
    assert "keep its wording:\n{D} 피해를 두 번 줍니다." in model.prompts[1]


def test_condition_with_one_choice_adds_words_or_nothing():
    model = FakeModel("힘 획득.\n카드 뽑기.", "힘 획득.")
    text = "You gain power.{Up:show:\nDraw a card.}"
    assert Translator(model, GLOSSARY).translate(text) == "힘 획득.{Up:show:\n카드 뽑기.|}"


def test_condition_keeps_coloured_parts_whole():
    model = FakeModel("[gold]힘 2[/gold] 획득", "[gold]힘 1[/gold] 획득")
    text = "[gold]{Up:show:double|single} power[/gold] gain"
    result = "{Up:show:[gold]힘 2[/gold]|[gold]힘 1[/gold]} 획득"
    assert Translator(model, GLOSSARY).translate(text) == result


def test_colon_in_a_condition_is_not_read_as_a_formatter_name():
    model = FakeModel("전투: {D} 피해", "{D} 피해")
    text = "{InCombat:Fight, {D}|{D}} damage"
    assert Translator(model, GLOSSARY).translate(text) == r"{InCombat:전투\: |}{D} 피해"


def test_placeholders_with_the_same_condition_change_together():
    model = FakeModel("네 턴에 네가 뽑는다.", "{Name}의 턴에 {Name}이 뽑는다.")
    text = "On {Me:your|{Name}'s} turn {Me:you draw|{Name} draws}."
    result = "{Me:네 턴에 네가|{Name}의 턴에 {Name}이} 뽑는다."
    assert Translator(model, GLOSSARY).translate(text) == result


def test_condition_keeps_its_test_and_its_own_value():
    model = FakeModel("상점 {Shops}곳, 끝", "끝")
    text = "{Shops:cond:>0?{} shops, |}end"
    assert Translator(model, GLOSSARY).translate(text) == "{Shops:cond:>0?상점 {Shops}곳, |}끝"


def test_plural_forms_are_dropped_for_korean():
    model = FakeModel("카드를 {Cards} 뽑습니다.")
    text = "Draw {Cards} {Cards:plural:card|cards}."
    assert Translator(model, GLOSSARY).translate(text) == "카드를 {Cards} 뽑습니다."


def test_keeps_original_when_one_choice_stays_broken():
    text = "Deal {D} damage {Up:show:twice|once}."
    model = FakeModel("{D} 피해를 두 번 줍니다.", "피해", "피해")
    assert Translator(model, GLOSSARY).translate(text) == text


def test_words_in_brackets_are_text_but_tags_are_not():
    model = FakeModel(
        "[설정]에서 변경",
        "[전사 플레이!] 켜기",
        "[font size=9]안녕[/font]",
        "[font size=9]안녕[/font]",
    )
    translator = Translator(model, GLOSSARY)
    assert translator.translate("Change in [Settings]") == "[설정]에서 변경"
    assert translator.translate("Enable [Play Warrior!]") == "[전사 플레이!] 켜기"
    text = "[font size=9][PLAYER] hi[/font]"
    assert translator.translate(text) == text


@pytest.mark.parametrize("text", ["Press [Enter]", "Take the <Gold>sword</>"])
def test_names_of_keys_and_closing_tags_of_unreal_must_stay(text):
    answer = FakeModel(*["[엔터]를 누르기 <Gold>검"] * 9)
    assert Translator(answer, GLOSSARY).translate(text) == text


def test_long_text_that_loses_a_line_break_is_translated_line_by_line():
    model = FakeModel("한 줄 두 줄", "한 줄", "두 줄")
    assert Translator(model, GLOSSARY).translate("One line\n\nTwo lines") == "한 줄\n\n두 줄"
    assert len(model.prompts) == 3


def test_a_line_that_stays_broken_does_not_hide_the_others():
    model = FakeModel(*["벽돌\n두 줄"] * 3, *["벽돌"] * 3, "두 줄")
    assert Translator(model, GLOSSARY).translate("Gain Block\nTwo lines") == "Gain Block\n두 줄"


def test_a_term_inside_a_product_name_may_stay():
    spire = Glossary({"Spire": "첨탑"})
    no_term = "Slay the Spire ="
    model = FakeModel(no_term, "Slay the Spire {#0}용 모드", "Spire를 오릅니다")
    translator = Translator(model, spire)
    assert translator.translate("Mod for Slay the Spire 2") == "Slay the Spire 2용 모드"
    assert translator.translate("Climb the Spire") == "첨탑을 오릅니다"


def test_leftover_chinese_is_retried_once_then_shown():
    model = FakeModel("대혼돈 / 海克斯大乱斗", "대혼돈 / 마법공학 대난투", "猹의 모드", "猹의 모드")
    translator = Translator(model, GLOSSARY)
    assert translator.translate("Mayhem / 海克斯大乱斗") == "대혼돈 / 마법공학 대난투"
    assert "海克斯大乱斗" in model.prompts[1]
    assert translator.translate("猹的模组") == "猹의 모드"


def test_chinese_characters_that_explain_a_korean_word_are_fine():
    assert Translator(FakeModel("왕명(王命)"), GLOSSARY).translate("王命") == "왕명(王命)"


def test_learned_term_is_asked_once_and_used_in_other_lines_and_runs(tmp_path):
    path = tmp_path / "terms.json"
    model = FakeModel("Ballwark = 방벽", "방벽을 얻습니다", "방벽을 잃습니다")
    translator = Translator(model, GLOSSARY, learned=LearnedTerms(GLOSSARY, path))
    translator.translate("gain <i>x</i> <style=shield>Ballwark</style> now")
    assert translator.translate("Ballwark") == "방벽"

    model = FakeModel("방벽은 HP를 지킵니다")
    translator = Translator(model, GLOSSARY, learned=LearnedTerms(GLOSSARY, path))
    assert translator.translate("How your Ballwark protects HP") == "방벽은 HP를 지킵니다"
    assert "Ballwark = 방벽" in model.prompts[0]


def test_plamo_gets_only_settings_and_reference_text():
    class Model(FakeModel):
        def __call__(self, system: str, user: str) -> str:
            systems.append(system)
            return super().__call__(system, user)

    systems: list[str] = []
    model = Model("방벽", "벽돌로 방벽을 얻습니다", "방어도로 방벽을 얻습니다")
    learned = LearnedTerms(GLOSSARY)
    translator = Translator(model, GLOSSARY, learned=learned, prompts=PlamoPrompts())
    text = "Gain [gold]Ballwark[/gold] with Block."
    assert translator.translate(text) == "방어도로 [gold]방벽[/gold]을 얻습니다"
    assert learned.find(text)[0] == {"Ballwark": "방벽"}
    assert model.prompts == ["Ballwark", text, text]
    # The chat template of the model refuses any other line before the ---.
    settings = [system.partition("\n---\n")[0].split("\n") for system in systems]
    assert settings[0] == ["[plamo-translate]", "target_lang=ko"]
    assert text in systems[0]
    terms = ["glossary=Block => 방어도", "glossary=Ballwark => 방벽"]
    assert sorted(settings[1][2:]) == sorted(settings[2][2:]) == sorted(terms)
    assert systems[1] != systems[2]


def test_ignored_term_is_written_into_the_text():
    model = FakeModel("그래너리 블록", "그래너리 블록", "곡물창고 방어도")
    assert Translator(model, GLOSSARY).translate("Granary Block") == "곡물창고 방어도"
    assert model.prompts[2].endswith("Text:\nGranary 방어도")

    written = translator._write_terms("{Block:diff()} Blocks Block", {"Block": "방어도"})
    assert written == "{Block:diff()} Blocks 방어도"
    assert translator._write_terms("編集中 集中", {"集中": "밀집"}) == "編集中 밀집"


def test_copy_of_a_line_with_written_terms_is_no_translation():
    model = FakeModel("오염된 벽", "오염된 벽", "Tainted 방어도")
    assert Translator(model, GLOSSARY).translate("Tainted Block") == "Tainted Block"
    glossary = Glossary({"Block": "방어도", "Star": "별"})
    model = FakeModel("벽의 샛별", "벽", "방어도 별")  # Nothing is left to translate here.
    assert Translator(model, glossary).translate("Block Star") == "방어도 별"


@pytest.mark.parametrize("text", ["Rest easy.", "Lend a hand.", "Focus on the sound", "編集中です"])
def test_ordinary_word_is_not_written_as_a_term(text):
    glossary = Glossary({"Rest": "휴식", "hand": "손패", "Focus": "밀집", "集中": "밀집"})
    model = FakeModel("다른 말", "다른 말")
    answer = Translator(model, glossary).translate(text)
    assert answer == (text if glossary.find(text) else "다른 말")


@pytest.mark.parametrize(
    "answer",
    [
        "{Block:diff()} [금]방어도[/금]를 얻습니다. {Now}",
        "{방어도:diff()} [골드]방어도[/gold]를 얻습니다. {지금}",
        "{[gold]방어도[/gold]:diff()} [gold]방어도[/gold]를 얻습니다. {Now}",
    ],
)
def test_puts_back_translated_names_of_tags_and_placeholders(answer):
    text = "Gain {Block:diff()} [gold]Block[/gold]. {Now}"
    expected = "{Block:diff()} [gold]방어도[/gold]를 얻습니다. {Now}"
    assert Translator(FakeModel(answer), GLOSSARY).translate(text) == expected


def test_does_not_guess_which_placeholder_was_translated():
    text, answer = "{Now}, {Goal}", "{목표}, {지금}"
    assert translator._restore_markup(text, answer) == answer
    # Words in brackets are no tags, also when a tag is missing.
    text = "[Settings] [b]x[/b]"
    for answer in "[설정] [b]x[/b]", "[설정] x[/b]":
        assert translator._restore_markup(text, answer) == answer


def test_line_without_a_learned_term_is_retried_once_then_shown():
    learned = LearnedTerms(GLOSSARY)
    learned.add({"Orb": "구슬"})
    model = FakeModel("오브 강화", "구체 강화")
    assert Translator(model, GLOSSARY, learned=learned).translate("Upgrade an Orb") == "구체 강화"
    assert len(model.prompts) == 2
    model = FakeModel("방어도 오브", "방어도 구체")
    assert Translator(model, GLOSSARY, learned=learned).translate("Block Orb") == "방어도 구체"
    assert len(model.prompts) == 2


def test_puts_back_the_colour_of_a_term():
    model = FakeModel("방어도를 {#0} 얻고 카드를 뽑습니다.")
    text = "[gold]5 Block[/gold] and draw a card."
    result = "[gold]방어도[/gold]를 5 얻고 카드를 뽑습니다."
    assert Translator(model, GLOSSARY).translate(text) == result


def test_removes_a_colour_the_model_added():
    model = FakeModel("[gold]방어도[/gold] 획득. [gold]방어도[/gold]는 막습니다.")
    text = "Gain [gold]Block[/gold]. Block stops damage."
    assert Translator(model, GLOSSARY).translate(text) == (
        "[gold]방어도[/gold] 획득. 방어도는 막습니다."
    )


def test_translates_a_term_the_model_left_alone():
    model = FakeModel("{Block:diff()} [gold]Block[/gold]을 얻습니다.")
    text = "Gain {Block:diff()} [gold]Block[/gold]."
    assert Translator(model, GLOSSARY).translate(text) == (
        "{Block:diff()} [gold]방어도[/gold]를 얻습니다."
    )


def test_official_term_wins_over_a_learned_one():
    learned = LearnedTerms(Glossary({}))
    learned.add({"Block": "블록"})
    model = FakeModel("방어도 획득")
    assert Translator(model, GLOSSARY, learned=learned).translate("Gain Block") == "방어도 획득"
    assert "블록" not in model.prompts[0]


def test_term_follows_the_official_text_of_its_label():
    model = FakeModel("[gold]무리[/gold]: 카드를 뽑습니다.")
    translator = Translator(model, GLOSSARY, official=OfficialText({"Group": "무리"}))
    assert translator.translate("Group") == "무리"
    assert translator.translate("[gold]Group[/gold]: draw a card.").startswith("[gold]무리")
    assert "Group = 무리" in model.prompts[0]


def test_official_speech_is_not_used_as_a_term():
    model = FakeModel("생명", "[gold]생명[/gold] 획득")
    official = OfficialText({"Life": "네 목숨도 앗아갔지"})
    translator = Translator(model, GLOSSARY, official=official)
    assert translator.translate("Gain [gold]Life[/gold]") == "[gold]생명[/gold] 획득"
    assert "Life = 생명" in model.prompts[1]


def test_word_of_two_labels_becomes_a_term_translated_as_in_the_first():
    model = FakeModel("크루시볼 해금", "크루시볼", "크루시볼 레벨 설정")
    translator = Translator(model, GLOSSARY)
    translator.translate("Unlock Cruciball")
    assert translator.translate("Set Cruciball Level") == "크루시볼 레벨 설정"
    assert "Unlock Cruciball\n-> 크루시볼 해금" in model.prompts[1]
    assert "Cruciball = 크루시볼" in model.prompts[2]


def test_button_does_not_change_an_ordinary_sentence():
    model = FakeModel("계속하기", "다음 층으로 갑니다.")
    translator = Translator(model, GLOSSARY)
    translator.translate("Continue")
    assert translator.translate("Continue to the next floor.") == "다음 층으로 갑니다."
    assert model.prompts[1] == "Text:\nContinue to the next floor."


def test_cached_line_with_another_word_is_translated_again_once(tmp_path):
    cache, terms = tmp_path / "ko.json", tmp_path / "ko.terms.json"
    Translator(FakeModel("오브 불러오기"), GLOSSARY, cache_path=cache).translate("Loading an Orb")

    model = FakeModel("Orb = 구슬", "구슬을 얻습니다", "구체 불러오기", "구체 불러오기")
    learned = LearnedTerms(GLOSSARY, terms)
    translator = Translator(model, GLOSSARY, cache_path=cache, learned=learned)
    translator.translate("You gain an Orb every turn")
    assert translator.translate("Loading an Orb") == "구체 불러오기"

    # The model insists on its word, so the next run keeps the line.
    learned = LearnedTerms(GLOSSARY, terms)
    translator = Translator(FakeModel(), GLOSSARY, cache_path=cache, learned=learned)
    assert translator.translate("Loading an Orb") == "구체 불러오기"


@pytest.mark.parametrize("written", ["{0}", "{ #0}", "{ #0 }"])
def test_repairs_the_spelling_of_a_number(written):
    model = FakeModel(f"{written} 피해를 줍니다.")
    assert Translator(model, GLOSSARY).translate("Deal 5 damage.") == "5 피해를 줍니다."


def test_repairs_line_breaks_that_are_written_as_a_code():
    model = FakeModel("하나\n둘\n셋")
    assert Translator(model, GLOSSARY).translate("One\\nTwo\nThree") == "하나\\n둘\n셋"


def test_numbers_share_one_translation():
    model = FakeModel("{#0} 피해를 {#1}번 줍니다.")
    translator = Translator(model, GLOSSARY)
    assert translator.translate("Deal <b>5</b> damage 2 times.") == "<b>5</b> 피해를 2번 줍니다."
    assert translator.translate("Deal <b>12</b> damage 3 times.") == "<b>12</b> 피해를 3번 줍니다."


@pytest.mark.parametrize(
    ("number", "expected"),
    [("3", "3으로"), ("7", "7로"), ("10", "10으로"), ("2", "2로"), ("[b]6[/b]", "[b]6[/b]으로")],
)
def test_particle_after_a_number_fits_it(number, expected):
    model = FakeModel("비용을 {#0}로 바꿉니다.")
    assert (
        Translator(model, GLOSSARY).translate(f"Set cost to {number}.")
        == f"비용을 {expected} 바꿉니다."
    )


@pytest.mark.parametrize("answer", ["{#0}가지 이상", "{#0}을(를) 획득", "제{#0}과"])
def test_a_word_after_a_number_is_not_taken_for_a_particle(answer):
    result = Translator(FakeModel(answer), GLOSSARY).translate("Over 4")
    assert result == answer.replace("{#0}", "4")


def test_number_of_a_later_line_is_repaired_too():
    model = FakeModel("{0} 피해 회복 {1}", "{0} 피해", "회복 {1}")
    translator = Translator(model, GLOSSARY)
    assert translator.translate("Deal 5 damage\nheal 7") == "5 피해\n회복 7"


@pytest.mark.parametrize("reason", ["stop", "length"])
def test_an_answer_that_was_cut_off_is_not_used(monkeypatch, reason):
    answer = {"choices": [{"finish_reason": reason, "message": {"content": "옛날 어느 "}}]}
    monkeypatch.setattr(
        translator, "open_local", lambda *_, **__: io.BytesIO(json.dumps(answer).encode())
    )
    assert LlamaServer("http://x")("", "") == ("옛날 어느" if reason == "stop" else "")


def test_english_text_stays_when_english_is_wanted():
    model = FakeModel("Gain 格挡.", "Gain Block.")
    into_english = Translator(model, Glossary({}), "en")
    assert into_english.translate("Press any key.") == "Press any key."
    assert into_english.translate("获得格挡") == "Gain Block."
    model.answers = ["Press E to open"]
    assert into_english.translate("Нажмите E, чтобы открыть") == "Press E to open"


def test_copied_short_sentence_is_retried():
    model = FakeModel("Open the door.", "문을 여세요.")
    assert Translator(model, GLOSSARY).translate("Open the door.") == "문을 여세요."


def test_copied_sentence_is_retried_but_a_web_address_is_not():
    link = "https://example.com/some/page"
    text = f"新皮肤\nReplaces the old model with a new one.\n{link}"
    model = FakeModel(
        f"새 스킨\nReplaces the old model with a new one.\n{link}",
        f"새 스킨\n옛 모델을 새 모델로 바꿉니다.\n{link}",
    )
    result = Translator(model, GLOSSARY).translate(text)
    assert result == f"새 스킨\n옛 모델을 새 모델로 바꿉니다.\n{link}"
    assert link not in model.prompts[1].partition("Avoid this mistake")[2].partition("Text:")[0]


def test_damaged_files_of_an_earlier_run_are_ignored(tmp_path):
    lines, terms = tmp_path / "ko.json", tmp_path / "ko.terms.json"
    for path in (lines, terms):
        path.write_bytes(bytes(40))
    learned = LearnedTerms(GLOSSARY, terms)
    translator = Translator(FakeModel("안녕"), GLOSSARY, cache_path=lines, learned=learned)
    assert translator.translate("hello there") == "안녕"


def test_cache_survives_a_restart_and_follows_glossary_edits(tmp_path):
    path = tmp_path / "game/cache.json"
    first = FakeModel("벽 획득", "안녕")
    translator = Translator(first, Glossary({}), cache_path=path)
    translator.translate("Gain Block")
    translator.translate("Hello")

    second = FakeModel("방어도 획득")
    translator = Translator(second, GLOSSARY, cache_path=path)
    assert translator.translate("Hello") == "안녕"
    assert translator.translate("Gain Block") == "방어도 획득"

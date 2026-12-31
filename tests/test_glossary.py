import json

import pytest

from game_translator.glossary import (
    Glossary,
    LearnedTerms,
    marked_terms,
    official_terms,
    possible_terms,
)


def test_finds_terms_but_not_ordinary_words():
    glossary = Glossary({"Block": "방어도", "Plating": "판금"})
    assert glossary.find("Gain 5 Block.") == {"Block": "방어도"}
    assert glossary.find("BLOCK") == {"BLOCK": "방어도"}
    assert glossary.find("They block the door. Blocked!") == {}


def test_longest_term_wins():
    glossary = Glossary({"Armor": "방어구", "Plated Armor": "판금"})
    assert glossary.find("Plated Armor") == {"Plated Armor": "판금"}


def test_finds_cjk_terms_inside_a_sentence():
    assert Glossary({"格挡": "방어도"}).find("获得5点格挡。") == {"格挡": "방어도"}


def test_katakana_words_are_not_split():
    glossary = Glossary({"ワー": "와"})
    assert glossary.find("パワーを得る") == {}
    assert glossary.find("ワーを使う") == {"ワー": "와"}


def test_names_inside_markup_are_not_terms():
    text = "{Block:diff()} {A:{Block}} [img]res://Block.png[/img] <style=Block>x</style>"
    assert Glossary({"Block": "방어도"}).find(text) == {}


def test_empty_glossary():
    assert Glossary({}).find("Block") == {}


def test_load_rejects_wrong_shape(tmp_path):
    path = tmp_path / "terms.json"
    path.write_text('["Block"]', encoding="utf-8")
    with pytest.raises(ValueError):
        Glossary.load(path)


def test_official_terms_are_short_texts_used_the_same_way_in_longer_lines():
    official = {
        "Block": "방어도",
        "Gain {n} Block.": "방어도를 {n} 얻습니다.",
        "Lose all Block.": "방어도를 모두 잃습니다.",
        "Double your Block.": "방어도가 2배가 됩니다.",
        "They block the door.": "그들이 문을 막습니다.",
        # Translated differently each time, so not a term.
        "Play": "시작",
        "Then Play a card.": "그리고 카드를 냅니다.",
        "You may Play it.": "사용할 수 있습니다.",
        "When you Play this": "사용할 때",
        # Capitals at the start of a sentence are not evidence.
        "Choose": "선택",
        "Choose a card.": "카드를 선택합니다.",
        "Choose a relic.": "유물을 선택합니다.",
        "Choose a potion.": "포션을 선택합니다.",
    }
    assert official_terms(official) == {"Block": "방어도"}


def test_official_terms_see_past_a_label_with_another_meaning():
    # "格挡" alone is the message "Blocked" here; the coloured word is the term.
    official = {"格挡": "방어됨"} | {
        f"{verb}{{n}}点[gold]格挡[/gold]。": f"[gold]방어도[/gold] {{n}} {target}"
        for verb, target in {"获得": "획득", "失去": "감소", "增加": "증가"}.items()
    }
    assert official_terms(official) == {"格挡": "방어도"}


def test_official_text_decides_whether_a_lowercase_word_is_a_term():
    official = {
        "Orbs": "구슬",
        "Remove an orb.": "구슬을 제거합니다.",
        "this orb pierces": "이 구슬은 관통합니다",
        "adds 2 orbs": "구슬 2개를 추가합니다",
        "each orb": "구슬마다",
        "your next orb": "다음 구슬",
        "another orb": "다른 구슬",
        "no orb": "구슬 없음",
        # Few lines, and one of them shows the ordinary verb.
        "Act": "막",
        "the next act": "다음 막",
        "in this act": "이번 막에서",
        "every act": "막마다",
        "It can't act on its turn.": "자기 턴에 행동할 수 없습니다.",
        # More lines, but still not nearly all.
        "Mine": "광산",
        "That gold is mine!": "그 금은 내 거야!",
    } | {
        f"{verb} the mine": f"광산 {verb}"
        for verb in ("enter", "leave", "find", "see", "map", "rob")
    }
    terms = official_terms(official)
    assert terms["orb"] == "구슬"
    assert "act" not in terms
    assert "mine" not in terms


def test_coloured_words_are_official_terms_only_if_the_colour_marks_a_name():
    official = {
        # Coloured as part of an amount, not as a name.
        "失去[red]{n}点最大生命值[/red]。": "[red]최대 체력을 {n}[/red] 잃습니다.",
        "获得{n}点最大生命值。": "최대 체력을 {n} 얻습니다.",
        "只有1点最大生命值": "최대 체력을 1로",
        "回复3点最大生命值": "최대 체력을 3 회복",
        "每点最大生命值": "최대 체력을 1마다",
        # Two texts of one colour do not show which translates which.
        "[gold]拔出[/gold][gold]箭[/gold]时": "[gold]화살[/gold]을 [gold]회수[/gold]할 때",
        "每次[gold]拔出[/gold][gold]箭[/gold]": "[gold]화살[/gold] [gold]회수[/gold]마다",
        "会[gold]拔出[/gold][gold]箭[/gold]": "[gold]화살[/gold]이 [gold]회수[/gold]됩니다",
        "再[gold]拔出[/gold][gold]箭[/gold]": "다시 [gold]화살[/gold]을 [gold]회수[/gold]",
        # Only the verb, not the name, fits most lines.
        "Impale": "꿰뚫기",
        "Whenever you [gold]Impale[/gold] it": "[gold]꿰뚫을[/gold] 때마다",
        "Each time you [gold]Impale[/gold] it": "매번 [gold]꿰뚫을[/gold] 때",
        "If you [gold]Impale[/gold] it": "[gold]꿰뚫을[/gold] 경우",
        "turn it into [gold]Impale[/gold]": "[gold]꿰뚫기[/gold]로 변화",
        "You [gold]Impale[/gold] an enemy": "적을 [gold]꿰뚫을[/gold] 것",
    }
    assert official_terms(official) == {}


@pytest.mark.parametrize(
    ("text", "terms"),
    [
        ("gain <style=shield>{#0} Ballwark</style> now", ["Ballwark"]),
        ("给予2层[color=#56B6C2]信息坍缩[/color]。", ["信息坍缩"]),
        ("使用【灵力】时", ["灵力"]),
        ("「おはよう」", []),
        ("When you gain Max HP, lose it.", ["Max HP"]),
        ("Defeat the Slime King when you can.", ["Slime King"]),
        ("Continue to the next floor.", []),
        ("[jitter]no![/jitter] [sine]Come here[/sine] my friend", []),
        ('<sprite name="B"><indent=8%>Attacks all of the enemies</indent>', []),
        ("Remove 1 [gold]Hide and Seek[/gold] from the deck.", ["Hide and Seek"]),
        ("You can select [gold]All[/gold] or [gold]No[/gold] rewards here.", []),
    ],
)
def test_marked_terms(text, terms):
    assert marked_terms(text) == terms


def test_possible_terms_leave_out_the_first_word_and_function_words():
    assert possible_terms("Clear All Cruciball Unlocks") == ["Cruciball", "Unlocks"]
    assert possible_terms("Continue") == []
    assert possible_terms("Start New Game") == ["Game"]
    assert possible_terms("Gain Strength when you are hit.") == ["Strength"]


def test_learned_terms_are_saved_and_yield_to_official_ones(tmp_path):
    path = tmp_path / "game/terms.json"
    LearnedTerms(Glossary({}), path).add({"Orb": "오브", "临时力量": "임시 근력"})
    assert LearnedTerms(Glossary({}), path).find("Upgrade an Orb") == ({"Orb": "오브"}, {})
    later = LearnedTerms(Glossary({"Orb": "구슬", "力量": "힘"}), path)
    assert later.find("Upgrade an Orb 临时力量") == ({}, {})
    assert json.loads(path.read_text(encoding="utf-8"))["Orb"] == "오브"


def test_learned_terms_are_sure_only_where_the_line_marks_them():
    learned = LearnedTerms(Glossary({}))
    learned.add({"Continue": "계속", "Vanish": "소멸"})
    assert learned.find("Continue to the next floor.") == ({}, {})
    assert learned.find("Press Continue to go on.") == ({"Continue": "계속"}, {})
    assert learned.find("They vanish at dawn.") == ({}, {})
    assert learned.find("2 cards vanished this turn.") == ({}, {"vanished": "소멸"})


@pytest.mark.parametrize(
    ("name", "other"),
    [
        ("Wind", "You Win!"),
        ("Notes", "Not Available"),
        ("Runes", "Abandon Run"),
        ("Mines", "Min Players"),
        ("Card", "Cars"),
        ("Car", "Card"),
        ("Seed", "See Details"),
        ("Scar", "Scared"),
        ("Princess", "Two Princes"),
        ("News", "New Game"),
    ],
)
def test_learned_terms_do_not_match_other_words(name, other):
    learned = LearnedTerms(Glossary({}))
    learned.add({name: "x"})
    assert learned.find(other) == ({}, {})


@pytest.mark.parametrize(
    ("name", "form"),
    [("Orb", "Orbs"), ("Orbs", "Orb"), ("Curse", "Cursed"), ("Boxes", "Box"), ("Stun", "Stunned")],
)
def test_learned_terms_match_their_other_forms(name, form):
    learned = LearnedTerms(Glossary({}))
    learned.add({name: "x"})
    assert learned.find(form) == ({form: "x"}, {})

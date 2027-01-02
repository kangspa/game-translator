"""Translate game text with a local model, and refuse results that break the game's text."""

import json
import re
import threading
import urllib.request
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from game_translator.glossary import (
    BRACES,
    MARKUP,
    Glossary,
    LearnedTerms,
    marked_terms,
    plain,
    possible_terms,
    read_saved,
    write_json,
)
from game_translator.model import open_local
from game_translator.official_text import OfficialText

LANGUAGES = {
    "ko": "Korean",
    "en": "English",
    "ja": "Japanese",
    "zh": "Simplified Chinese",
}
OWN_NAMES = {"ko": "한국어", "en": "English", "ja": "日本語", "zh": "简体中文"}

# Only scripts that belong to one language can show that a line is already translated.
# shortcut: into English, other languages in Latin letters stay as they are. When games in one of
# them matter, detect the language.
_OWN_SCRIPT = {
    "ko": re.compile(r"[가-힣]"),
    "ja": re.compile(r"[ぁ-ヿ]"),
    "en": re.compile(r"[A-Za-z]"),
}
# Mods mix official terms into their own text ("获得5点힘"), so this must be gone too.
_FOREIGN_SCRIPT = {
    "ko": re.compile(r"[぀-ヿ㐀-鿿]+"),
    "en": re.compile(r"[^\W\d_A-Za-z\u00c0-\u024f]+"),
    "zh": re.compile(r"[ぁ-ゖァ-ヺ가-힣]+"),  # Not "・", which Chinese has in names too.
}

# {Upgraded:show:two|one}, {Upgraded:show: now}, {Cards:plural:card|cards},
# {Count:cond:>0?some|none}, {InCombat:now|}
_CONDITION = re.compile(r"\{([^{}:|]+):((?:[A-Za-z]+(?:\([^()]*\))?:)?)(.*)\}", re.DOTALL)
_TEST = re.compile(r"(?:[<>=!&/\d.]+\?)?")
# One capital is a symbol, as in "(X={Hits})".
_WORDS = re.compile(r"[^\W\d_]{2}|[^\W\d_A-Z]")

_NUMBER = r"(?<![A-Za-z0-9])\d+(?:[.,]\d+)*(?![A-Za-z0-9])"
# [blue]{Amount}%[/blue] is one value too. The model tends to lose tags around a bare value.
_OPENING, _CLOSING = r"(?:\[[a-z][^\[\]]*\]|<[a-z][^<>]*>)", r"(?:\[/[a-z_]+\]|</[a-z]+>)"
_COLOURED_VALUE = rf"{_OPENING}(?:{BRACES}|[\d.,%+\u00d7-])+{_CLOSING}"
# Also those with a name in another language.
_ANY_MARKUP = re.compile(rf"{BRACES}|\[/?[^\[\]\n]+\]")
_COLOURED_WORDS = re.compile(rf"({_OPENING})([^\[\]<>]+)({_CLOSING})")
_PARTICLES = {
    form: pair
    for pair in (("을", "를"), ("은", "는"), ("이", "가"), ("과", "와"), ("으로", "로"))
    for form in pair
}
_DIGITS = "영일이삼사오육칠팔구"  # How Korean reads the last digit: 10 (십) ends like 영.
_VALUE_OR_MARKUP = re.compile(rf"({_COLOURED_VALUE})|{MARKUP.pattern}|({_NUMBER})")
# Chinese and Japanese have no spaces, so there each character counts as a word.
_TOKEN = re.compile(rf"{MARKUP.pattern}|[^\W぀-ヿ㐀-鿿]+|.", re.DOTALL)

Complete = Callable[[str, str], str]


class LlamaServer:
    """Client for the chat endpoint of a running llama.cpp server."""

    def __init__(self, base_url: str, timeout: float = 30) -> None:
        self._url = f"{base_url.rstrip('/')}/v1/chat/completions"
        self._timeout = timeout

    def __call__(self, system: str, user: str) -> str:
        messages = [{"role": "system", "content": system}] if system else []
        body = {
            "messages": [*messages, {"role": "user", "content": user}],
            "temperature": 0,
            "max_tokens": 1024,  # Enough for the 1000 characters that the Unity plugin sends.
            # Reasoning would add seconds to every line.
            "chat_template_kwargs": {"enable_thinking": False},
        }
        request = urllib.request.Request(
            self._url, json.dumps(body).encode(), {"Content-Type": "application/json"}
        )
        with open_local(request, timeout=self._timeout) as response:
            answer = json.load(response)["choices"][0]
        # Half a text is worse than none.
        return "" if answer["finish_reason"] == "length" else answer["message"]["content"].strip()


class Translator:
    """Translates into one language, remembering every line in cache_path if one is given."""

    def __init__(
        self,
        complete: Complete,
        glossary: Glossary,
        target: str = "ko",
        cache_path: Path | None = None,
        official: OfficialText | None = None,
        learned: LearnedTerms | None = None,
        prompts: "Prompts | None" = None,
    ) -> None:
        if target not in LANGUAGES:
            raise ValueError(f"unsupported target language: {target}")
        self._complete = complete
        self._prompts = prompts or Prompts()
        self._glossary = glossary
        self._official = official or OfficialText({})
        self._learned = learned or LearnedTerms(glossary)
        self._target = target
        self._cache_path = cache_path
        self._cache = _load_cache(cache_path, glossary)
        self._asked: set[str] = set()
        self._first_seen: dict[str, str] = {}
        for line in self._cache:
            for name in possible_terms(line):
                self._first_seen.setdefault(name, line)
        self._lock = threading.Lock()

    def translate(self, text: str, similar: tuple[str, str] | None = None) -> str:
        """Return the translation, or text unchanged when no safe translation was produced.

        The wording follows similar, a line with few other words and its translation, if given.
        """
        condition = _find_condition(text)
        if condition is None and not self._needs_translation(text):
            return text
        if (official := self._official.find(text)) is not None:
            return official
        if condition is not None:
            return self._translate_choices(text, condition, similar)
        # "Deal 5 damage" and "Deal 6 damage" are one line to translate, not two.
        template, values = _take_values(text.strip())
        # One at a time: a game often asks for the same line again before the first answer.
        with self._lock:
            result = self._cache.get(template)
            if result is None:
                result = self._translate_new(template, similar)
                # A failed line is remembered for this session only, so a later run can retry it.
                self._cache[template] = result
                if result != template:
                    self._save_cache()
        for index, value in enumerate(values):
            result = _insert_value(result, index, value)
        # The model drops line breaks around the text.
        return text.replace(text.strip(), result)

    def _needs_translation(self, text: str) -> bool:
        words = MARKUP.sub("", text)
        if not re.search(r"[^\W\d_]", words):
            return False
        own, foreign = _OWN_SCRIPT.get(self._target), _FOREIGN_SCRIPT.get(self._target)
        return not (own and own.search(words)) or bool(foreign and foreign.search(words))

    def _translate_choices(
        self, text: str, condition: "_Condition", similar: tuple[str, str] | None
    ) -> str:
        """Translate the line once per choice: words inside {Upgraded:show:A|B} are parts of the
        sentence around them, and Korean puts them elsewhere."""
        indexes = range(len(condition.choices))
        if condition.head.endswith(":plural:") and self._target != "en":
            indexes = indexes[-1:]  # "cards" also stands for one card in these languages.
        lines = [_choose(text, condition, index) for index in indexes]
        results = []
        for line in lines:
            result = self.translate(line, similar)
            failed = result == line and self._needs_translation(line)
            if failed or "|" in MARKUP.sub("", result):
                return text
            results.append(result)
            similar = line, result
        if results == lines:
            return text
        if len(set(results)) == 1:
            return results[0]
        # Only what differs goes inside: the game colours that part to show what an upgrade changes.
        start, results, end = _split_common(results)
        if condition.head.count(":") == 1:
            # The game would take the words before a colon for the name of a formatter.
            results = [
                re.sub(rf"({BRACES})|:", lambda m: m[1] or r"\:", result) for result in results
            ]
        choices = [
            test + result for (test, _), result in zip(condition.choices, results, strict=True)
        ]
        return f"{start}{{{condition.head}{'|'.join(choices)}}}{end}"

    def _save_cache(self) -> None:
        if self._cache_path is not None:
            done = {text: result for text, result in self._cache.items() if text != result}
            write_json(self._cache_path, done)

    def _translate_new(self, text: str, similar: tuple[str, str] | None) -> str:
        official = self._glossary.find(text)
        self._learn(text)
        learned, probable = self._learned.find(text)
        learned = {
            name: word
            for name, word in learned.items()
            if not any(name in official_name for official_name in official)
        }
        terms = learned | official
        if text in terms:
            return terms[text]
        probable = {name: word for name, word in probable.items() if word not in terms.values()}
        mistake = ""
        accepted = text
        tries = [text, text]
        # The model also leaves out words of the glossary, but it keeps one that is in the text.
        certain = self._glossary.find_certain(text)
        if (written := _write_terms(text, certain)) != text:
            tries.append(written)
        for asked in tries:
            if asked != text and accepted != text:
                break
            result = self._complete(
                *self._prompts.translation(self._target, asked, terms, probable, similar, mistake)
            )
            if "{#" in text and not re.search(r"\{\d+\}", text):
                # The model sometimes writes {0} or { #0 }.
                result = re.sub(r"\{ ?#?(\d+) ?\}", r"{#\1}", result)
            result = _restore_markup(text, _restore_breaks(text, result))
            result = _restore_colours(text, _replace_left_terms(result, terms), terms)
            if asked != text and _is_copied(result, asked, certain):
                break
            problem = _find_problem(text, result, official)
            if problem is None:
                # A learned term is only a guess, so a line without it is still shown.
                accepted = result
                problem = _find_missing(result, learned) or self._find_untranslated(text, result)
                if problem is None:
                    break
            elif result.count("\n") != text.count("\n"):
                break  # A long text loses the same line breaks again; its lines do better alone.
            mistake = problem
        if accepted == text and "\n" in text:
            return "\n".join(
                self._translate_new(line, similar) if self._needs_translation(line) else line
                for line in text.split("\n")
            )
        return accepted

    def _find_untranslated(self, text: str, result: str) -> str | None:
        foreign = _FOREIGN_SCRIPT.get(self._target)
        if foreign is None:
            return None
        # Korean may explain a word with its Chinese characters: 왕명(王命).
        words = re.sub(r"[(\uff08][^()\uff08\uff09]*[)\uff09]", "", MARKUP.sub("", result))
        left = foreign.findall(words)
        copied = [line for line in result.split("\n") if line in text.split("\n")]
        # A copied name or web address is fine, a copied sentence is not.
        left += [line for line in copied if self._needs_translation(line) and _is_sentence(line)]
        return f"these were not translated: {' '.join(left)}" if left else None

    def _learn(self, text: str) -> None:
        """Fix the translation of every new term in text before the line itself is translated."""
        known = self._learned.find(text)[0] | self._glossary.find(text)
        names = [name for name in marked_terms(text) if name not in known]
        examples = [text] if names else []
        for name in possible_terms(text):
            if name in known or name in names:
                continue
            first = self._first_seen.setdefault(name, text)
            if first != text:
                names.append(name)
                examples.append(first)
        names = [name for name in names if name not in self._asked]
        if not names:
            return
        # The label with this word alone keeps its translation.
        labels = {name: self._official_word(name) or self._cache.get(name, name) for name in names}
        words = {name: word for name, word in labels.items() if word != name}
        if unknown := [name for name in names if name not in words]:
            words |= self._ask_terms(unknown, examples)
        self._asked.update(names)
        words = {name: word for name, word in words.items() if self._is_term(name, word)}
        if not words:
            return
        self._learned.add(words)
        # Lines translated before with another word are translated again when they come back. Only
        # now, not on every start: a line may keep another word on purpose.
        new = LearnedTerms(self._glossary)
        new.add(words)
        for line, result in list(self._cache.items()):
            if _find_missing(result, new.find(line)[0]):
                del self._cache[line]
        self._save_cache()

    def _official_word(self, name: str) -> str | None:
        found = self._official.find(name)
        # One word can be a whole line of speech: "Life" is "네 목숨도 앗아갔지" in Slay the Spire 2.
        if found and name.isascii() and len(found.split()) > len(name.split()) + 1:
            return None
        return found

    def _ask_terms(self, names: list[str], examples: list[str]) -> dict[str, str]:
        lines = []
        for line in dict.fromkeys(examples):
            result = self._cache.get(line, line)
            lines.append(line if result == line else f"{line}\n-> {result}")
        glossary = self._glossary.find("\n".join(names))
        answer = self._complete(*self._prompts.terms(self._target, names, lines, glossary))
        answers = [line.rpartition("=") for line in answer.splitlines() if line.strip()]
        if len(answers) != len(names):
            return {}
        # The model sometimes leaves out the word, or writes the translation on both sides.
        return {
            name: word.strip()
            for name, (given, _, word) in zip(names, answers, strict=True)
            if given.strip() in ("", name, word.strip())
        }

    def _is_term(self, name: str, word: str) -> bool:
        foreign = _FOREIGN_SCRIPT.get(self._target)
        return (
            0 < len(word) <= 30
            and word != name
            and not re.search(r"[^\w\s'-]", word)
            and not (foreign and foreign.search(word))
        )


@dataclass(frozen=True)
class _Condition:
    """A {name:formatter:first|second} placeholder with words to translate in it."""

    head: str
    choices: list[tuple[str, str]]  # (test such as ">0?", text)


def _find_condition(text: str) -> _Condition | None:
    found = [c for c in map(_parse_condition, MARKUP.findall(text)) if c is not None]
    # shortcut: with more than 3 conditions their words stay untranslated, as each one doubles the
    # requests. No Slay the Spire 2 mod seen so far has such a line.
    if len({condition.head for condition in found}) > 3:
        return None
    return found[0] if found else None


def _parse_condition(markup: str) -> _Condition | None:
    match = _CONDITION.fullmatch(markup)
    if match is None:
        return None
    name, formatter, body = match.groups()
    # {} is the value of the condition itself; its name still works outside.
    body = re.sub(r"\{(?=[:}])", f"{{{name}", body)
    parts = [""]
    for piece in re.split(rf"({MARKUP.pattern}|\|)", body, flags=re.DOTALL):
        if piece == "|":
            parts.append("")
        else:
            parts[-1] += piece
    if formatter == "show:" and len(parts) == 1:
        parts.append("")
    tests = [_TEST.match(part)[0] if formatter == "cond:" else "" for part in parts]
    choices = [(test, part[len(test) :]) for test, part in zip(tests, parts, strict=True)]
    if len(choices) < 2 or not any(
        _WORDS.search(plain(part)) or _find_condition(part) for _, part in choices
    ):
        return None
    return _Condition(f"{name}:{formatter}", choices)


def _choose(text: str, condition: _Condition, index: int) -> str:
    """Return text as it reads when every placeholder with this condition has the given choice."""

    def replace(markup: re.Match[str]) -> str:
        other = _parse_condition(markup[0])
        if other is None or other.head != condition.head or len(other.choices) <= index:
            return markup[0]
        return other.choices[index][1]

    return MARKUP.sub(replace, text)


def _split_common(texts: list[str]) -> tuple[str, list[str], str]:
    """Split off the words that all texts start with, and those they all end with."""
    pieces = [_split_pieces(text) for text in texts]
    shortest = min(map(len, pieces))
    start = 0
    while start < shortest and len({each[start] for each in pieces}) == 1:
        start += 1
    end = 0
    while end < shortest - start and len({each[-1 - end] for each in pieces}) == 1:
        end += 1
    middles = ["".join(each[start : len(each) - end]) for each in pieces]
    return "".join(pieces[0][:start]), middles, "".join(pieces[0][len(pieces[0]) - end :])


def _split_pieces(text: str) -> list[str]:
    """Split text into words, but keep a coloured part whole, so that no tag loses its other end."""
    pieces, depth = [], 0
    for token in _TOKEN.findall(text):
        if depth:
            pieces[-1] += token
        else:
            pieces.append(token)
        if re.fullmatch(_OPENING, token):
            depth += 1
        elif depth and re.fullmatch(_CLOSING, token):
            depth -= 1
    return pieces


class Prompts:
    """Words the requests for models that follow instructions. Each is a system and a user text."""

    def translation(
        self,
        target: str,
        text: str,
        terms: dict[str, str],
        probable: dict[str, str],
        similar: tuple[str, str] | None,
        mistake: str,
    ) -> tuple[str, str]:
        """Ask for text in target. mistake is what was wrong with the first answer, or empty."""
        notes = _list_terms("Glossary", terms)
        notes += _list_terms("Words used before, where they fit", probable)
        if similar:
            line, result = similar
            notes += f"Similar text:\n{line}\n\nIts translation, keep its wording:\n{result}\n\n"
        if mistake:
            notes += f"Avoid this mistake: {mistake}.\n\n"
        # The text goes last: anything after it tends to be translated too.
        return _system_prompt(LANGUAGES[target]), f"{notes}Text:\n{text}"

    def terms(
        self, target: str, names: list[str], examples: list[str], glossary: dict[str, str]
    ) -> tuple[str, str]:
        """Ask for one line per name: its translation, or "name = translation"."""
        parts = ["Example lines:", *examples, "\nWords:", *names]
        return _terms_prompt(LANGUAGES[target]), _list_terms("Glossary", glossary) + "\n".join(
            parts
        )


class PlamoPrompts(Prompts):
    """The settings and the reference text that PLaMo Translate knows. It takes no instructions."""

    _CONTEXT = "Text of a video game"

    def translation(
        self,
        target: str,
        text: str,
        terms: dict[str, str],
        probable: dict[str, str],
        similar: tuple[str, str] | None,
        mistake: str,
    ) -> tuple[str, str]:
        # The same request again would get the same answer.
        context = f"{self._CONTEXT}. Avoid this mistake: {mistake}." if mistake else self._CONTEXT
        return self._settings(target, probable | terms, context), text

    def terms(
        self, target: str, names: list[str], examples: list[str], glossary: dict[str, str]
    ) -> tuple[str, str]:
        context = "\n".join([f"{self._CONTEXT}:", *examples])
        return self._settings(target, glossary, context), "\n".join(names)

    def _settings(self, target: str, glossary: dict[str, str], context: str) -> str:
        words = [f"glossary={source} => {word}" for source, word in glossary.items()]
        code = "zh-hans" if target == "zh" else target
        return "\n".join(["[plamo-translate]", f"target_lang={code}", *words, "---", context])


def _system_prompt(language: str) -> str:
    return (
        f"You translate video game text into {language}. Output only the translation.\n"
        "- Glossary entries are game terms. Use the given translation exactly.\n"
        "- Copy {placeholders}, <tags>, [tags] and line breaks unchanged.\n"
        "- Keep each speaker's voice: speech level, roughness, accent. "
        f"Render dialect as a natural {language} dialect, not standard speech.\n"
        # Without this, SETTING becomes a scene and OK an answer.
        "- Text of one or two words is usually a menu entry, a button or a label. "
        f"Use the word that {language} games use there.\n"
        "- Game rules and UI text must be short and plain."
    )


def _terms_prompt(language: str) -> str:
    return (
        "You choose the words for terms of a video game. "
        f"For each word listed, answer one line: word = {language} noun.\n"
        f"- The {language} must fit the example lines. "
        "If an example has a translation, take the word used there.\n"
        "- No particles, no notes.\n"
        "- Transliterate invented names."
    )


def _list_terms(title: str, terms: dict[str, str]) -> str:
    listed = "\n".join(f"{source} = {target}" for source, target in terms.items())
    return f"{title}:\n{listed}\n\n" if terms else ""


def _restore_breaks(text: str, result: str) -> str:
    """Write line breaks as text does. The model turns a written \\n into a real line break."""
    breaks, found = (re.findall(r"\\n|\n", each) for each in (text, result))
    if len(breaks) != len(found):
        return result
    order = iter(breaks)
    return re.sub(r"\\n|\n", lambda _: next(order), result)


def _restore_markup(text: str, result: str) -> str:
    """Put back the names of tags and placeholders that the model translated: [금], {방어도:diff()}."""
    lost = Counter(MARKUP.findall(text)) - Counter(MARKUP.findall(result))
    shapes, found = (
        Counter(map(_markup_shape, _ANY_MARKUP.findall(each))) for each in (text, result)
    )
    changed = Counter(
        _markup_shape(markup) for markup in _ANY_MARKUP.findall(result) if markup not in text
    )
    names = {}
    for shape, count in changed.items():
        candidates = [m for m in lost if re.match(r"\{|\[(?!img)", m) and _markup_shape(m) == shape]
        # With two names to choose from, a wrong value could be shown. When one is gone, the other
        # can be a word in brackets.
        if len(candidates) == 1 and lost[candidates[0]] == count and shapes[shape] == found[shape]:
            names[shape] = candidates[0]
    return _ANY_MARKUP.sub(
        lambda m: m[0] if m[0] in text else names.get(_markup_shape(m[0]), m[0]), result
    )


def _markup_shape(markup: str) -> str:
    """Return what the model keeps of a tag or a placeholder when it translates the name."""
    if markup.startswith("["):
        return markup[:2] if markup[1] == "/" else "["
    _, colon, rest = markup.partition(":")
    return "{" + colon + rest


def _write_terms(text: str, terms: dict[str, str]) -> str:
    """Write the translation of each term into text, but not inside its markup or longer words."""
    if not terms:
        return text
    names = "|".join(re.escape(name) for name in sorted(terms, key=len, reverse=True))
    return re.sub(
        rf"{MARKUP.pattern}|(?<!\w)(?P<name>{names})(?!\w)",
        lambda m: terms[m["name"]] if m["name"] else m[0],
        text,
        flags=re.DOTALL,
    )


def _is_copied(result: str, asked: str, terms: dict[str, str]) -> bool:
    """Whether result has a line of asked in which only the terms are translated."""
    known = re.compile("|".join([MARKUP.pattern, *map(re.escape, terms.values())]), re.DOTALL)
    copied = [line for line in result.split("\n") if line in asked.split("\n")]
    return any(re.search(r"[^\W\d_]", known.sub("", line)) for line in copied)


def _replace_left_terms(result: str, terms: dict[str, str]) -> str:
    """Translate the terms that the model left in the source language."""
    for name, word in terms.items():
        if word in result:
            continue
        # Not inside a placeholder, or a longer name such as "Slay the Spire 2".
        left = rf"(?<![A-Za-z{{:])(?<![A-Za-z] ){re.escape(name)}(?![A-Za-z:}}])"
        result = re.sub(
            rf"{left}({_CLOSING})?({'|'.join(_PARTICLES)})?(?![가-힣])",
            lambda m, word=word: f"{word}{m[1] or ''}{_fit_particle(word, m[2] or '')}",
            result,
        )
    return result


def _fit_particle(word: str, particle: str) -> str:
    """Return the form of a Korean particle that follows word: 방어도를, but 힘을."""
    if not particle or not "가" <= word[-1] <= "힣":
        return particle
    final = (ord(word[-1]) - ord("가")) % 28  # 0 is no final consonant, 8 is ㄹ.
    after_consonant, after_vowel = _PARTICLES[particle]
    has_final = final not in (0, 8) if after_vowel == "로" else final != 0
    return after_consonant if has_final else after_vowel


def _insert_value(result: str, index: int, value: str) -> str:
    """Put value back in place of {#index}, with the particle that fits it: 3으로, but 2로."""
    last = MARKUP.sub("", value)[-1:]
    word = _DIGITS[int(last)] if last.isdecimal() else ""
    return re.sub(
        # Not in 2을(를), which has both forms, or 제2과, where 과 is a lesson.
        rf"\{{#{index}\}}(?:(?<!제\{{#{index}\}})({'|'.join(_PARTICLES)})(?![가-힣(/]))?",
        lambda m: value + (_fit_particle(word, m[1]) if word and m[1] else m[1] or ""),
        result,
    )


def _is_sentence(line: str) -> bool:
    lowercase = sum(word.isalpha() and word.islower() for word in plain(line).split())
    return lowercase > (0 if line.rstrip().endswith((".", "!", "?")) else 1)


def _restore_colours(text: str, result: str, terms: dict[str, str]) -> str:
    """Put back the colour of terms where the model dropped it: their words show the place."""
    lost = Counter(MARKUP.findall(text)) - Counter(MARKUP.findall(result))
    added = Counter(MARKUP.findall(result)) - Counter(MARKUP.findall(text))
    # The model also colours a term where the text has it plain. The first ones are the likely
    # places of the real colour, so the last ones go.
    for opening, content, closing in reversed(_COLOURED_WORDS.findall(result)):
        if added[opening] > 0 and added[closing] > 0:
            before, _, after = result.rpartition(f"{opening}{content}{closing}")
            result = f"{before}{content}{after}"
            added.subtract([opening, closing])
    for opening, content, closing in _COLOURED_WORDS.findall(text):
        word = next((word for name, word in terms.items() if name in content), None)
        if word and lost[opening] > 0:
            bare = rf"(?<![\]>]){re.escape(word)}(?!\[/|</)"
            coloured = f"{opening}{word}{closing}"
            result, count = re.subn(bare, lambda _, new=coloured: new, result, count=1)
            lost[opening] -= count
    return result


def _find_problem(text: str, result: str, terms: dict[str, str]) -> str | None:
    if not result:
        return "the translation was empty"
    expected, found = Counter(MARKUP.findall(text)), Counter(MARKUP.findall(result))
    if lost := expected - found:
        return f"these were left out: {' '.join(lost.elements())}".replace("\n", "a line break")
    if added := found - expected:
        return f"these are not in the text: {' '.join(added.elements())}"
    return _find_missing(result, terms)


def _find_missing(result: str, terms: dict[str, str]) -> str | None:
    missing = [
        target
        for name, target in terms.items()
        if target not in result
        # "Slay the Spire 2" stays as it is, although "Spire" alone is a term.
        and not re.search(rf"[A-Za-z] {re.escape(name)}(?![A-Za-z])", result)
    ]
    return f"missing glossary terms: {', '.join(missing)}" if missing else None


def _take_values(text: str) -> tuple[str, list[str]]:
    """Replace numbers and coloured values with {#0}, {#1}, ... and return them in order."""
    values: list[str] = []

    def take(match: re.Match[str]) -> str:
        if match.lastindex is None:
            return match[0]
        values.append(match[0])
        return f"{{#{len(values) - 1}}}"

    return _VALUE_OR_MARKUP.sub(take, text), values


def _load_cache(path: Path | None, glossary: Glossary) -> dict[str, str]:
    # Lines that break the current glossary were made before the user changed it.
    return {
        text: result
        for text, result in read_saved(path).items()
        if _find_problem(text, result, glossary.find(text)) is None
    }

"""Game terms that must be translated one fixed way, and how to recognise them in a line."""

import json
import os
import re
from collections import Counter, defaultdict
from collections.abc import Collection, Iterator, Mapping
from pathlib import Path

# {placeholders} (up to three deep), images, <rich text>, [bbcode], printf codes and line breaks
# belong to the game.
BRACES = r"\{[^{}]*\}"
for _ in range(2):
    BRACES = rf"\{{(?:[^{{}}]|{BRACES})*\}}"
MARKUP = re.compile(
    rf"{BRACES}|\[img\b[^\]]*\].*?\[/img\]|</?[A-Za-z#][^<>]*>|</>"
    # Names of keys.
    r"|\[(?:Space|Enter|Return|Shift|Ctrl|Alt|Tab|Esc|Escape|Backspace|Delete|Insert|Home|End|Up|Down"
    r"|Left|Right)\]"
    # [gold], [/b], [PLAYER] and [font size=9], but not words in brackets: [Settings], [Play now!].
    r"|\[(?![A-Z][a-z]+\])/?[A-Za-z][^\[\]\s]*\]|\[[A-Za-z]+(?: [^\[\]]*)?=[^\[\]]*\]"
    r"|%[0-9.]*[sdif]|\\n|\n"
)

_INLINE_VALUE = re.compile(r"\{|%|\[img|<sprite")
_LINE_BREAK = re.compile(r"\\n|\n|</?(?:indent|align|br)\b|\[rb\]")

# Games colour their terms. Other tags (size, indent, bold, shaking) mark layout or emotion.
_COLOURED = re.compile(
    r"(<(?:style|color|#)[^<>]*>"
    r"|\[(?:color|gold|red|green|blue|purple|pink|orange|yellow|aqua|cyan)\b[^\[\]]*\])"
    r"([^<>\[\]\n]+)(?=</|\[/)"
)
_BRACKETED = re.compile(r"[【「『《〈]([^【】「」『』《》〈〉\n]+)[】」』》〉]")

_CJK = r"[぀-ヿ㐀-鿿々]"
_WORD = r"[A-Z][A-Za-z-]*[a-z](?![A-Za-z0-9-])"
_LATIN_NAME = rf"{_WORD}(?: (?:of |the |of the )?(?:{_WORD}|[A-Z]{{2,3}}(?![A-Za-z0-9-]))){{0,3}}"
_NAME = re.compile(rf"{_LATIN_NAME}(?: and {_WORD})?|{_CJK}{{2,10}}")
_CAPITALISED = re.compile(rf"(?<![A-Za-z0-9'\u2019-]){_LATIN_NAME}")
_LABEL_WORD = re.compile(rf"(?<![A-Za-z0-9'\u2019-]){_WORD}")
# Chinese and Japanese words can start at any character.
_WORD_START = re.compile(r"(?<![A-Za-z0-9])[A-Za-z0-9]|[^\x00-\x7f]")
_LOWERCASE_WORD = re.compile(r"(?<![A-Za-z])[a-z]{2,}")
# Capitalised in labels only because every word is.
_FUNCTION_WORD = re.compile(
    r"(?:all|and|any|are|as|at|by|each|for|from|in|into|is|it|new|no|not|of|off|on|one|or|out|the|this|to"
    r"|up|with|you|your)\b",
    re.IGNORECASE,
)

# "Stun" and "Scar" double their last letter: Stunned, Scarred.
_SHORT_SYLLABLE = re.compile(r"[^aeiou]*[aeiou][^aeiouwxy]", re.IGNORECASE)

# Chosen on held-out lines: terms from Slay the Spire 2 match 85-89% of their uses in mods by other
# translators, terms from half of Peglin 91% of the other half. 0.7 lets in clearly worse terms;
# 0.8 is hardly better but loses "Orb", which the official text sometimes leaves out.
_MIN_LINES = 3
_MIN_SHARE = 0.75
# Lowercase words are often ordinary ones: 0.85 raises their match in mods from 88% to 90%.
_MIN_LOWERCASE_SHARE = 0.85


class Glossary:
    def __init__(self, terms: Mapping[str, str]) -> None:
        # Case matters: "Block" is a game term, "block the door" is an ordinary verb.
        # All-caps UI labels still count as the term.
        self._terms = {s.upper(): t for s, t in terms.items() if s and t}
        self._terms |= {s: t for s, t in terms.items() if s and t}
        self._index = _Index(self._terms)

    @classmethod
    def load(cls, path: Path) -> "Glossary":
        return cls(read_json(path))

    def find(self, text: str) -> dict[str, str]:
        """Return the terms used in text outside its markup, keyed as written there."""
        return {term: self._terms[term] for _, term in self._index.find(plain(text))}

    def find_certain(self, text: str) -> dict[str, str]:
        """Return the terms in text that are not ordinary words, as its colours and capitals show."""
        words = plain(text)
        coloured = {name for _, name in _coloured(text)}
        # "Gate of Stars", but not "Focus on the Sound".
        is_title = {"of", "the", "and"}.issuperset(_LOWERCASE_WORD.findall(words))
        return {
            term: self._terms[term]
            for start, term in self._index.find(words)
            if term in coloured
            or (term[0].isupper() and (is_title or _inside_sentence(words, start)))
        }


class LearnedTerms:
    """Remembers how each term was first translated, in path if one is given.

    These are the model's own guesses, so official terms win over them.
    """

    def __init__(self, official: Glossary, path: Path | None = None) -> None:
        self._official = official
        self._path = path
        self._words: dict[str, str] = {}
        self._set(read_saved(path))

    def add(self, words: Mapping[str, str]) -> None:
        self._set(self._words | words)
        if self._path is not None:
            write_json(self._path, self._words)

    def find(self, text: str) -> tuple[dict[str, str], dict[str, str]]:
        """Return the terms in text, and the words that are probably meant as terms.

        "Orb" inside a sentence is the term. "orb" may be an ordinary word, and so may a capital at
        the start ("Continue to the next floor"). Lines with a number state rules, and there 97% of
        such words were the term in Slay the Spire 2 and 87% in Peglin, against 80% in other lines.
        """
        words = plain(text)
        coloured = {name for _, name in _coloured(text)}
        terms, probable = {}, {}
        for start, form in self._index.find(words):
            if (
                not form[0].isascii()
                or form in coloured
                or (" " in form and not form.islower())
                or (form[0].isupper() and (_is_label(words) or _inside_sentence(words, start)))
            ):
                terms[form] = self._forms[form]
            elif re.search(r"\d", words):
                probable[form] = self._forms[form]
        return terms, probable

    def _set(self, words: Mapping[str, str]) -> None:
        self._words = {
            name: word
            for name, word in words.items()
            if name not in self._official.find(name)
            and all(term in word for term in self._official.find(name).values())
        }
        inflected = {form: w for name, w in self._words.items() for form in _inflections(name)}
        names = inflected | self._words
        others = {form: w for name, w in names.items() for form in (name.lower(), name.upper())}
        self._forms = others | names
        self._index = _Index(self._forms)


def read_json(path: Path) -> dict[str, str]:
    content = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(content, dict) or not all(isinstance(v, str) for v in content.values()):
        raise ValueError(f"{path}: expected a JSON object of text to text")
    return content


def read_saved(path: Path | None) -> dict[str, str]:
    """Return what the app saved in path, or nothing if there is none or the file is damaged."""
    try:
        return read_json(path) if path else {}
    except (FileNotFoundError, ValueError):
        return {}


def write_json(path: Path, content: Mapping[str, str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    # Write then swap, so quitting in the middle cannot leave half a file.
    partial = path.with_suffix(".tmp")
    partial.write_text(json.dumps(content, ensure_ascii=False, indent=0), encoding="utf-8")
    os.replace(partial, path)


def plain(text: str, value: str = "0") -> str:
    """Return the words of text, with value for each placeholder or image and line breaks kept."""

    def replace(markup: re.Match[str]) -> str:
        if _INLINE_VALUE.match(markup[0]):
            return f" {value} "
        return "\n" if _LINE_BREAK.match(markup[0]) else ""

    return MARKUP.sub(replace, text)


def marked_terms(text: str) -> list[str]:
    """Return what a line itself shows to be terms: coloured, in brackets, or capitalised inside
    a sentence."""
    found = [name for _, name in _coloured(text)]
    words = plain(text)
    # A line that is only 「...」 is speech.
    found += [m[1] for m in _BRACKETED.finditer(words) if m[0] != words and _NAME.fullmatch(m[1])]
    if not _is_label(words):
        found += [name for name, inside in _capitalised(words) if inside]
    return [
        name
        for name in dict.fromkeys(found)
        if not _FUNCTION_WORD.fullmatch(name) and not any(name in other != name for other in found)
    ]


def possible_terms(text: str) -> list[str]:
    """Return capitalised words that are terms only if other lines use them too.

    They follow another capitalised word that starts a label or sentence, which is usually a verb
    ("Unlock Cruciball", "Gain Strength.").
    """
    words = plain(text)
    if _is_label(words):
        found = [m[0] for m in _LABEL_WORD.finditer(words) if _inside_sentence(words, m.start())]
    else:
        found = [name for name, inside in _capitalised(words) if not inside]
    return [name for name in dict.fromkeys(found) if not _FUNCTION_WORD.match(name)]


def official_terms(official: Mapping[str, str]) -> dict[str, str]:
    """Pick the terms out of a game's own parallel texts ({source text: target text}).

    A term is a short text or a coloured word whose translation is really used in the lines that
    contain it. That drops ordinary words, which are translated differently each time.
    """
    candidates: defaultdict[str, list[str]] = defaultdict(list)
    coloured: defaultdict[str, Counter[str]] = defaultdict(Counter)
    coloured_lines: Counter[str] = Counter()
    for source, target in official.items():
        if _NAME.fullmatch(source) and source != target:
            candidates[source].append(target)
        coloured_lines.update({name for _, name in _coloured(source)})
        in_source, in_target = _by_colour(source), _by_colour(target)
        for tag, name in _coloured(source):
            # With two texts of one colour, nothing shows which translates which.
            if len(in_source[tag]) == len(in_target[tag]) == 1:
                coloured[name].update(in_target[tag])
    # Chinese and Japanese have no capitals, so only the colour shows that such a word is a name.
    # "所有" (all) is coloured in 5 of its 522 lines in Slay the Spire 2, for emphasis.
    colour_needed = {name for name in coloured if not name.isascii() and name not in candidates}
    for name, targets in coloured.items():
        candidates[name] += [text for text, _ in targets.most_common(3)]
    for name in list(candidates):
        if name.isascii():
            number = name[:-1] if name.endswith("s") else f"{name}s"
            for form in (number, name.lower(), number.lower()):
                candidates[form] += candidates[name]

    index = _Index(candidates)
    lines: Counter[str] = Counter()
    used: Counter[tuple[str, str]] = Counter()
    for source, target in official.items():
        words = plain(source)
        names = {name for _, name in _coloured(source) if name in candidates}
        for match in _WORD_START.finditer(words):
            start = match.start()
            names.update(
                name
                for name in index.at(words, start)
                # At the start of a sentence every word has a capital, terms or not.
                if not name[0].isupper() or _inside_sentence(words, start)
            )
        for name in names - {source}:
            lines[name] += 1
            used.update((name, choice) for choice in set(candidates[name]) if choice in target)
    terms = {}
    for name, count in lines.items():
        if count < _MIN_LINES or (name in colour_needed and coloured_lines[name] * 2 < count):
            continue
        share = _MIN_LOWERCASE_SHARE if name.islower() else _MIN_SHARE
        # Unless a text that is only the name agrees, one more line is needed, as few lines prove
        # little: 3 of 4 with "act" mean the act of a run, but it is also a verb.
        fitting = [
            choice
            for choice in candidates[name]
            if used[name, choice] >= share * (count + (official.get(name) != choice))
        ]
        if fitting:
            terms[name] = fitting[0]
    return terms


class _Index:
    """Finds many terms in a text at once; one regular expression for thousands is slow."""

    def __init__(self, terms: Collection[str]) -> None:
        self._by_start: defaultdict[str, list[str]] = defaultdict(list)
        # Longest first, so "Plated Armor" wins over "Armor".
        for term in sorted(terms, key=len, reverse=True):
            self._by_start[term[:2]].append(term)

    def find(self, text: str) -> Iterator[tuple[int, str]]:
        end = 0
        for match in _WORD_START.finditer(text):
            start = match.start()
            if start >= end and (term := next(self.at(text, start), None)):
                yield start, term
                end = start + len(term)

    def at(self, text: str, start: int) -> Iterator[str]:
        """Yield the terms that begin at start, longest first."""
        for key in (text[start : start + 2], text[start]):
            for term in self._by_start.get(key, ()):
                end = start + len(term)
                if (
                    text.startswith(term, start)
                    and not (start and _same_word(text[start - 1], term[0]))
                    and not (end < len(text) and _same_word(term[-1], text[end]))
                ):
                    yield term


def _inflections(name: str) -> set[str]:
    """Return the other forms of an English name: Orb and Orbs, Exhaust and Exhausted."""
    if not name.isascii():
        return set()
    # Only correctly spelled forms, or "Wind" would also be found in "You Win!".
    stems = {name} | {stem for stem in (name[:-1], name[:-2]) if name in _with_endings(stem)}
    forms = stems | {form for stem in stems for form in _with_endings(stem)}
    return {form for form in forms if not _FUNCTION_WORD.fullmatch(form)} - {name}


def _with_endings(stem: str) -> set[str]:
    if len(stem) < 3:
        return set()
    forms = {stem + ("es" if stem.endswith(("s", "x", "z", "ch", "sh")) else "s")}
    if len(stem) > 3:  # "Seed" is not a form of "See".
        double = stem[-1] if _SHORT_SYLLABLE.fullmatch(stem) else ""
        forms.add(f"{stem}d" if stem.endswith("e") else f"{stem}{double}ed")
    return forms


def _same_word(left: str, right: str) -> bool:
    # Chinese and Japanese have no spaces, so only letters and katakana show where a word ends.
    return any(
        re.match(script, left) and re.match(script, right)
        for script in ("[A-Za-z0-9]", "[ァ-ヺー]")
    )


def _coloured(text: str, any_text: bool = False) -> list[tuple[str, str]]:
    """Return (opening tag, words) for the coloured names in text, or for every coloured text."""
    found = []
    for tag, content in _COLOURED.findall(text):
        words = re.sub(r"\{[^{}]*\}|[\d+%]", "", content).strip()
        if words and (any_text or _NAME.fullmatch(words)):
            found.append((tag, words))
    return found


def _by_colour(text: str) -> defaultdict[str, set[str]]:
    texts: defaultdict[str, set[str]] = defaultdict(set)
    for tag, words in _coloured(text, any_text=True):
        texts[tag].add(words)
    return texts


def _capitalised(words: str) -> Iterator[tuple[str, bool]]:
    """Yield capitalised names, and whether their capital can only come from being a name."""
    for match in _CAPITALISED.finditer(words):
        if _inside_sentence(words, match.start()):
            yield match[0], True
        elif " " in match[0]:
            # "Gain Strength" may be one name, "Defeat the Boss" is not.
            rest = match[0].split(" ", 1)[1]
            name = re.sub(r"^(?:of )?(?:the )?", "", rest)
            yield name, name != rest


def _is_label(words: str) -> bool:
    return len(_LOWERCASE_WORD.findall(words)) < 2


def _inside_sentence(words: str, start: int) -> bool:
    before = words[:start].rstrip(" ")
    return 0 < len(before) < start and (before[-1].isalnum() or before[-1] in ",'\u2019\"%)")

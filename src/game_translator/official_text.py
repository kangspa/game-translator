"""Read translations a game already ships, so its own terms are used instead of guesses.

Supports I2 Localization, a widely used Unity plugin that stores every language in one asset,
and the encrypted language files of Hollow Knight: Silksong.
"""

import base64
import ctypes
import re
import struct
from collections.abc import Mapping, Sequence
from pathlib import Path
from xml.etree import ElementTree
from xml.sax.saxutils import unescape

_ASSET_NAME = b"I2Languages"
# The game replaces {[NAME]} with a value before the text reaches the screen.
_PARAMETER = re.compile(r"\{\[([^\]]+)\]\}")
# Silksong names its files by language and sheet, such as KO_Quests or ZH_TW_UI.
_SHEET = re.compile(r"([A-Z]{2}(?:_[A-Z]{2})?)_([\w ]+)")
_SHEET_START = re.compile(rb"[\x04-\x40]\0\0\0(?=[A-Z]{2}_)")
# The app's "zh" is Simplified Chinese, so these count as another language.
_TRADITIONAL_CHINESE = ("zh-tw", "zh-hk", "zh-mo", "zh-hant")


class OfficialText:
    """Finds the official translation of a line, including lines with values filled in."""

    def __init__(self, texts: Mapping[str, str]) -> None:
        self._texts = dict(texts)
        self._patterns = [
            (_to_pattern(source), target)
            for source, target in self._texts.items()
            # A line that is only a parameter would match everything.
            if _PARAMETER.search(source) and re.search(r"\w{2}", _PARAMETER.sub("", source))
        ]

    def __len__(self) -> int:
        return len(self._texts)

    def find(self, text: str) -> str | None:
        if text in self._texts:
            return self._texts[text]
        for (pattern, names), target in self._patterns:
            if match := pattern.fullmatch(text):
                # A filled-in value can itself be a translated name.
                values = {
                    name: self._texts.get(value, value)
                    for name, value in zip(names, match.groups(), strict=True)
                }
                if set(_PARAMETER.findall(target)) <= values.keys():
                    return _fill(target, values)
        return None


def _fill(target: str, values: Mapping[str, str]) -> str:
    return _PARAMETER.sub(lambda parameter: values[parameter[1]], target)


def _to_pattern(source: str) -> tuple[re.Pattern[str], list[str]]:
    # split() with one group alternates literal text and parameter names.
    pieces = _PARAMETER.split(source)
    pattern = "(.+?)".join(re.escape(literal) for literal in pieces[::2])
    return re.compile(pattern, re.DOTALL), pieces[1::2]


class _Reader:
    """Reads Unity's serialized format: little-endian values, padded to 4 bytes."""

    def __init__(self, data: bytes, position: int) -> None:
        self._data = data
        self._position = position

    def integer(self) -> int:
        (value,) = struct.unpack_from("<I", self._data, self._position)
        self._position += 4
        return value

    def raw(self) -> bytes:
        size = self.integer()
        end = self._position + size
        if end > len(self._data):
            raise ValueError("not a string")
        value = self._data[self._position : end]
        self._position = (end + 3) & ~3
        return value

    def string(self) -> str:
        return self.raw().decode("utf-8")

    def strings(self) -> list[str]:
        count = self.integer()
        if count > 200:
            raise ValueError("not a language list")
        return [self.string() for _ in range(count)]


def read_official_text(game_folder: Path, target: str) -> dict[str, str]:
    """Return text in any other language to target text, or {} when the game ships none."""
    for data_folder in game_folder.glob("*_Data"):
        key = _find_silksong_key(data_folder)
        for path in sorted(data_folder.glob("*.assets")):
            data = path.read_bytes()
            if key and (texts := _read_silksong(data, key, target)):
                return texts
            position = data.find(_ASSET_NAME)
            while position != -1:
                try:
                    return _read_i2(data, position + len(_ASSET_NAME), target)
                except (ValueError, struct.error):  # The name was used for something else.
                    position = data.find(_ASSET_NAME, position + 1)
    return {}


def _read_i2(data: bytes, position: int, target: str) -> dict[str, str]:
    reader = _Reader(data, (position + 3) & ~3)
    # Two flags whose padding differs between plugin versions, then the term count.
    count = 0
    for _ in range(4):
        count = reader.integer()
        if count > 1:
            break
    if not 1 < count < 1_000_000:
        raise ValueError("no terms")
    rows = []
    for _ in range(count):
        reader.string()  # term key
        reader.integer()  # term type
        rows.append(reader.strings())
        reader.raw()  # flags
        reader.strings()  # texts for touch devices, unused by current versions
    reader.integer()  # case-insensitive terms
    reader.integer()  # what to do when a translation is missing
    reader.string()  # term of the app name
    codes = []
    for _ in range(reader.integer()):
        reader.string()  # language name
        codes.append(reader.string().lower())
        reader.integer()  # language flags
    return _pair(rows, codes, target)


def _find_silksong_key(data_folder: Path) -> bytes | None:
    """Return the key of the language files, which the game's own library has as a UTF-16 string."""
    library = data_folder / "Managed/TeamCherry.SharedUtils.dll"
    if not library.exists():
        return None
    match = re.search(rb"\x41((?:[0-9A-Za-z]\0){32})\0", library.read_bytes())
    return match[1][::2] if match else None


def _read_silksong(data: bytes, key: bytes, target: str) -> dict[str, str]:
    languages: dict[str, dict[tuple[str, str | None], str]] = {}
    for start in _SHEET_START.finditer(data):
        reader = _Reader(data, start.start())
        try:
            name = _SHEET.fullmatch(reader.string())
            if name is None:
                continue
            sheet = _decrypt(base64.b64decode(reader.raw(), validate=True), key)
            root = ElementTree.fromstring(sheet)
        # Something else with a similar name, or a game version that encrypts differently.
        except (ValueError, struct.error, ElementTree.ParseError):
            continue
        texts = languages.setdefault(name[1].lower().replace("_", "-"), {})
        for element in root.iter("entry"):
            # The game does the same before it shows a text.
            text = unescape((element.text or "").strip(), {"&apos;": "'", "&quot;": '"'})
            texts[name[2], element.get("name")] = text.replace("<br>", "\n")
    entries = dict.fromkeys(entry for texts in languages.values() for entry in texts)
    rows = [[texts.get(entry, "") for texts in languages.values()] for entry in entries]
    return _pair(rows, list(languages), target)


def _decrypt(data: bytes, key: bytes) -> bytes:
    """Decrypt AES in ECB mode with Windows, because Python has no AES."""
    bcrypt = ctypes.WinDLL("bcrypt")
    aes_ecb = ctypes.c_void_p(0x1B1)  # BCRYPT_AES_ECB_ALG_HANDLE
    handle = ctypes.c_void_p()
    bcrypt.BCryptGenerateSymmetricKey(aes_ecb, ctypes.byref(handle), None, 0, key, len(key), 0)
    output = ctypes.create_string_buffer(len(data))
    size = ctypes.c_ulong()
    block_padding = 1
    status = bcrypt.BCryptDecrypt(
        handle, data, len(data), None, None, 0, output, len(data), ctypes.byref(size), block_padding
    )
    bcrypt.BCryptDestroyKey(handle)
    if status != 0:
        raise ValueError("not encrypted with this key")
    return output.raw[: size.value]


def _pair(rows: Sequence[Sequence[str]], codes: Sequence[str], target: str) -> dict[str, str]:
    """Map the text of every other language to target; a row has one text for each code."""
    targets = [index for index, code in enumerate(codes) if _is_language(code, target)]
    if not targets:
        return {}
    texts: dict[str, str] = {}
    # Languages the user meets most come first, because the first language to use a text wins.
    order = sorted(range(len(codes)), key=lambda index: _source_rank(codes[index]))
    for source_index in order:
        if source_index in targets:
            continue
        for row in rows:
            if len(row) == len(codes) and row[source_index] and row[targets[0]]:
                texts.setdefault(row[source_index], row[targets[0]])
    return texts


def _is_language(code: str, language: str) -> bool:
    if code.startswith(_TRADITIONAL_CHINESE):
        return False
    return code == language or code.startswith(f"{language}-")


def _source_rank(code: str) -> int:
    for rank, language in enumerate(("en", "ja", "zh")):
        if _is_language(code, language):
            return rank
    return 3

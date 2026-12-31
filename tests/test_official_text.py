import struct

import pytest

from game_translator.official_text import OfficialText, read_official_text


def string(text):
    data = text.encode()
    return struct.pack("<I", len(data)) + data + b"\0" * (-len(data) % 4)


def number(value):
    return struct.pack("<I", value)


def i2_asset(rows, codes):
    data = string("I2Languages") + number(0) * 3 + number(len(rows))
    for key, texts in rows.items():
        data += string(key) + number(0) + number(len(texts))
        data += b"".join(string(text) for text in texts) + string("\0" * len(texts)) + number(0)
    data += number(0) * 2 + string("") + number(len(codes))
    return data + b"".join(string("name") + string(code) + number(0) for code in codes)


@pytest.fixture
def game(tmp_path):
    rows = {"block": ["Block", "방어도"], "empty": ["Unused", ""]}
    folder = tmp_path / "Game_Data"
    folder.mkdir()
    # The name also appears earlier, as a plain reference to the asset.
    data = string("I2Languages") + number(0xFFFFFFFF) * 8 + i2_asset(rows, ["en-US", "ko"])
    (folder / "resources.assets").write_bytes(data)
    return tmp_path


def test_reads_the_language_pair(game):
    assert read_official_text(game, "ko") == {"Block": "방어도"}


def test_missing_language_or_asset(game, tmp_path):
    assert read_official_text(game, "ja") == {}
    assert read_official_text(tmp_path / "nothing", "ko") == {}


def test_traditional_chinese_is_not_simplified_chinese(tmp_path):
    folder = tmp_path / "Game_Data"
    folder.mkdir()
    asset = folder / "resources.assets"
    rows = {"attack": ["Attack", "攻擊", "攻击"], "map": ["Map", "地圖", "地图"]}
    asset.write_bytes(i2_asset(rows, ["en", "zh-TW", "zh-CN"]))
    assert read_official_text(tmp_path, "zh") == {
        "Attack": "攻击",
        "攻擊": "攻击",
        "Map": "地图",
        "地圖": "地图",
    }
    asset.write_bytes(i2_asset(rows, ["en", "zh-TW", "fr"]))
    assert read_official_text(tmp_path, "zh") == {}


def test_reads_silksong_files(tmp_path):
    folder = tmp_path / "Game_Data"
    (folder / "Managed").mkdir(parents=True)
    # Two entries in English and one in Korean, encrypted with this key.
    key = "0123456789abcdefghijABCDEFGHIJkl"
    english = (
        "ggbe47rFKB8RHzNJShpaiS2anu8mFtxeYQ4bHEYP20dOS/kjy4KFelpOMi8XKtoIBXpjzbQz5yIK4aVMpItTLMM3"
        "pUtWhSO9k9hPUo3ZyYRQwsBX4szXASkgSqAduz1V5xVAgT8QEXJiqqG5g9nWIQ=="
    )
    korean = (
        "ggbe47rFKB8RHzNJShpaibM3GE9suetZbuQ4OlhWpK2Wco7VrR7alv81ZO8QvJqxH+9UPkE+6TBpE78kD7+XirnguuSz"
        "Vz5DVP3+msi9L/A="
    )
    library = b"\x05\0\0" + b"\x41" + key.encode("utf-16-le") + b"\0"
    (folder / "Managed/TeamCherry.SharedUtils.dll").write_bytes(library)
    not_xml = "7mCX/ZkPeQRx1pVgJ1crGQ=="
    data = string("EN_Broken") + string("not base64") + string("EN_Other") + string(not_xml)
    data += string("EN_UI") + string(english)
    (folder / "resources.assets").write_bytes(data + string("KO_UI") + string(korean))
    assert read_official_text(tmp_path, "ko") == {"Block\nit": "막기\n하기"}
    assert read_official_text(tmp_path, "th") == {}


def test_fills_in_parameters():
    official = OfficialText(
        {"Ball": "구슬", "Upgrade {[NAME]} to {[N]}": "{[N]}레벨로 {[NAME]} 강화", "{[X]}": "{[X]}"}
    )
    assert official.find("Upgrade Ball to 3") == "3레벨로 구슬 강화"
    assert official.find("Something else") is None

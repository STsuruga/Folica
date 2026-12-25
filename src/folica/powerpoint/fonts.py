"""この PC の書体を調べ、PowerPoint で使う書体と、文字の幅・高さを決める。"""

import os
import struct
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from functools import cached_property, lru_cache
from pathlib import Path

from PIL import ImageFont

LINE_HEIGHT = 1.2  # PowerPoint の1行の高さ。どの書体でも、文字の大きさの 1.2 倍だった(2026-12-26 に測った)
_MEASURE = 1000

# Graphica(matplotlib)に付いている書体と、Mac の書体の代わり。前から順に、この PC にあるものを使う
SUBSTITUTES: Mapping[str, tuple[str, ...]] = {
    "DejaVu Sans": ("Verdana",),
    "Bitstream Vera Sans": ("Verdana",),
    "DejaVu Sans Display": ("Cambria Math", "Verdana"),
    "DejaVu Sans Mono": ("Consolas", "Courier New"),
    "DejaVu Serif": ("Cambria", "Times New Roman"),
    "DejaVu Serif Display": ("Cambria Math", "Cambria"),
    "STIXGeneral": ("Times New Roman",),
    "STIXNonUnicode": ("Cambria Math", "Times New Roman"),
    "STIXSizeOneSym": ("Cambria Math", "Times New Roman"),
    "STIXSizeTwoSym": ("Cambria Math", "Times New Roman"),
    "STIXSizeThreeSym": ("Cambria Math", "Times New Roman"),
    "STIXSizeFourSym": ("Cambria Math", "Times New Roman"),
    "STIXSizeFiveSym": ("Cambria Math", "Times New Roman"),
    "Helvetica": ("Arial",),
    "Hiragino Sans": ("Yu Gothic", "Meiryo"),
    "Hiragino Kaku Gothic ProN": ("Yu Gothic", "Meiryo"),
    "Noto Sans CJK JP": ("Yu Gothic", "Meiryo"),
    "Hiragino Mincho ProN": ("Yu Mincho", "MS Mincho"),
}
# Verdana では、ギリシャ文字のいくつかが別の文字に見える(斜体の α と a、ν と v、υ と u、ι と i。π は斜体でなくても角ばる)。
# Segoe UI は見分けられ、DejaVu Sans に形も近い(2026-12-26 に、10 種類の書体を並べて見た)
_LOOKALIKES = {True: frozenset("αινπυ"), False: frozenset("ιπ")}  # 斜体のとき、斜体でないとき
_CLEAR_GREEK = "Segoe UI"
_LAST = ("Arial", "Yu Gothic", "Meiryo", "MS Gothic", "Segoe UI Symbol", "Cambria Math")


@dataclass(frozen=True)
class FaceFile:
    path: str
    index: int
    families: tuple[str, ...]
    bold: bool
    italic: bool
    up: float  # 書体に書いてある、基準線から上と下の高さ
    down: float
    tables: Mapping[str, tuple[int, int]]


class Face:
    """1つの書体。長さは、文字の大きさを 1 としたもの。"""

    def __init__(self, file: FaceFile):
        self._file = file
        self._widths: dict[str, float] = {}
        self.up, self.down = file.up, file.down
        self.ascent = LINE_HEIGHT * file.up / (file.up + file.down)  # PowerPoint での、行の上端から基準線まで
        self.descent = LINE_HEIGHT - self.ascent

    @cached_property
    def _font(self):
        return ImageFont.truetype(self._file.path, _MEASURE, self._file.index, layout_engine=ImageFont.Layout.BASIC)

    @cached_property
    def _chars(self) -> frozenset[int]:
        with open(self._file.path, "rb") as f:
            return _read_cmap(f, *self._file.tables["cmap"])

    def has(self, char: str) -> bool:
        return ord(char) in self._chars

    def width(self, char: str) -> float:
        if char not in self._widths:
            self._widths[char] = self._font.getlength(char) / _MEASURE
        return self._widths[char]

    def ink(self, char: str) -> tuple[float, float, float, float]:
        """字の形の範囲(左, 上, 右, 下)。上と下は基準線からの高さ。"""
        left, top, right, bottom = self._font.getbbox(char, anchor="ls")
        return left / _MEASURE, -top / _MEASURE, right / _MEASURE, -bottom / _MEASURE


class FontBook:
    def __init__(self, files: Iterable[FaceFile]):
        self._families: dict[str, dict[tuple[bool, bool], FaceFile]] = {}
        self._names: dict[str, str] = {}
        self._faces: dict[tuple[str, int], Face] = {}
        for file in files:
            for family in file.families:
                self._families.setdefault(family.casefold(), {}).setdefault((file.bold, file.italic), file)
                self._names.setdefault(family.casefold(), family)

    @staticmethod
    @lru_cache(maxsize=1)
    def of_this_pc() -> "FontBook":
        folders = [
            Path(os.environ.get("WINDIR", r"C:\Windows"), "Fonts"),
            Path(os.environ.get("LOCALAPPDATA", ""), "Microsoft", "Windows", "Fonts"),
        ]
        files = [p for folder in folders if folder.is_dir() for p in sorted(folder.iterdir())]
        return FontBook(face for p in files if p.suffix.lower() in (".ttf", ".ttc", ".otf") for face in read_font_file(p))

    def face(self, family: str, bold: bool = False, italic: bool = False) -> Face | None:
        styles = self._families.get(family.casefold())
        if not styles:
            return None
        file = next(styles[key] for key in ((bold, italic), (bold, False), (False, italic), *styles) if key in styles)
        return self._faces.setdefault((file.path, file.index), Face(file))

    def choose(self, wanted: tuple[str, ...], char: str, italic: bool = False) -> str:
        """SVG の書体の並びから、この PC にあり、その文字を持つ書体を選ぶ。"""
        candidates: list[str] = []
        for family in wanted:
            instead = SUBSTITUTES.get(family, ())
            if instead[:1] == ("Verdana",) and char in _LOOKALIKES[italic]:
                instead = (_CLEAR_GREEK, *instead)
            candidates += (family, *instead)
        candidates += _LAST
        there = [family for family in candidates if family.casefold() in self._families]
        for family in there:
            if self.face(family).has(char):
                return self._names[family.casefold()]
        return self._names[there[0].casefold()] if there else "Arial"


def read_font_file(path: Path) -> list[FaceFile]:
    """書体のファイルから、名前と高さだけを読む。読めないものは飛ばす。"""
    try:
        with open(path, "rb") as f:
            head = f.read(12)
            starts = struct.unpack(f">{struct.unpack('>I', head[8:])[0]}I", f.read(4 * struct.unpack(">I", head[8:])[0])) \
                if head[:4] == b"ttcf" else (0,)
            return [face for i, start in enumerate(starts) if (face := _read_face(f, str(path), i, start))]
    except (OSError, struct.error, KeyError, ValueError):
        return []


def _read_face(f, path: str, index: int, start: int) -> FaceFile | None:
    f.seek(start)
    count = struct.unpack(">4sH", f.read(6))[1]
    f.seek(start + 12)
    raw = f.read(16 * count)
    tables = {}
    for i in range(count):
        tag, _sum, offset, size = struct.unpack_from(">4sIII", raw, 16 * i)
        tables[tag.decode("latin-1")] = (offset, size)
    if not {"name", "OS/2", "hhea", "cmap", "head"} <= tables.keys():
        return None
    f.seek(tables["OS/2"][0])
    os2 = f.read(78)
    selection = struct.unpack_from(">H", os2, 62)[0]
    typo_up, typo_down, typo_gap = struct.unpack_from(">hhh", os2, 68)
    up, down = struct.unpack_from(">HH", os2, 74)
    if selection & 0x80:  # 「行の高さは typo の値を使う」の印(Cambria Math など)
        up, down = typo_up + typo_gap, -typo_down
    f.seek(tables["head"][0] + 18)
    unit = struct.unpack(">H", f.read(2))[0]
    if up + down <= 0 or not unit:
        return None
    families = _read_names(f, *tables["name"])
    bold, italic = bool(selection & 0x20), bool(selection & 0x201)
    return FaceFile(path, index, families, bold, italic, up / unit, down / unit, tables) if families else None


def _read_names(f, offset: int, size: int) -> tuple[str, ...]:
    f.seek(offset)
    data = f.read(size)
    count, strings = struct.unpack_from(">HH", data, 2)
    names = {}
    for i in range(count):
        platform, _encoding, language, name_id, length, at = struct.unpack_from(">6H", data, 6 + 12 * i)
        if platform == 3 and name_id == 1:
            names[language] = data[strings + at : strings + at + length].decode("utf-16-be", "replace")
    return tuple(dict.fromkeys(names[k] for k in sorted(names, key=lambda k: k != 0x409)))  # 英語の名前を先に


def _read_cmap(f, offset: int, size: int) -> frozenset[int]:
    f.seek(offset)
    data = f.read(size)
    found: set[int] = set()
    for i in range(struct.unpack_from(">H", data, 2)[0]):
        platform, encoding, at = struct.unpack_from(">HHI", data, 4 + 8 * i)
        form = struct.unpack_from(">H", data, at)[0]
        if (platform, encoding) not in ((3, 1), (3, 10), (0, 3), (0, 4)):
            continue
        if form == 4:
            double = struct.unpack_from(">H", data, at + 6)[0]
            half = double // 2
            ends = struct.unpack_from(f">{half}H", data, at + 14)
            begins = struct.unpack_from(f">{half}H", data, at + 16 + double)
            for begin, end in zip(begins, ends, strict=True):
                found.update(range(begin, min(end, 0xFFFE) + 1))
        elif form == 12:
            for k in range(struct.unpack_from(">I", data, at + 12)[0]):
                begin, end, _glyph = struct.unpack_from(">III", data, at + 16 + 12 * k)
                found.update(range(begin, end + 1))
    return frozenset(found)

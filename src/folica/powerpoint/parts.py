"""SVG から取り出した部品。PowerPoint も Qt も知らない。位置と大きさは pt、図の左上が原点で、下が正。"""

from collections import Counter
from collections.abc import Iterable
from dataclasses import dataclass, field

Point = tuple[float, float]
Box = tuple[float, float, float, float]  # 左, 上, 右, 下


class SvgReadError(Exception):
    """SVG として読めない。文は、そのまま画面に出せる。"""


@dataclass(frozen=True)
class Paint:
    color: str  # #RRGGBB
    opacity: float = 1.0


@dataclass(frozen=True)
class LineStyle:
    paint: Paint
    width: float
    cap: str = "butt"  # butt / round / square
    join: str = "miter"  # miter / round / bevel
    miter_limit: float = 4.0
    dash: tuple[float, ...] = ()  # 線と隙間の長さを交互に


@dataclass(frozen=True)
class SubPath:
    """つながった1本の線。segments の点が1つなら直線、2つなら2次、3つなら3次の曲線。"""

    start: Point
    segments: tuple[tuple[Point, ...], ...]
    closed: bool = False

    def points(self) -> list[Point]:
        return [self.start, *(p for segment in self.segments for p in segment)]


@dataclass(frozen=True)
class PathPart:
    name: str
    subpaths: tuple[SubPath, ...]
    fill: Paint | None
    stroke: LineStyle | None
    even_odd: bool = False


@dataclass(frozen=True)
class Span:
    """同じ書式の文字。x は文字の並ぶ向きに測った始まり(None なら前の文字の続き)、rise は基準線からの高さ。"""

    text: str
    x: float | None
    rise: float
    size: float
    fonts: tuple[str, ...]  # SVG に書いてある順
    paint: Paint
    italic: bool = False
    bold: bool = False


@dataclass(frozen=True)
class Rule:
    """数式の横棒(√ や分数)。文字と同じ向きに測る。top と bottom は基準線からの高さ。"""

    left: float
    right: float
    top: float
    bottom: float
    paint: Paint


@dataclass(frozen=True)
class TextPart:
    name: str
    origin: Point  # 基準線の上の点。anchor の側をここに合わせる
    angle: float  # 時計回りの度
    anchor: str  # start / middle / end
    spans: tuple[Span, ...]
    rules: tuple[Rule, ...] = ()

    @property
    def text(self) -> str:
        return "".join(span.text for span in self.spans)


@dataclass(frozen=True)
class ImagePart:
    name: str
    box: Box
    png: bytes
    opacity: float = 1.0


Part = PathPart | TextPart | ImagePart


@dataclass(frozen=True)
class Notice:
    """そのまま直せなかったこと。kind は種類、message は画面に出せる文。"""

    kind: str  # unsupported / broken / clip / font / math / image / heavy
    message: str
    count: int = 1


@dataclass(frozen=True)
class Drawing:
    width: float
    height: float
    parts: tuple[Part, ...]
    notices: tuple[Notice, ...] = ()


@dataclass
class NoticeLog:
    """同じ知らせを1つに数えながらためる。"""

    counts: Counter = field(default_factory=Counter)

    def add(self, kind: str, message: str) -> None:
        self.counts[kind, message] += 1

    def result(self, earlier: Iterable[Notice] = ()) -> tuple[Notice, ...]:
        return (*earlier, *(Notice(kind, message, count) for (kind, message), count in self.counts.items()))

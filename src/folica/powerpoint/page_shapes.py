"""Folica のページを、PowerPoint の図形の並びにする。重ね順とまとまりを保つ。"""

from collections.abc import Callable, Collection, Iterable, Mapping
from dataclasses import dataclass, replace

from folica.model.document import Arrow, Box, Curve, Graph, Id, Item, Page, Picture, Text
from folica.model.image_data import ImageError, bare_png, shown_image
from folica.model.picture import CHANGED_NOTE, scale_bar_shapes
from folica.powerpoint import parts
from folica.powerpoint.fonts import FontBook
from folica.powerpoint.item_shapes import PT, Shape, arrow_shape, box_shape, curve_shape, text_shape
from folica.powerpoint.mark import graph_mark
from folica.powerpoint.parts import Notice, NoticeLog, SvgReadError
from folica.powerpoint.picture import PictureError, picture_shape, png_shape
from folica.powerpoint.shapes import build_group, marked
from folica.powerpoint.svg_reader import read_svg
from folica.powerpoint.xml_parts import named, point, size

GRAPH_NAME = "グラフ"  # グラフの名前はファイル名から付くので、スライドを渡した相手に見えないように使わない
_SIZE_SLACK = 0.5 * PT
_FARTHEST = 100000.0  # これより遠い位置や大きい図形(約 35 m)は、PowerPoint が数として持てない


@dataclass(frozen=True)
class Media:
    """xml の中の r:embed の名前と、その中身。kind は png か svg。"""

    key: str
    kind: str
    data: bytes


@dataclass(frozen=True)
class Skipped:
    """入れられなかったもの。reason は、画面に出せる文。"""

    item_id: Id
    name: str
    reason: str


@dataclass(frozen=True)
class PageShapes:
    """shapes は奥から手前の順(スライドの XML の書き方)。長さは pt。"""

    width: float
    height: float
    shapes: tuple[str, ...]
    frame: parts.Box
    media: tuple[Media, ...]
    notices: tuple[Notice, ...]
    skipped: tuple[Skipped, ...]
    count: int  # 入れた要素の数


@dataclass(frozen=True)
class _Node:
    group: Id | None
    shape: Shape


class _Skip(Exception):
    pass


def build_page(
    page: Page,
    graphs: Mapping[Id, bytes],
    ids: Collection[Id] | None = None,
    *,
    as_picture: bool = False,
    previews: Mapping[Id, bytes] | None = None,
    text_sizes: Mapping[Id, tuple[float, float]] | None = None,
    first_id: int = 2,
    book: FontBook | None = None,
) -> PageShapes:
    """graphs はグラフの id と SVG、ids は入れる要素(None なら全部)。隠したものは、選ばれていても入れない。

    as_picture なら、グラフを「図」(SVG に、予備の PNG を付けたもの)にする。previews がその PNG。
    text_sizes は、画面で測った文字の大きさ(mm)。あれば、中央・右ぞろえの位置が画面とぴったり合う。
    """
    builder = _Builder(page, graphs, as_picture, previews or {}, text_sizes or {}, first_id, book or FontBook.of_this_pc())
    items = [item for item in page.items if not item.hidden and (ids is None or item.id in ids)]
    return builder.run(items)


class _Builder:
    def __init__(self, page, graphs, as_picture, previews, text_sizes, first_id, book):
        self.page, self.graphs, self.as_picture, self.previews = page, graphs, as_picture, previews
        self.text_sizes, self.book = text_sizes, book
        self.by_id = {item.id: item for item in page.items}
        self.next_id = first_id
        self.log = NoticeLog()
        self.notices: list[Notice] = []
        self.media: list[Media] = []
        self.skipped: list[Skipped] = []
        self.box_ids: dict[Id, int] = {}

    def run(self, items: list[Item]) -> PageShapes:
        # 矢印は、奥にあっても手前の箱につながる。先に箱の番号を決めておく
        self.box_ids = {item.id: self._new_id() for item in items if isinstance(item, Box)}
        nodes = []
        for item in items:
            try:
                shape = self._within_reach(item)
            except (_Skip, SvgReadError, PictureError, ImageError) as e:
                self.skipped.append(Skipped(item.id, item.name, str(e)))
                continue
            if shape is not None:
                nodes.append(_Node(item.group, shape))
        count = len(nodes)
        nodes = self._gather(nodes)
        frame = _around(n.shape.frame for n in nodes) if nodes else (0.0, 0.0, 0.0, 0.0)
        return PageShapes(
            self.page.width * PT,
            self.page.height * PT,
            tuple(n.shape.xml for n in nodes),
            frame,
            tuple(self.media),
            summarize([*self.notices, *self.log.result()]),
            tuple(self.skipped),
            count,
        )

    def _within_reach(self, item: Item) -> Shape | None:
        try:
            shape = self._make(item)
        except OverflowError:
            far = True
        else:
            far = shape is not None and max(map(abs, shape.ink)) > _FARTHEST
        if far:
            raise _Skip("位置か大きさが、PowerPoint で使える範囲を超えています。シートの近くに戻してください。")
        return shape

    def _new_id(self) -> int:
        self.next_id += 1
        return self.next_id - 1

    def _make(self, item: Item) -> Shape | None:
        if isinstance(item, Graph):
            return self._graph(item)
        if isinstance(item, Picture):
            return self._picture(item)
        if isinstance(item, Text):
            measured = self.text_sizes.get(item.id)
            return text_shape(item, self._new_id(), measured[0] * PT if measured else None, self.book, self.log)
        if isinstance(item, Box):
            return box_shape(item, self.box_ids[item.id], self.book, self.log)
        if isinstance(item, Arrow):
            return arrow_shape(item, self._new_id(), self.by_id, self.box_ids)
        if isinstance(item, Curve):
            return curve_shape(item, self._new_id(), self.book)
        raise _Skip("この種類のものは、まだ PowerPoint に渡せません。")

    def _picture(self, item: Picture) -> Shape:
        """画像の名前は、ファイル名から付くので使わない。スケールバーは、直せる図形として重ねる。"""
        png = bare_png(shown_image(item))
        shape_id = self._new_id()
        box = (item.x * PT, item.y * PT, (item.x + item.w) * PT, (item.y + item.h) * PT)
        key = f"rIdPicture{shape_id}"
        self.media.append(Media(key, "png", png))
        if item.clear_color is not None:
            self.notices.append(Notice("clear_color", CHANGED_NOTE))
        shape = Shape(png_shape("画像", shape_id, box, key), box, box)
        bar = [_Node(None, box_shape(part, self._new_id(), self.book, self.log)) for part in scale_bar_shapes(item)]
        return self._wrap([_Node(None, shape), *bar]).shape if bar else shape

    def _graph(self, item: Graph) -> Shape:
        svg = self.graphs.get(item.id)
        if svg is None:
            raise _Skip("グラフの絵がまだありません。絵が出てから、もう一度やり直してください。")
        drawing = read_svg(svg)
        box = (item.x * PT, item.y * PT, (item.x + item.w) * PT, (item.y + item.h) * PT)
        wide, high = item.w * PT, item.h * PT
        if abs(drawing.width - wide) > _SIZE_SLACK or abs(drawing.height - high) > _SIZE_SLACK:
            raise _Skip("グラフの絵が、今の大きさで描かれていません。描き直しが終わってから、もう一度やり直してください。")
        mark = graph_mark(item.id)
        if self.as_picture:
            shape_id = self._new_id()
            keys = (f"rIdPng{shape_id}", f"rIdSvg{shape_id}")
            xml, png, bare_svg, notice = picture_shape(svg, self.previews.get(item.id), marked(GRAPH_NAME, mark), shape_id, box, keys)
            self.media += [Media(keys[0], "png", png), Media(keys[1], "svg", bare_svg)]
            self.notices += [notice] if notice else []
            return Shape(xml, box, box)
        first = self._new_id()
        group = build_group(
            drawing, GRAPH_NAME, box[0], box[1], first, self.book, mark=mark, size_pt=(wide, high), image_prefix=f"rIdG{first}_"
        )
        self.next_id = group.next_id + 1
        self.media += [Media(key, "png", png) for key, png in group.images]
        self.notices += group.notices
        return Shape(group.xml, box, box)

    def _gather(self, nodes: list[_Node]) -> list[_Node]:
        """まとまりごとに1つにする。PowerPoint のまとまりは重ね順が続いていないと作れないので、続いていなければ動かしてよいかを調べる。"""
        for group in dict.fromkeys(n.group for n in nodes if n.group is not None):
            members = [i for i, n in enumerate(nodes) if n.group == group]
            if len(members) < 2:
                continue
            others = [i for i in range(members[0], members[-1]) if i not in members]
            if _can_move(nodes, members, others, lambda member, other: member < other):
                place = members[-1] + 1 - len(members)  # いちばん手前のものの所に集める
            elif _can_move(nodes, members, others, lambda member, other: member > other):
                place = members[0]
            else:
                self.log.add("group", "まとまりの間に別のものが重なっているので、まとめずに渡しました。重なり方は変わりません。")
                continue
            gathered = self._wrap([nodes[i] for i in members])
            nodes = [n for i, n in enumerate(nodes) if i not in members]
            nodes.insert(place, gathered)
        return nodes

    def _wrap(self, members: list[_Node]) -> _Node:
        frame = _around(n.shape.frame for n in members)
        place = point("{}", *frame[:2]) + size("{}", frame[2] - frame[0], frame[3] - frame[1])
        xml = (
            f'<p:grpSp><p:nvGrpSpPr>{named(self._new_id(), "まとまり")}<p:cNvGrpSpPr/><p:nvPr/></p:nvGrpSpPr><p:grpSpPr><a:xfrm>'
            f"{place.format('a:off', 'a:ext')}{place.format('a:chOff', 'a:chExt')}</a:xfrm></p:grpSpPr>"
            f"{''.join(n.shape.xml for n in members)}</p:grpSp>"
        )
        return _Node(None, Shape(xml, frame, _around(n.shape.ink for n in members)))


def _around(boxes: Iterable[parts.Box]) -> parts.Box:
    left, top, right, bottom = zip(*boxes, strict=True)
    return min(left), min(top), max(right), max(bottom)


def _can_move(nodes: list[_Node], members: list[int], others: list[int], passes: Callable[[int, int], bool]) -> bool:
    """集めるときに追いこすもの同士が、重なっていないか。"""
    return not any(passes(m, o) and _touch(nodes[m].shape.ink, nodes[o].shape.ink) for m in members for o in others)


def _touch(a: parts.Box, b: parts.Box) -> bool:
    return a[0] < b[2] and b[0] < a[2] and a[1] < b[3] and b[1] < a[3]


def summarize(notices: Iterable[Notice]) -> tuple[Notice, ...]:
    """同じ知らせを1つに数え、書体の知らせは全部で1つにまとめる(最初の書体のグラフでは、必ず出るため)。"""
    counts: dict[tuple[str, str], int] = {}
    for n in notices:
        counts[n.kind, n.message] = counts.get((n.kind, n.message), 0) + n.count
    merged = [Notice(kind, message, count) for (kind, message), count in counts.items()]
    fonts = [n for n in merged if n.kind == "font"]
    rest = [n for n in merged if n.kind != "font"]
    if not fonts:
        return tuple(rest)
    more = f"ほかに {len(fonts) - 1} 種類の書体や文字を替えました。" if len(fonts) > 1 else ""
    return (*rest, replace(fonts[0], message=fonts[0].message + more, count=sum(n.count for n in fonts)))

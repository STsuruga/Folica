"""Graphica の SVG を読み、部品の一覧にする。読めないものは、黙って落とさずに知らせる。"""

from dataclasses import replace

from lxml import etree

from folica.powerpoint.clip import Clip, Shape, as_box, clip_path
from folica.powerpoint.geometry import Matrix, multiply, numbers, parse_path, parse_transform, polygon, scale_of, transform_path
from folica.powerpoint.images import cut, decode_data_uri, place, to_png
from folica.powerpoint.parts import Drawing, ImagePart, NoticeLog, Part, PathPart, SubPath, SvgReadError
from folica.powerpoint.style import Style, length, length_pt, parse_declarations
from folica.powerpoint.text_reader import local_name, read_text

_HREFS = ("href", "{http://www.w3.org/1999/xlink}href")
_NOT_DRAWN = {"", "defs", "metadata", "title", "desc", "clipPath", "style", "symbol", "pattern", "linearGradient", "radialGradient"}
_DRAWN = {"g", "use", "path", "rect", "image", "text"}
_MAX_DEPTH = 100


def read_svg(data: bytes) -> Drawing:
    """SVG の中身を読む。SVG として読めなければ SvgReadError。"""
    if b"<!ENTITY" in data or b"\0" in data:  # 中身をふくらませる仕掛けと、その検査をすり抜ける文字の並び
        raise SvgReadError("グラフの絵(SVG)に、Graphica が使わない書き方があるので開きません。Graphica で保存し直してください。")
    parser = etree.XMLParser(resolve_entities=False, no_network=True, load_dtd=False, huge_tree=True)
    try:
        root = etree.fromstring(data, parser)
    except (etree.XMLSyntaxError, ValueError) as e:
        raise SvgReadError("グラフの絵(SVG)が壊れていて読めません。Graphica で保存し直してください。") from e
    if local_name(root) != "svg":
        raise SvgReadError("SVG のファイルではありません。Graphica で SVG として書き出したものを使ってください。")
    return _Reader(root).run()


class _Reader:
    def __init__(self, root: etree._Element):
        self.root = root
        self.log = NoticeLog()
        self.parts: list[Part] = []
        self.ids = {e.get("id"): e for e in root.iter() if isinstance(e.tag, str) and e.get("id")}
        self.everywhere: dict[str, str] = {}
        self.clips: dict[tuple[str, Matrix], Shape | None] = {}
        self.rules: dict[etree._Element, list[etree._Element]] = {}  # 数式の文字と、その横棒

    def run(self) -> Drawing:
        width, height, matrix = self._page()
        for sheet in self.root.iter("{*}style"):
            self._read_sheet(sheet.text or "")
        style, own = self._style(self.root, Style())
        for child in self.root:
            self._walk(child, matrix, style, self._clip(own, matrix, Clip()), "", ())
        return Drawing(width, height, tuple(self.parts), self.log.result())

    def _page(self) -> tuple[float, float, Matrix]:
        try:
            view = numbers(self.root.get("viewBox", ""))
            width = length_pt(self.root.get("width") or str(view[2]))
            height = length_pt(self.root.get("height") or str(view[3]))
            x, y, w, h = view or (0.0, 0.0, width / 0.75, height / 0.75)
        except (ValueError, IndexError) as e:
            raise SvgReadError("グラフの絵(SVG)の大きさが読めません。Graphica で保存し直してください。") from e
        if min(width, height, w, h) <= 0:
            raise SvgReadError("グラフの絵(SVG)の大きさが 0 です。Graphica で大きさを確かめてください。")
        return width, height, (width / w, 0.0, 0.0, height / h, -x * width / w, -y * height / h)

    def _read_sheet(self, text: str) -> None:
        for rule in text.split("}"):
            selector, brace, body = rule.partition("{")
            if brace and selector.strip() == "*":
                self.everywhere.update(parse_declarations(body))
            elif brace:
                self.log.add("unsupported", f"SVG の書式の決まり「{selector.strip()}」は読めないので、無いものとして扱いました。")

    def _style(self, element: etree._Element, parent: Style) -> tuple[Style, dict[str, str]]:
        attributes = {etree.QName(key).localname: value for key, value in element.attrib.items()}
        return parent.child(attributes, self.everywhere, self.log)

    def _walk(
        self, element: etree._Element, matrix: Matrix, style: Style, clip: Clip, name: str, used: tuple[str, ...], depth: int = 0
    ) -> None:
        kind = local_name(element)
        if kind in _NOT_DRAWN:
            return
        if kind not in _DRAWN:
            self.log.add("unsupported", f"「{kind}」という形は読めないので、抜けています。")
            return
        if depth > _MAX_DEPTH:
            self.log.add("broken", "入れ子が深すぎる部分は読めませんでした。")
            return
        try:
            matrix = multiply(matrix, parse_transform(element.get("transform")))
            style, own = self._style(element, style)
            if own.get("display") == "none":
                return
            clip = self._clip(own, matrix, clip)
            if kind == "g":
                self._group(element, matrix, style, clip, element.get("id") or name, used, depth)
            elif kind == "use":
                self._use(element, matrix, style, clip, name, used, depth)
            elif kind == "path":
                self._path(parse_path(element.get("d", "")), matrix, style, clip, name)
            elif kind == "rect":
                self._path(self._rect(element), matrix, style, clip, name)
            elif kind == "image":
                self._image(element, matrix, style, clip, name)
            else:
                self._text(element, matrix, style, clip, name)
        except ValueError:
            self.log.add("broken", f"「{name or kind}」の中に、読めない部品がありました。その部品は抜けています。")

    def _group(self, element, matrix: Matrix, style: Style, clip: Clip, name: str, used: tuple[str, ...], depth: int) -> None:
        children = list(element)
        texts = [e for e in children if local_name(e) == "text"]
        # 数式は「文字のまとまり」と「横棒の四角」が並んでいる。横棒は、最後の文字の一部として読む
        rules = [e for e in children if local_name(e) == "rect" and not e.get("transform")] if texts and len(texts[-1]) else []
        if rules:
            self.rules[texts[-1]] = rules
        for child in children:
            if child not in rules:
                self._walk(child, matrix, style, clip, name, used, depth + 1)
        if not texts and element.get("id", "").startswith("text_") and any(local_name(e) == "use" for e in element.iter()):
            self.log.add("outline", "文字が形になっている SVG なので、文字として直せません。文字のまま書き出した SVG を使ってください。")

    def _use(self, element, matrix: Matrix, style: Style, clip: Clip, name: str, used: tuple[str, ...], depth: int) -> None:
        target_id = next((element.get(key) for key in _HREFS if element.get(key)), "")
        target = self.ids.get(target_id[1:]) if target_id.startswith("#") else None
        if target is None or target_id in used:
            self.log.add("broken", "指す先の無い部品がありました。その部品は抜けています。")
            return
        shift = (1.0, 0.0, 0.0, 1.0, length(element.get("x", "0")), length(element.get("y", "0")))
        self._walk(target, multiply(matrix, shift), style, clip, name, (*used, target_id), depth + 1)

    def _rect(self, element) -> tuple[SubPath, ...]:
        x, y, w, h = (length(element.get(key, "0")) for key in ("x", "y", "width", "height"))
        if w <= 0 or h <= 0:
            return ()
        return (SubPath((x, y), (((x + w, y),), ((x + w, y + h),), ((x, y + h),)), True),)

    def _path(self, subpaths: tuple[SubPath, ...], matrix: Matrix, style: Style, clip: Clip, name: str) -> None:
        if not style.visible:
            return
        subpaths = transform_path(subpaths, matrix)
        fill, stroke = style.fill(self.log), style.stroke(scale_of(matrix), self.log)
        if fill and not any(_has_area(s) for s in subpaths):
            fill = None
        if not subpaths or (fill is None and stroke is None):
            return
        part = PathPart(name, subpaths, fill, stroke, style.get("fill-rule", "nonzero") == "evenodd")
        if not clip.empty:
            pieces = clip_path(part, clip.box)
            self.parts.extend(pieces)
            if pieces and clip.shapes:
                self.log.add("clip", "四角でない切り抜きは図形に使えないので、囲む四角で切りました。はみ出して見えることがあります。")

    def _image(self, element, matrix: Matrix, style: Style, clip: Clip, name: str) -> None:
        if not style.visible:
            return
        href = next((element.get(key) for key in _HREFS if element.get(key)), "")
        x, y, w, h = (length(element.get(key, "0")) for key in ("x", "y", "width", "height"))
        try:
            image, box = place(decode_data_uri(href), x, y, w, h, matrix)
        except ValueError as e:
            self.log.add("image", f"{e.args[0]}は読めないので、抜けています。")
            return
        if kept := cut(image, box, clip):
            self.parts.append(ImagePart(name, kept[1], to_png(kept[0]), style.opacity))

    def _text(self, element, matrix: Matrix, style: Style, clip: Clip, name: str) -> None:
        if not style.visible:
            return
        rules = self.rules.get(element, [])
        part = read_text(element, matrix, style, lambda e, parent: self._style(e, parent)[0], rules, name, self.log)
        if part is None:
            return
        x, y = part.origin
        b = clip.box
        if clip.empty or not (b[0] <= x <= b[2] and b[1] <= y <= b[3]):
            self.log.add("clip", f"枠の外にある文字「{part.text.strip()}」は、隠れているか一部だけ見えるものなので、入れていません。")
            return
        self.parts.append(part)

    def _clip(self, own: dict[str, str], matrix: Matrix, clip: Clip) -> Clip:
        text = own.get("clip-path", "none")
        if text == "none":
            return clip
        key = text.removeprefix("url(").removesuffix(")").strip("'\"")
        if (key, matrix) not in self.clips:
            self.clips[key, matrix] = self._clip_shape(key, matrix)
        shape = self.clips[key, matrix]
        if shape is None:
            self.log.add("clip", "読めない切り抜きがありました。枠の外の部分が見えることがあります。")
            return clip
        if not shape.subpaths:
            return replace(clip, box=(0.0, 0.0, 0.0, 0.0))
        box = as_box(shape.subpaths)
        return clip.within(box) if box else clip.within_shape(shape)

    def _clip_shape(self, key: str, matrix: Matrix) -> Shape | None:
        element = self.ids.get(key[1:]) if key.startswith("#") else None
        if element is None or local_name(element) != "clipPath" or element.get("clipPathUnits", "userSpaceOnUse") != "userSpaceOnUse":
            return None
        matrix = multiply(matrix, parse_transform(element.get("transform")))
        children = [e for e in element if local_name(e)]
        if len(children) != 1 or local_name(children[0]) not in ("rect", "path"):
            return None
        child = children[0]
        subpaths = self._rect(child) if local_name(child) == "rect" else parse_path(child.get("d", ""))
        matrix = multiply(matrix, parse_transform(child.get("transform")))
        rule = self._style(child, Style())[0].get("clip-rule", "nonzero")
        return Shape(transform_path(subpaths, matrix), rule == "evenodd")


def _has_area(subpath: SubPath) -> bool:
    points = polygon(subpath)
    x0, y0 = points[0]
    far = max(points, key=lambda p: abs(p[0] - x0) + abs(p[1] - y0))
    return any(abs((far[0] - x0) * (y - y0) - (far[1] - y0) * (x - x0)) > 1e-6 for x, y in points)

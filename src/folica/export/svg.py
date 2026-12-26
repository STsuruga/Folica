"""1 ページを SVG にする。線は線のまま。文字は、文字のままか、輪郭の形にする。"""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from pathlib import Path

from lxml import etree
from PySide6.QtCore import QBuffer, QIODevice, QPointF, QRectF, QSize, Qt
from PySide6.QtGui import QPainter, QPainterPath
from PySide6.QtSvg import QSvgGenerator
from PySide6.QtWidgets import QStyleOptionGraphicsItem

from folica.model.document import Document, Graph, Id, Item, Page, Text
from folica.model.geometry import PT_TO_MM
from folica.model.image_data import ImageError
from folica.ui.canvas.items import DASHES, create_item_graphics
from folica.ui.canvas.text_layout import measure_text_size_mm

from .files import ExportError, PreparedFile, check_target, label_for_sheet, save_all_checked, with_sheet_label

_SVG, _XLINK = "http://www.w3.org/2000/svg", "http://www.w3.org/1999/xlink"
_HREFS = ("href", f"{{{_XLINK}}}href")
_UNITS_PER_MM = 100  # Qt は紙の大きさを整数で受け取る
_SIZE_TOLERANCE_MM = 0.1
_DROPPED = ("metadata", "title", "desc")  # 日時や作った道具の名前。渡した相手に見える
_URL = re.compile(r"url\(\s*(['\"]?)#([^'\")]+)\1\s*\)")
_FOR_ALL = re.compile(r"\s*\*\s*\{([^{}]*)\}\s*")


class _ShapePainter(QPainter):
    """文字を、輪郭の形で描く。書体の無い PC でも、同じに見える。"""

    def drawText(self, point: QPointF, text: str) -> None:  # noqa: N802
        path = QPainterPath()
        path.setFillRule(Qt.FillRule.WindingFill)  # 重なった画が穴にならないように
        path.addText(point, self.font(), text)
        self.fillPath(path, self.pen().color())


def prepare_page_svg(
    page: Page,
    graph_svgs: Mapping[Id, bytes],
    target: Path,
    *,
    as_shapes: bool = False,
    sheet: str = "",
) -> PreparedFile:
    dest = Path(target)
    check_target(dest)
    try:
        data = build_page_svg(page, graph_svgs, as_shapes=as_shapes)
    except ExportError as exc:
        raise with_sheet_label(exc, sheet) from exc
    return PreparedFile(dest, data, lambda path, p=page: _verify(path, p), "SVG")


def write_page_svg(page: Page, graph_svgs: Mapping[Id, bytes], target: Path, *, as_shapes: bool = False) -> None:
    """graph_svgs は、隠していないグラフの item.id ごとの SVG。as_shapes なら文字を形にする(グラフの SVG も形にしたものを渡す)。"""
    save_all_checked((prepare_page_svg(page, graph_svgs, target, as_shapes=as_shapes),))


def write_pages_svg(
    pages: Sequence[Page],
    graph_svgs: Mapping[Id, bytes],
    targets: Sequence[Path],
    *,
    as_shapes: bool = False,
    doc: Document | None = None,
) -> None:
    """全部のシートの SVG を先に作ってから置く。どれか 1 枚でも作れなければ 1 つも書かない。"""
    if not pages or len(pages) != len(targets):
        raise ExportError("書き出すシートと保存先の数が合いません。")
    prepared = [
        prepare_page_svg(
            page,
            graph_svgs,
            target,
            as_shapes=as_shapes,
            sheet=label_for_sheet(doc, page) if doc is not None or len(pages) > 1 else "",
        )
        for page, target in zip(pages, targets, strict=True)
    ]
    save_all_checked(prepared)


def build_page_svg(page: Page, graph_svgs: Mapping[Id, bytes], *, as_shapes: bool = False) -> bytes:
    width, height = page.width / PT_TO_MM, page.height / PT_TO_MM
    root = etree.Element(f"{{{_SVG}}}svg", nsmap={None: _SVG, "xlink": _XLINK})
    for name, value in (("width", f"{page.width:g}mm"), ("height", f"{page.height:g}mm"), ("viewBox", f"0 0 {width:.6f} {height:.6f}"),
                        ("version", "1.1")):
        root.set(name, value)
    batch: list[Item] = []
    count = 0
    for item in (i for i in page.items if not i.hidden):
        if not isinstance(item, Graph):
            batch.append(item)
            continue
        if batch:
            root.append(_drawn(page, batch, as_shapes))
            batch = []
        count += 1
        root.append(_graph(item, graph_svgs.get(item.id), f"graph{count}"))
    if batch:
        root.append(_drawn(page, batch, as_shapes))
    etree.cleanup_namespaces(root)
    return etree.tostring(root, xml_declaration=True, encoding="UTF-8")


def _parse(data: bytes) -> etree._Element:
    return etree.fromstring(data, etree.XMLParser(resolve_entities=False, no_network=True, huge_tree=True, remove_comments=True))


def _tag(name: str) -> str:
    return f"{{{_SVG}}}{name}"


def _drawn(page: Page, items: Sequence[Item], as_shapes: bool) -> etree._Element:
    """続いた図形と文字を、画面と同じ描き方で描く。"""
    buffer = QBuffer()
    buffer.open(QIODevice.OpenModeFlag.WriteOnly)
    size = QSize(int(page.width * _UNITS_PER_MM) + 1, int(page.height * _UNITS_PER_MM) + 1)
    generator = QSvgGenerator()
    generator.setOutputDevice(buffer)
    generator.setSize(size)
    generator.setViewBox(QRectF(0, 0, size.width(), size.height()))
    painter = _ShapePainter() if as_shapes else QPainter()
    if not painter.begin(generator):
        raise ExportError("図形と文字を SVG に描けませんでした。もう一度書き出してください。")
    try:
        painter.scale(_UNITS_PER_MM, _UNITS_PER_MM)
        option = QStyleOptionGraphicsItem()
        for item in items:
            text_size = measure_text_size_mm(item.text) if isinstance(item, Text) else None
            painter.save()
            try:
                create_item_graphics(item, page, text_size=text_size).paint(painter, option, None)
            except ImageError as exc:
                raise ExportError(f"「{item.name}」: {exc}") from exc
            finally:
                painter.restore()
    finally:
        painter.end()
        buffer.close()
    drawn = _parse(bytes(buffer.data()))
    _fix_dashes(drawn)
    layer = etree.Element(_tag("g"), transform=f"scale({1 / (PT_TO_MM * _UNITS_PER_MM):.8f})")
    for child in drawn.findall(_tag("g")):
        layer.append(child)
    for group in [g for g in layer.iter(_tag("g")) if len(g) == 0]:  # Qt は、何も描かない所にも空のまとまりを書く
        group.getparent().remove(group)
    return layer


def _fix_dashes(drawn: etree._Element) -> None:
    """Qt は、点線の長さに線の太さを掛けずに書く。そのままだと、画面と違う間隔になる。

    Qt が直って掛けた値を書くようになったら、元の値と違うので、何もしない。
    """
    for element in drawn.iter(etree.Element):
        try:
            dashes = [float(v) for v in element.get("stroke-dasharray", "").split(",")]
            width = float(element.get("stroke-width", ""))
        except ValueError:
            continue
        if dashes in DASHES.values():
            element.set("stroke-dasharray", ",".join(f"{v * width:.6g}" for v in dashes))


def _graph(item: Graph, data: bytes | None, mark: str) -> etree._Element:
    failed = f"「{item.name}」を描けなかったので、書き出しませんでした。"
    if not data:
        raise ExportError(f"{failed}グラフの SVG がありません。")
    try:
        drawn = _parse(data)
        left, top, width, height = (float(v) for v in re.split(r"[\s,]+", drawn.get("viewBox", "").strip()))
    except (etree.XMLSyntaxError, ValueError) as exc:
        raise ExportError(f"{failed}グラフの SVG を読み取れませんでした。") from exc
    if drawn.tag != _tag("svg") or min(width, height) <= 0:
        raise ExportError(f"{failed}グラフの SVG を読み取れませんでした。")
    if any(abs(a * PT_TO_MM - b) > _SIZE_TOLERANCE_MM for a, b in ((width, item.w), (height, item.h))):
        raise ExportError(f"{failed}グラフの大きさが合いませんでした。")
    for element in [e for tag in _DROPPED for e in drawn.iter(f"{{*}}{tag}")]:
        element.getparent().remove(element)
    common = _take_common_style(drawn, failed)
    _rename(drawn, mark)
    outer = etree.Element(_tag("g"), id=mark, transform=f"translate({item.x / PT_TO_MM - left:.6f} {item.y / PT_TO_MM - top:.6f})")
    # 枠の外にはみ出した線が、隣の図形に重ならないようにする
    clip = etree.SubElement(etree.SubElement(outer, _tag("defs")), _tag("clipPath"), id=f"{mark}-frame")
    etree.SubElement(clip, _tag("rect"), x=f"{left:g}", y=f"{top:g}", width=f"{width:.6f}", height=f"{height:.6f}")
    inner = etree.SubElement(outer, _tag("g"), {"clip-path": f"url(#{mark}-frame)"})
    if common:
        inner.set("style", common)
    for child in list(drawn):
        inner.append(child)
    return outer


def _take_common_style(drawn: etree._Element, failed: str) -> str:
    """「全部に効く」決まりは、並べるとほかの絵にも効いてしまう。このグラフのまとまりの属性に移す。"""
    rules = []
    for style in list(drawn.iter(_tag("style"))):
        rule = _FOR_ALL.fullmatch(style.text or "")
        if rule is None:
            raise ExportError(f"{failed}グラフの SVG の書き方が、今の Folica に合いません。")
        rules.append(rule[1].strip().rstrip(";"))
        style.getparent().remove(style)
    return "; ".join(rules)


def _rename(drawn: etree._Element, mark: str) -> None:
    """同じ名前の部品が2つのグラフにあると、片方の形がもう片方に出る。グラフごとに違う名前にする。"""
    for element in drawn.iter(etree.Element):
        for name, value in element.attrib.items():
            if name == "id":
                element.set(name, f"{mark}-{value}")
            elif name in _HREFS and value.startswith("#"):
                element.set(name, f"#{mark}-{value[1:]}")
            elif "url(" in value:
                element.set(name, _URL.sub(rf"url(#{mark}-\2)", value))


def _verify(path: Path, page: Page) -> None:
    try:
        root = _parse(path.read_bytes())
    except etree.XMLSyntaxError as exc:
        raise ExportError("書き出した SVG を確認できませんでした。もう一度書き出してください。") from exc
    if (root.tag, root.get("width"), root.get("height")) != (_tag("svg"), f"{page.width:g}mm", f"{page.height:g}mm"):
        raise ExportError("書き出した SVG の大きさがシートと合いませんでした。もう一度書き出してください。")

"""Folica の不変データモデルと検証ロジック(PySide6 に依存しない)。"""

from __future__ import annotations

import math
import re
import uuid
from collections.abc import Mapping
from dataclasses import dataclass, field
from types import MappingProxyType
from typing import Literal

Id = str
DashStyle = Literal["solid", "dash", "dot"]
ScriptStyle = Literal["normal", "super", "sub"]
TextAlign = Literal["left", "center", "right"]
BoxKind = Literal["rect", "ellipse", "polygon"]
HeadShape = Literal["triangle", "stealth", "arrow", "diamond", "oval"]  # PowerPoint の矢じりの名前
HeadSize = Literal["s", "m", "l"]
PageKind = Literal["paper", "slide"]
LengthUnit = Literal["nm", "µm", "mm"]

DASH_STYLES: tuple[DashStyle, ...] = ("solid", "dash", "dot")
SCRIPT_STYLES: tuple[ScriptStyle, ...] = ("normal", "super", "sub")
TEXT_ALIGNS: tuple[TextAlign, ...] = ("left", "center", "right")
BOX_KINDS: tuple[BoxKind, ...] = ("rect", "ellipse", "polygon")
HEAD_SHAPES: tuple[HeadShape, ...] = ("triangle", "stealth", "arrow", "diamond", "oval")
HEAD_SIZES: tuple[HeadSize, ...] = ("s", "m", "l")
MIN_SIDES, MAX_SIDES = 3, 12
PAGE_KINDS: tuple[PageKind, ...] = ("paper", "slide")
LENGTH_UNITS: tuple[LengthUnit, ...] = ("nm", "µm", "mm")

MAX_PAGE_SIZE_MM = 5000.0

_COLOR_RE = re.compile(r"^#[0-9A-Fa-f]{6}$")


def new_id() -> Id:
    """短い一意な識別子を返す。"""
    return uuid.uuid4().hex[:8]


@dataclass(frozen=True)
class Stroke:
    color: str
    width_pt: float
    dash: DashStyle = "solid"


@dataclass(frozen=True)
class Head:
    """矢じり。付けるかどうかは、要素の head_start・head_end。"""

    shape: HeadShape = "triangle"
    size: HeadSize = "m"


@dataclass(frozen=True)
class Run:
    text: str
    script: ScriptStyle = "normal"
    italic: bool = False
    bold: bool = False


@dataclass(frozen=True)
class RichText:
    paragraphs: tuple[tuple[Run, ...], ...]
    font: str
    size_pt: float
    color: str
    align: TextAlign = "left"


@dataclass(frozen=True)
class Item:
    id: Id
    name: str
    group: Id | None = field(default=None, kw_only=True)
    locked: bool = field(default=False, kw_only=True)
    hidden: bool = field(default=False, kw_only=True)


@dataclass(frozen=True)
class Graph(Item):
    x: float
    y: float
    w: float
    h: float
    project: Id
    font_pt: float | None = None
    font: str | None = None
    keep_ratio: bool = False
    apart_from: Id | None = None  # 同期を切ったグラフだけが持つ。離れる前の project の番号(model/sync.py)


@dataclass(frozen=True)
class Text(Item):
    x: float
    y: float
    text: RichText
    number: bool = False


@dataclass(frozen=True)
class Box(Item):
    kind: BoxKind
    x: float
    y: float
    w: float
    h: float
    radius: float = 0.0
    fill: str | None = None
    stroke: Stroke | None = None
    text: RichText | None = None
    keep_ratio: bool = False
    opacity: float = 1.0  # 塗りの濃さ。線と中の文字には効かない
    corners: tuple[float, float, float, float] | None = None  # 左上・右上・右下・左下の丸み。違うときだけ
    sides: int = 6  # 多角形の角の数


@dataclass(frozen=True)
class Arrow(Item):
    x1: float
    y1: float
    x2: float
    y2: float
    from_id: Id | None = None
    to_id: Id | None = None
    stroke: Stroke = Stroke(color="#333333", width_pt=1.2)
    head_start: bool = False
    head_end: bool = True
    start_head: Head = Head()
    end_head: Head = Head()


@dataclass(frozen=True)
class Curve(Item):
    points: tuple[tuple[float, float], ...]
    closed: bool = False
    fill: str | None = None
    stroke: Stroke | None = Stroke(color="#1F77B4", width_pt=1.5)  # 線なしは、閉じた曲線だけ
    opacity: float = 1.0
    # 点ごとの方向線の先(点からの差)。入る側の x・y、出る側の x・y。None は、点をなめらかにつなぐだけの曲線
    handles: tuple[tuple[float, float, float, float], ...] | None = None
    head_start: bool = False  # 閉じた曲線では出さない
    head_end: bool = False
    start_head: Head = Head()
    end_head: Head = Head()


@dataclass(frozen=True)
class ImageFile:
    """置いた画像のファイルそのもの。書き換えない。

    Document の一覧ではなく要素が持つ。コピーや取り消しで、中身だけがはぐれることを無くすため。保存するときは、同じものを1つにまとめる。
    """

    file_name: str
    data: bytes = field(repr=False)
    px_w: int  # 向きを直した後の画素の数
    px_h: int


@dataclass(frozen=True)
class ScaleBar:
    per_pixel: float  # 元の画像の1画素の長さ
    length: float
    unit: LengthUnit = "µm"
    color: str = "#FFFFFF"
    font_pt: float = 8.0


@dataclass(frozen=True)
class Picture(Item):
    x: float
    y: float
    w: float
    h: float
    image: ImageFile
    crop: tuple[int, int, int, int] | None = None  # 残す所(左・上・右・下。元の画像の画素)
    brightness: float = 0.0  # -100〜100
    contrast: float = 0.0  # -100〜100
    clear_color: str | None = None  # この色に近い所を透明にする
    clear_range: float = 30.0
    bar: ScaleBar | None = None

    keep_ratio = True  # 画像は、いつも縦横の比を保つ


@dataclass(frozen=True)
class Margins:
    """シートの余白(mm)。物を置く目安で、書き出しには出ない。"""

    top: float = 0.0
    bottom: float = 0.0
    left: float = 0.0
    right: float = 0.0


NO_MARGINS = Margins()


def margins_problem(margins: Margins, width: float, height: float) -> str | None:
    """この大きさのシートで使えない理由。使えるなら None。"""
    if not all(math.isfinite(v) and v >= 0 for v in (margins.top, margins.bottom, margins.left, margins.right)):
        return "余白は 0 以上にしてください"
    if margins.left + margins.right >= width or margins.top + margins.bottom >= height:
        return "余白が大きすぎます"
    return None


@dataclass(frozen=True)
class Page:
    id: Id
    name: str
    width: float
    height: float
    kind: PageKind = "paper"
    items: tuple[Item, ...] = ()
    tab: Id | None = None  # 同じタブのシートで等しい番号。None は、自分の id がタブの番号
    margins: Margins = NO_MARGINS


@dataclass(frozen=True)
class Project:
    id: Id
    file_name: str
    data: bytes
    removed: bool = False  # データを抜いて保存したもの。data は空で、絵だけが残っている


@dataclass(frozen=True)
class Document:
    pages: tuple[Page, ...]
    projects: Mapping[Id, Project] = field(default_factory=lambda: MappingProxyType({}))

    def __post_init__(self) -> None:
        # 呼び出し元の dict が後で書き換えられても Document が変わらないよう複製して不変化する。
        object.__setattr__(self, "projects", MappingProxyType(dict(self.projects)))


def sheet_tab(page: Page) -> Id:
    """このシートのあるタブの番号。"""
    return page.tab or page.id


def default_document() -> Document:
    """論文用 2段幅の空ページを 1 枚持つ新しい Document を返す。"""
    page = Page(id=new_id(), name="論文用", width=180.0, height=100.0, kind="paper")
    return Document(pages=(page,))


def is_valid_color(value: object) -> bool:
    """値が #RRGGBB 形式の 16 進カラー文字列か判定する。"""
    return isinstance(value, str) and bool(_COLOR_RE.fullmatch(value))


def is_safe_project_id(value: object) -> bool:
    """プロジェクト ID が zip 内のファイル名として安全か判定する。"""
    if not isinstance(value, str) or not value or value == ".":
        return False
    if "/" in value or "\\" in value or ".." in value or ":" in value:
        return False
    return not any(ord(ch) < 32 or ord(ch) == 127 or 0xD800 <= ord(ch) <= 0xDFFF for ch in value)


def _require_finite(value: object, label: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        raise ValueError(f"{label}は有限の数値にしてください。")
    return float(value)


def _require_positive(value: object, label: str) -> None:
    num = _require_finite(value, label)
    if num <= 0:
        raise ValueError(f"{label}は 0 より大きい数値にしてください。")


def _require_non_negative(value: object, label: str) -> None:
    num = _require_finite(value, label)
    if num < 0:
        raise ValueError(f"{label}は 0 以上の数値にしてください。")


def _require_color(value: object, label: str) -> None:
    if not is_valid_color(value):
        raise ValueError(f"{label}は #RRGGBB 形式の色にしてください。")


def _validate_stroke(stroke: Stroke, label: str) -> None:
    if not isinstance(stroke, Stroke):
        raise ValueError(f"{label}の線の設定が不正です。")
    _require_color(stroke.color, f"{label}の線の色")
    _require_positive(stroke.width_pt, f"{label}の線の太さ")
    if stroke.dash not in DASH_STYLES:
        raise ValueError(f"{label}の線の種類が不正です。")


def _validate_rich_text(text: RichText, label: str) -> None:
    if not isinstance(text, RichText):
        raise ValueError(f"{label}の文字の設定が不正です。")
    if not isinstance(text.font, str):
        raise ValueError(f"{label}の書体名は文字列にしてください。")
    _require_positive(text.size_pt, f"{label}の文字の大きさ")
    _require_color(text.color, f"{label}の文字の色")
    if text.align not in TEXT_ALIGNS:
        raise ValueError(f"{label}の文字のそろえ方が不正です。")
    if not isinstance(text.paragraphs, tuple):
        raise ValueError(f"{label}の段落データは固定の並び(tuple)にしてください。")
    for p_idx, paragraph in enumerate(text.paragraphs):
        if not isinstance(paragraph, tuple):
            raise ValueError(f"{label}の段落 {p_idx + 1} が不正です。")
        for run in paragraph:
            if not isinstance(run, Run) or not isinstance(run.text, str):
                raise ValueError(f"{label}の段落 {p_idx + 1} に不正な文字データがあります。")
            if run.script not in SCRIPT_STYLES:
                raise ValueError(f"{label}の上付き・下付きの指定が不正です。")
            if not isinstance(run.italic, bool) or not isinstance(run.bold, bool):
                raise ValueError(f"{label}の太字・斜体の指定が不正です。")


def _validate_picture(item: Picture, label: str) -> None:
    _require_finite(item.x, f"{label}の左位置")
    _require_finite(item.y, f"{label}の上位置")
    _require_positive(item.w, f"{label}の幅")
    _require_positive(item.h, f"{label}の高さ")
    image = item.image
    if not isinstance(image, ImageFile) or not isinstance(image.file_name, str) or not isinstance(image.data, bytes) or not image.data:
        raise ValueError(f"{label}の画像の中身が不正です。")
    if any(isinstance(n, bool) or not isinstance(n, int) or n <= 0 for n in (image.px_w, image.px_h)):
        raise ValueError(f"{label}の画素の数が不正です。")
    if item.crop is not None:
        if not isinstance(item.crop, tuple) or len(item.crop) != 4 or any(isinstance(n, bool) or not isinstance(n, int) for n in item.crop):
            raise ValueError(f"{label}の切り抜きの範囲が不正です。")
        left, top, right, bottom = item.crop
        if not (0 <= left < right <= image.px_w and 0 <= top < bottom <= image.px_h):
            raise ValueError(f"{label}の切り抜きの範囲が、画像の外に出ています。")
    for value, name in ((item.brightness, "明るさ"), (item.contrast, "コントラスト")):
        if abs(_require_finite(value, f"{label}の{name}")) > 100:
            raise ValueError(f"{label}の{name}は -100 から 100 にしてください。")
    if item.clear_color is not None:
        _require_color(item.clear_color, f"{label}の消す色")
    _require_non_negative(item.clear_range, f"{label}の消す範囲")
    if item.bar is not None:
        if not isinstance(item.bar, ScaleBar) or item.bar.unit not in LENGTH_UNITS:
            raise ValueError(f"{label}のスケールバーの設定が不正です。")
        _require_positive(item.bar.per_pixel, f"{label}の1画素の長さ")
        _require_positive(item.bar.length, f"{label}のスケールバーの長さ")
        _require_positive(item.bar.font_pt, f"{label}のスケールバーの文字の大きさ")
        _require_color(item.bar.color, f"{label}のスケールバーの色")


def _validate_opacity(value: float, label: str) -> None:
    _require_non_negative(value, f"{label}の塗りの濃さ")
    if value > 1.0:
        raise ValueError(f"{label}の塗りの濃さは 1 までです。")


def _validate_heads(item: Arrow | Curve, label: str) -> None:
    if not isinstance(item.head_start, bool) or not isinstance(item.head_end, bool):
        raise ValueError(f"{label}の矢じりの指定が不正です。")
    for head in (item.start_head, item.end_head):
        if not isinstance(head, Head) or head.shape not in HEAD_SHAPES or head.size not in HEAD_SIZES:
            raise ValueError(f"{label}の矢じりの形が不正です。")


def _validate_item(
    item: Item,
    label: str,
    project_ids: set[Id],
    page_item_ids: set[Id],
) -> None:
    if not isinstance(item.name, str):
        raise ValueError(f"{label}の名前は文字列にしてください。")
    if item.group is not None and (not isinstance(item.group, str) or not item.group):
        raise ValueError(f"{label}のまとまり ID が不正です。")
    if not isinstance(item.locked, bool) or not isinstance(item.hidden, bool):
        raise ValueError(f"{label}のロック・非表示の指定が不正です。")

    if isinstance(item, Graph):
        _require_finite(item.x, f"{label}の左位置")
        _require_finite(item.y, f"{label}の上位置")
        _require_positive(item.w, f"{label}の幅")
        _require_positive(item.h, f"{label}の高さ")
        if item.apart_from is not None and (not is_safe_project_id(item.apart_from) or item.apart_from == item.project):
            raise ValueError(f"{label}の、同期の相手の番号が不正です。")
        if item.project not in project_ids:
            raise ValueError(f"{label}が指すグラフデータが見つかりません。グラフを入れ直してください。")
        if item.font_pt is not None:
            _require_positive(item.font_pt, f"{label}の文字の大きさ")
        if item.font is not None and not isinstance(item.font, str):
            raise ValueError(f"{label}の書体名は文字列にしてください。")
        if not isinstance(item.keep_ratio, bool):
            raise ValueError(f"{label}の縦横比の指定が不正です。")
    elif isinstance(item, Picture):
        _validate_picture(item, label)
    elif isinstance(item, Text):
        _require_finite(item.x, f"{label}の左位置")
        _require_finite(item.y, f"{label}の上位置")
        _validate_rich_text(item.text, label)
        if not isinstance(item.number, bool):
            raise ValueError(f"{label}の番号の指定が不正です。")
    elif isinstance(item, Box):
        if item.kind not in BOX_KINDS:
            raise ValueError(f"{label}の図形の種類が不正です。")
        _require_finite(item.x, f"{label}の左位置")
        _require_finite(item.y, f"{label}の上位置")
        _require_positive(item.w, f"{label}の幅")
        _require_positive(item.h, f"{label}の高さ")
        _require_non_negative(item.radius, f"{label}の角の丸み")
        if item.fill is not None:
            _require_color(item.fill, f"{label}の塗りの色")
        if item.stroke is not None:
            _validate_stroke(item.stroke, label)
        if item.text is not None:
            _validate_rich_text(item.text, label)
        if not isinstance(item.keep_ratio, bool):
            raise ValueError(f"{label}の縦横比の指定が不正です。")
        _validate_opacity(item.opacity, label)
        if item.corners is not None:
            if not isinstance(item.corners, tuple) or len(item.corners) != 4:
                raise ValueError(f"{label}の角の丸みは 4 つ必要です。")
            for corner in item.corners:
                _require_non_negative(corner, f"{label}の角の丸み")
        if not isinstance(item.sides, int) or isinstance(item.sides, bool) or not MIN_SIDES <= item.sides <= MAX_SIDES:
            raise ValueError(f"{label}の角の数は {MIN_SIDES}〜{MAX_SIDES} にしてください。")
    elif isinstance(item, Arrow):
        _require_finite(item.x1, f"{label}の始点の横位置")
        _require_finite(item.y1, f"{label}の始点の縦位置")
        _require_finite(item.x2, f"{label}の終点の横位置")
        _require_finite(item.y2, f"{label}の終点の縦位置")
        _validate_stroke(item.stroke, label)
        _validate_heads(item, label)
        for ref_name, ref_id in (("始点", item.from_id), ("終点", item.to_id)):
            if ref_id is not None:
                if ref_id == item.id:
                    raise ValueError(f"{label}の{ref_name}が自分自身につながっています。")
                if ref_id not in page_item_ids:
                    raise ValueError(f"{label}の{ref_name}がつながる相手が同じシート内に見つかりません。")
    elif isinstance(item, Curve):
        if not isinstance(item.points, tuple) or len(item.points) < 2:
            raise ValueError(f"{label}は 2 点以上の点が必要です。")
        for pt_idx, point in enumerate(item.points):
            if not isinstance(point, tuple) or len(point) != 2:
                raise ValueError(f"{label}の点 {pt_idx + 1} の形が不正です。")
            _require_finite(point[0], f"{label}の点 {pt_idx + 1} の横位置")
            _require_finite(point[1], f"{label}の点 {pt_idx + 1} の縦位置")
        if not isinstance(item.closed, bool):
            raise ValueError(f"{label}の閉じる指定が不正です。")
        if item.fill is not None:
            _require_color(item.fill, f"{label}の塗りの色")
        if item.stroke is not None:
            _validate_stroke(item.stroke, label)
        elif not item.closed:
            raise ValueError(f"{label}は閉じていないので、線が要ります。")
        _validate_opacity(item.opacity, label)
        _validate_heads(item, label)
        if item.handles is not None:
            if not isinstance(item.handles, tuple) or len(item.handles) != len(item.points):
                raise ValueError(f"{label}の方向線の数が、点の数と違います。")
            for handle in item.handles:
                if not isinstance(handle, tuple) or len(handle) != 4:
                    raise ValueError(f"{label}の方向線は、点ごとに 4 つの数が必要です。")
                for value in handle:
                    _require_finite(value, f"{label}の方向線")
    else:
        raise ValueError(f"{label}は対応していない種類の要素です。")


def validate_document(doc: Document) -> None:
    """Document の整合性を検証し、不正があれば分かりやすい日本語の ValueError を送出する。"""
    if not isinstance(doc, Document):
        raise ValueError("文書データが不正です。")
    if not isinstance(doc.pages, tuple) or len(doc.pages) == 0:
        raise ValueError("シートが 1 枚もありません。シートを 1 枚以上用意してください。")

    seen_project_ids: set[Id] = set()
    for key, project in doc.projects.items():
        if not isinstance(project, Project):
            raise ValueError(f"グラフデータ「{key}」の形が不正です。")
        if not is_safe_project_id(key) or not is_safe_project_id(project.id):
            raise ValueError(f"グラフデータ ID「{project.id}」にファイル名として使えない文字が含まれています。")
        if key != project.id:
            raise ValueError(f"グラフデータの管理キー「{key}」と ID「{project.id}」が一致していません。")
        if project.id in seen_project_ids:
            raise ValueError(f"グラフデータ ID「{project.id}」が重複しています。")
        if not isinstance(project.file_name, str):
            raise ValueError(f"グラフデータ「{project.id}」のファイル名が不正です。")
        if not isinstance(project.data, bytes):
            raise ValueError(f"グラフデータ「{project.id}」のファイルの中身が正しくありません。")
        if project.removed and project.data:
            raise ValueError(f"グラフデータ「{project.id}」は、抜いたはずの中身が残っています。")
        seen_project_ids.add(project.id)

    seen_page_ids: set[Id] = set()
    first_sheets: dict[Id, Page] = {}
    last_tab: Id | None = None
    seen_item_ids: set[Id] = set()
    for page_idx, page in enumerate(doc.pages):
        if not isinstance(page, Page):
            raise ValueError(f"{page_idx + 1} 枚目のシートデータが不正です。")
        if not isinstance(page.id, str) or not page.id:
            raise ValueError(f"{page_idx + 1} 枚目のシート ID が空です。")
        if page.id in seen_page_ids:
            raise ValueError(f"シート ID「{page.id}」が重複しています。")
        seen_page_ids.add(page.id)

        page_label = f"シート「{page.name}」"
        if not isinstance(page.name, str):
            raise ValueError(f"{page_idx + 1} 枚目のシート名は文字列にしてください。")
        _require_positive(page.width, f"{page_label}の幅")
        _require_positive(page.height, f"{page_label}の高さ")
        if max(page.width, page.height) > MAX_PAGE_SIZE_MM:
            raise ValueError(f"{page_label}が大きすぎます。{MAX_PAGE_SIZE_MM:g} mm までにしてください。")
        if not isinstance(page.margins, Margins) or any(
                isinstance(v, bool) or not isinstance(v, (int, float)) for v in vars(page.margins).values()):
            raise ValueError(f"{page_label}の余白が不正です。")
        if (problem := margins_problem(page.margins, page.width, page.height)) is not None:
            raise ValueError(f"{page_label}の{problem}。")
        if page.kind not in PAGE_KINDS:
            raise ValueError(f"{page_label}の種類が不正です。")
        if not isinstance(page.items, tuple):
            raise ValueError(f"{page_label}の要素一覧が不正です。")
        if page.tab is not None and (not isinstance(page.tab, str) or not page.tab):
            raise ValueError(f"{page_label}のタブの指定が不正です。")
        tab = sheet_tab(page)
        first = first_sheets.setdefault(tab, page)
        if first is not page:
            if tab != last_tab:
                raise ValueError(f"{page_label}と同じタブのシートが、離れて並んでいます。")
            if (first.name, first.width, first.height, first.kind, first.margins) != (
                    page.name, page.width, page.height, page.kind, page.margins):
                raise ValueError(f"{page_label}と同じタブのシートの、名前か大きさがそろっていません。")
        last_tab = tab

        page_item_ids: set[Id] = set()
        for item in page.items:
            if not isinstance(item, Item):
                raise ValueError(f"{page_label}に不正な要素が含まれています。")
            if not isinstance(item.id, str) or not item.id:
                raise ValueError(f"{page_label}に ID が空の要素があります。")
            if item.id in seen_item_ids:
                raise ValueError(f"要素 ID「{item.id}」が重複しています。")
            seen_item_ids.add(item.id)
            page_item_ids.add(item.id)

        for item in page.items:
            label = f"{page_label}の要素「{item.name}」({item.id})"
            _validate_item(item, label, seen_project_ids, page_item_ids)

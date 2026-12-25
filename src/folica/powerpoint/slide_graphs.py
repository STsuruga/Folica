"""開いている資料から、目印の付いたグラフを探す。資料は変えない。"""

from collections.abc import Iterator, Mapping
from dataclasses import dataclass
from typing import Any

from folica.model.document import Graph, Id
from folica.model.geometry import PT_TO_MM
from folica.powerpoint.fit import Frame, fit
from folica.powerpoint.office import GRAPHIC, GROUP, PICTURE, items

EDITS_ARE_LOST = "PowerPoint でグラフの中(文字・色・線など)を直していると、その直しは消えます。"
LOOKS_ARE_LOST = "PowerPoint でグラフに付けた影・切り抜き・色の直しは消えます。"
_LINK, _LAST_SIMPLE = 7, 6  # 押したときの動作の種類。1〜6 は「次のスライドへ」など


@dataclass(frozen=True)
class Place:
    """どの資料の、どのスライドの、どの図形か。leaf_id は、まとまりの中にあるときの、目印の付いた部品。"""

    deck: str
    slide_id: int
    shape_id: int
    leaf_id: int | None = None


@dataclass(frozen=True)
class Found:
    """スライドにあったグラフ1つ。位置と大きさは、回す前の枠(mm)。warnings は、替える前に見せる文。

    blocked があれば替えられない(その理由)。
    """

    place: Place
    graph_id: Id
    deck_name: str
    slide_number: int
    x: float
    y: float
    w: float
    h: float
    rotation: float
    as_picture: bool
    in_group: bool
    warnings: tuple[str, ...]
    blocked: str | None = None


def frame_of(shape: Any) -> Frame:
    return Frame(shape.Left, shape.Top, shape.Width, shape.Height, shape.Rotation)


def body(shape: Any, marks: Mapping[str, Any]) -> Any:
    """グラフの大きさそのものの部品。

    まとまりの枠は使えない。文字がグラフの外へはみ出すと、PowerPoint は、それも囲む大きさに枠を広げるため。
    目印の付いたいちばん奥の部品は、いつもグラフの大きさで作ってある。
    """
    if shape.Type != GROUP:
        return shape
    return next((leaf for leaf in items(shape.GroupItems) if mark_in(leaf.Name, marks) is not None), shape)


def deck_trouble(app: Any, deck: Any) -> str | None:
    """この資料を変えられない理由。"""
    if any(w.Presentation.FullName == deck.FullName for w in items(app.SlideShowWindows)):
        return "スライドショーの途中です。終わらせてから、やり直してください。"
    if deck.Final:
        return "「最終版」になっている資料です。PowerPoint で「編集する」を押してから、やり直してください。"
    if deck.ReadOnly:
        return "読み取り専用で開いている資料です。別の名前で保存してから、やり直してください。"
    return None


def search(app: Any, graphs: Mapping[str, Graph]) -> Iterator[Found]:
    """graphs は、目印とグラフ。"""
    for deck in items(app.Presentations):
        trouble = deck_trouble(app, deck)
        for slide in items(deck.Slides):
            yield from _on_slide(deck, slide, graphs, trouble)


def _on_slide(deck: Any, slide: Any, graphs: Mapping[str, Graph], trouble: str | None) -> Iterator[Found]:
    for shape in items(slide.Shapes):
        mark, kind = mark_in(shape.Name, graphs), shape.Type
        if mark is not None:
            yield _found(deck, slide, shape, None, body(shape, {mark: 0}), graphs[mark], trouble)
        elif kind == GROUP:
            for leaf in items(shape.GroupItems):
                mark = mark_in(leaf.Name, graphs)
                if mark is not None:
                    yield _found(deck, slide, shape, leaf, leaf, graphs[mark], trouble)


def mark_in(name: str, marks: Mapping[str, Any]) -> str | None:
    """名前の終わりの [目印]。"""
    head, _, tail = name.rpartition("[")
    return tail[:-1] if (head or name[:1] == "[") and tail.endswith("]") and tail[:-1] in marks else None


def _found(deck: Any, slide: Any, shape: Any, leaf: Any, seen: Any, graph: Graph, trouble: str | None) -> Found:
    kind, frame = (shape if leaf is None else leaf).Type, frame_of(seen)
    as_picture = kind in (PICTURE, GRAPHIC)
    if trouble is None and leaf is None and kind != GROUP and not as_picture:
        trouble = "グラフがばらばらになっているので、替えられません。古いグラフを消して、Folica からコピーし直してください。"
    if trouble is None and leaf is not None and (shape.Rotation or shape.HorizontalFlip or shape.VerticalFlip):
        trouble = "回すか裏返したまとまりの中にあるので、替えられません。PowerPoint でまとまりを解除してから、やり直してください。"
    warnings = [LOOKS_ARE_LOST if as_picture else EDITS_ARE_LOST]
    placed, changed = fit(frame, graph.w, graph.h)
    if changed:
        warnings.append(tall_text(frame, placed))
    if trouble is None:
        warnings += _what_is_lost(slide, shape, leaf, as_picture)
    return Found(
        Place(deck.FullName, slide.SlideID, shape.Id, None if leaf is None else leaf.Id),
        graph.id,
        deck.Name,
        slide.SlideIndex,
        *(v * PT_TO_MM for v in (frame.left, frame.top, frame.width, frame.height)),
        frame.rotation,
        as_picture,
        leaf is not None,
        tuple(warnings),
        trouble,
    )


def tall_text(old: Frame, new: Frame) -> str:
    heights = f"{old.height * PT_TO_MM:.1f} mm から {new.height * PT_TO_MM:.1f} mm"
    return f"縦と横の比が、スライドのグラフと違います。左上と幅を合わせるので、高さが {heights} になります。"


def _what_is_lost(slide: Any, shape: Any, leaf: Any, as_picture: bool) -> Iterator[str]:
    if leaf is None and not as_picture:
        count = sum(1 for _c, _end, other in joints(slide) if other.Child and other.ParentGroup.Id == shape.Id)
        if count:
            yield f"グラフの中の文字につながった矢印が {count} か所あります。矢印の位置は残りますが、つながりは外れます。"
    if any(shape.Id in (e.Shape.Id, e.Timing.TriggerShape.Id) for q in items(slide.TimeLine.InteractiveSequences) for e in items(q)):
        yield "「図形を押したら始まる動き」は残りません。替えた後に付け直してください。"
    pressed = shape if leaf is None else leaf
    if as_picture and any(pressed.ActionSettings(i).Action > _LINK for i in (1, 2)):
        yield "グラフを押したときの動作(マクロなど)は残りません。替えた後に付け直してください。"


def joints(slide: Any) -> Iterator[tuple[Any, str, Any]]:
    """外側にある矢印の、つながっている端。(矢印, "Begin" か "End", 相手)"""
    for shape in items(slide.Shapes):
        if shape.Connector:
            for end in ("Begin", "End"):
                if getattr(shape.ConnectorFormat, end + "Connected"):
                    yield shape, end, getattr(shape.ConnectorFormat, end + "ConnectedShape")


def copy_press(old: Any, new: Any) -> None:
    """「図」を押したときのリンクを写す。まとまりには、PowerPoint の決まりで付けられない。"""
    for i in (1, 2):
        before, after = old.ActionSettings(i), new.ActionSettings(i)
        if before.Action == _LINK:
            for part in ("Address", "SubAddress", "ScreenTip"):
                value = getattr(before.Hyperlink, part)
                if value:
                    setattr(after.Hyperlink, part, value)
        elif 0 < before.Action <= _LAST_SIMPLE:
            after.Action = before.Action

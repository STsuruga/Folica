"""スライドのグラフ1つを替える。新しいものを置いて確かめてから、最後に古いものを消す。

途中で失敗したら、足したものを消して元に戻す。まとまりの中のグラフは、まとまりの写しの中で替えて、写しごと入れ替える
(元のまとまりは、写しが正しくできたと確かめるまで触らない)。
"""

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from folica.powerpoint.fit import fit, near
from folica.powerpoint.office import GRAPHIC, GROUP, PICTURE, items, patiently
from folica.powerpoint.output import PowerPointError
from folica.powerpoint.slide_graphs import body, copy_press, frame_of, joints, mark_in, tall_text

UNGROUP_FIRST = (
    "ほかのものとのまとまりを、同じ形に作り直せません。何も変えていません。PowerPoint でまとまりを解除してから、やり直してください。"
)
SEARCH_AGAIN = "スライドのグラフが見つかりません。消したか、動かした後かもしれません。もう一度探してください。"
_UNTOUCHED = "新しいグラフを正しく置けませんでした。スライドは元のままです。もう一度やり直してください。"
_NO_MOVES = "グラフの動き(アニメーション)を写せませんでした。スライドは元のままです。動きを外してから、やり直してください。"
_LEFTOVER = "途中で失敗し、足したものを片付けられませんでした。PowerPoint の「元に戻す」で、入れ替える前に戻してください。"
_SEND_BACKWARD, _FLIP_H, _FLIP_V = 3, 0, 1


@dataclass(frozen=True)
class Fresh:
    """貼るもの。paste は、スライドに貼って、できた図形を返す。大きさは pt。"""

    mark: str
    width: float
    height: float
    paste: Callable[[Any], Any]


def swap(slide: Any, shape_id: int, leaf_id: int | None, fresh: Fresh) -> tuple[str, ...]:
    """返り値は、知らせる文。失敗したら PowerPointError(スライドは元のまま)。"""
    return _Swap(slide, fresh).run(shape_id, leaf_id)


class _Swap:
    def __init__(self, slide: Any, fresh: Fresh):
        self.slide, self.fresh = slide, fresh
        self.mine: set[int] = set()  # 自分が足した、外側の図形
        self.repairs: list[Callable[[], None]] = []
        self.notices: list[str] = []

    def run(self, shape_id: int, leaf_id: int | None) -> tuple[str, ...]:
        old = next((s for s in items(self.slide.Shapes) if s.Id == shape_id), None)
        if old is None:
            raise PowerPointError(SEARCH_AGAIN)
        before = self._order()
        moves = self._moves()
        try:
            if leaf_id is None:
                new = self._alone(old)
            else:
                new = self._grouped(old, leaf_id)
            self._put_above(new, old)
            self._copy_moves(old, new)
            if self._order() != [i for b in before for i in ((b, new.Id) if b == old.Id else (b,))]:
                raise PowerPointError(_UNTOUCHED)
            new_id = new.Id
            old.Delete()
        except BaseException as e:
            self._put_back(before, e)
            raise
        if self._moves() != [(new_id if i == shape_id else i, *rest) for i, *rest in moves]:
            self.notices.append("グラフの動き(アニメーション)の順や始め方が、変わったかもしれません。確かめてください。")
        return tuple(self.notices)

    def _order(self) -> list[int]:
        return [s.Id for s in items(self.slide.Shapes)]

    def _put_back(self, before: list[int], error: BaseException) -> None:
        try:
            for repair in reversed(self.repairs):
                patiently(repair)
            for shape in [s for s in patiently(lambda: list(items(self.slide.Shapes))) if s.Id in self.mine]:
                patiently(shape.Delete)
            clean = patiently(self._order) == before
        except Exception:
            clean = False
        if not clean:
            raise PowerPointError(_LEFTOVER) from error

    def _paste(self) -> Any:
        new = self.fresh.paste(self.slide)
        self.mine.add(new.Id)
        if mark_in(new.Name, {self.fresh.mark: 0}) is None:
            raise PowerPointError(_UNTOUCHED)
        return new

    def _alone(self, old: Any) -> Any:
        if mark_in(old.Name, {self.fresh.mark: 0}) is None or old.Type not in (GROUP, GRAPHIC, PICTURE):
            raise PowerPointError(SEARCH_AGAIN)
        new = self._paste()
        self._settle(old, new)
        if old.Type != GROUP:
            self._rejoin({old.Id: new})
        return new

    def _settle(self, old: Any, new: Any) -> None:
        """大きさ・向き・代替テキストなどを、古いものに合わせる。"""
        marks = {self.fresh.mark: 0}
        was, now = frame_of(body(old, marks)), body(new, marks)
        want, changed = fit(was, self.fresh.width, self.fresh.height)
        if changed:
            self.notices.append(tall_text(was, want))
        new.LockAspectRatio = 0
        wide, high = new.Width * want.width / now.Width, new.Height * want.height / now.Height
        new.Width, new.Height = wide, high
        if old.HorizontalFlip:
            new.Flip(_FLIP_H)
        if old.VerticalFlip:
            new.Flip(_FLIP_V)
        new.Rotation = old.Rotation
        new.Left, new.Top = new.Left + want.left - now.Left, new.Top + want.top - now.Top
        if not near(frame_of(now), want):
            raise PowerPointError(_UNTOUCHED)
        if old.Type != GROUP:
            copy_press(old, new)
        _Traits(old).give(new)

    def _put_above(self, new: Any, old: Any) -> None:
        order = self._order()
        for _ in range(order.index(new.Id) - order.index(old.Id) - 1):
            new.ZOrder(_SEND_BACKWARD)

    # 動き(アニメーション)

    def _moves(self) -> list[tuple]:
        """(図形, 種類, 消える動きか, 始め方, 長さ, 遅れ)の並び。"""
        effects = items(self.slide.TimeLine.MainSequence)
        return [(e.Shape.Id, e.EffectType, e.Exit, e.Timing.TriggerType, e.Timing.Duration, e.Timing.TriggerDelayTime) for e in effects]

    def _copy_moves(self, old: Any, new: Any) -> None:
        sequence = self.slide.TimeLine.MainSequence
        count = [m[0] for m in self._moves()].count(old.Id)
        if not count:
            return
        old.PickupAnimation()
        new.ApplyAnimation()
        for i in range(count):
            ids = [m[0] for m in self._moves()]
            mine, theirs = _where(ids, new.Id), _where(ids, old.Id)
            if len(mine) < count:
                raise PowerPointError(_NO_MOVES)
            sequence(mine[i]).MoveTo(theirs[i])
        # 「押したら始まる動き」も、ただの動きとして写ってしまう。余りは消す
        for i in reversed(_where([m[0] for m in self._moves()], new.Id)[count:]):
            sequence(i).Delete()

    # つながった矢印

    def _rejoin(self, others: dict[int, Any]) -> None:
        for arrow, end, other in list(joints(self.slide)):
            if other.Id in others and arrow.Id not in self.mine:
                join, site = getattr(arrow.ConnectorFormat, end + "Connect"), getattr(arrow.ConnectorFormat, end + "ConnectionSite")
                self.repairs.append(lambda join=join, other=other, site=site: join(other, site))
                join(others[other.Id], site)

    # まとまりの中

    def _grouped(self, old: Any, leaf_id: int) -> Any:
        if old.Type != GROUP:
            raise PowerPointError(SEARCH_AGAIN)
        leaves = list(items(old.GroupItems))
        ids = [s.Id for s in leaves]
        if leaf_id not in ids or mark_in(leaves[ids.index(leaf_id)].Name, {self.fresh.mark: 0}) is None:
            raise PowerPointError(SEARCH_AGAIN)
        if _has_effect(leaves[ids.index(leaf_id)]):
            raise PowerPointError(UNGROUP_FIRST)  # まとまりに付けた影は、部品にも付いて見える。解除すると部品ごとの影に変わる
        copied = old.Duplicate()(1)
        self.mine.add(copied.Id)
        shift = copied.Left - old.Left, copied.Top - old.Top
        twins = [s.Id for s in items(copied.GroupItems)]
        if len(twins) != len(ids):
            raise PowerPointError(UNGROUP_FIRST)
        new, gone = self._rebuild(copied, twins[ids.index(leaf_id)])
        new.Left, new.Top = new.Left - shift[0], new.Top - shift[1]
        _Traits(old).give(new)
        kept = {s.Id: s for s in items(new.GroupItems)}
        pairs = [(a, kept.get(i)) for a, i in zip(leaves, twins, strict=True) if i not in gone]
        for before, after in pairs:
            if after is not None and after.Name != before.Name:
                after.Name = before.Name  # 名前を付けていない図形は、写すと番号が変わる
        in_place = [i if i in twins else None for i in kept]
        start = next(i for i, twin in enumerate(twins) if twin in gone)
        want = [*twins[:start], *[None] * in_place.count(None), *(i for i in twins[start:] if i not in gone)]
        if in_place != want or any(b is None or not _same(a, b) for a, b in pairs):
            raise PowerPointError(UNGROUP_FIRST)
        self._rejoin({a.Id: b for a, b in pairs})
        return new

    def _rebuild(self, group: Any, leaf_id: int) -> tuple[Any, set[int]]:
        """まとまりを1段ずつ解き、グラフを替えて、同じ順にまとめ直す。(できたもの, 消した部品)を返す。"""
        if group.Rotation or group.HorizontalFlip or group.VerticalFlip:
            raise PowerPointError(UNGROUP_FIRST)  # 解除すると、向きが部品に移ってしまう
        traits = _Traits(group)
        members = list(items(group.Ungroup()))
        ids = [s.Id for s in members]
        self.mine.update(ids)
        at, inside = next((i, _leaf_ids(s)) for i, s in enumerate(members) if leaf_id in _leaf_ids(s))
        piece = members[at]
        if mark_in(piece.Name, {self.fresh.mark: 0}) is not None and piece.Type in (GROUP, GRAPHIC, PICTURE):
            new, gone = self._paste(), inside
            self._settle(piece, new)
            self._put_above(new, piece)
            piece.Delete()
        elif piece.Type == GROUP:
            new, gone = self._rebuild(piece, leaf_id)
        else:
            raise PowerPointError(UNGROUP_FIRST)  # グラフのまとまりが、もう無い
        ids[at] = new.Id
        order = self._order()
        again = self.slide.Shapes.Range([order.index(i) + 1 for i in ids]).Group()
        self.mine.add(again.Id)
        traits.give(again)
        return again, gone


class _Traits:
    """見た目ではない、図形に付いた情報。"""

    def __init__(self, shape: Any):
        self.values = {name: getattr(shape, name) for name in ("Name", "Title", "AlternativeText", "Visible", "LockAspectRatio")}
        self.decorative = getattr(shape, "Decorative", 0)

    def give(self, shape: Any) -> None:
        for name, value in self.values.items():
            setattr(shape, name, value)
        if self.decorative:
            shape.Decorative = self.decorative


def _where(ids: list[int], wanted: int) -> list[int]:
    return [i + 1 for i, found in enumerate(ids) if found == wanted]


def _leaf_ids(shape: Any) -> set[int]:
    return {s.Id for s in items(shape.GroupItems)} if shape.Type == GROUP else {shape.Id}


def _has_effect(shape: Any) -> bool:
    return bool(shape.Shadow.Visible or shape.Glow.Radius > 0 or shape.SoftEdge.Type or shape.Reflection.Type)


def _same(a: Any, b: Any) -> bool:
    ends = ("BeginConnected", "EndConnected") if a.Connector else ()
    return (
        (a.Name, a.Type) == (b.Name, b.Type)
        and near(frame_of(a), frame_of(b))
        and all(getattr(a.ConnectorFormat, e) == getattr(b.ConnectorFormat, e) for e in ends)
    )


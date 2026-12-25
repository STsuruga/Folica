"""画面から呼ぶ入口。スライドに貼ったグラフを探す(find_graphs)、替える(replace_graphs)。

どちらも数秒かかることがある。画面を止めないように、裏で呼んでよい(Qt は使っていない)。
資料は保存しない。保存するかどうかは、ユーザーが PowerPoint で決める。
"""

from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from folica.model.document import Graph, Id, Page
from folica.powerpoint import clipboard
from folica.powerpoint.clip_format import pack
from folica.powerpoint.clipboard import ClipboardError
from folica.powerpoint.item_shapes import PT
from folica.powerpoint.mark import graph_mark
from folica.powerpoint.office import explain, is_busy, items, running_powerpoint
from folica.powerpoint.output import PowerPointError
from folica.powerpoint.page_shapes import build_page, summarize
from folica.powerpoint.parts import Notice
from folica.powerpoint.slide_graphs import Found, deck_trouble, search
from folica.powerpoint.swap import SEARCH_AGAIN, Fresh, swap

_NONE = "開いている資料に、Folica から貼ったグラフが見つかりません。グラフを貼った資料を PowerPoint で開いてから、やり直してください。"
_PROTECTED = "保護された表示の資料は調べていません。PowerPoint で「編集を有効にする」を押してから、やり直してください。"
_CLIPBOARD_IS_LOST = "今コピーしてあるもの(Office などでコピーしたもの)は、グラフを替えると貼り付けられなくなります。"
_CLIPBOARD_WAS_LOST = "前にコピーしてあったものは、元に戻せませんでした。要るときは、コピーし直してください。"
_INTERRUPTED = "途中でほかのものがコピーされたので、やめました。スライドは元のままです。もう一度やり直してください。"


@dataclass(frozen=True)
class Search:
    """found は、資料・スライド・奥からの順。notices は、一覧と一緒に、替える前に見せる文。"""

    found: tuple[Found, ...]
    notices: tuple[str, ...]


@dataclass(frozen=True)
class Failed:
    target: Found
    reason: str


@dataclass(frozen=True)
class Swapped:
    """替えたもの、替えられなかったもの(スライドは元のまま)、知らせ。どれも画面に出す。"""

    done: tuple[Found, ...]
    failed: tuple[Failed, ...]
    notices: tuple[Notice, ...]


def find_graphs(page: Page, ids: Collection[Id] | None = None) -> Search:
    """開いている資料すべてから、page のグラフを探す。1つも無ければ PowerPointError。"""
    graphs = {graph_mark(i.id): i for i in page.items if isinstance(i, Graph) and (ids is None or i.id in ids)}
    if not graphs:
        raise PowerPointError("このページにグラフがありません。グラフを置いてから、やり直してください。")
    with running_powerpoint() as app:
        found = tuple(search(app, graphs))
        protected = app.ProtectedViewWindows.Count > 0
    if not found:
        raise PowerPointError(f"{_NONE}{_PROTECTED}" if protected else _NONE)
    notices = [_PROTECTED] if protected else []
    try:
        if not clipboard.can_put_back():
            notices.append(_CLIPBOARD_IS_LOST)
    except ClipboardError as e:
        raise PowerPointError(str(e)) from e
    return Search(found, tuple(notices))


def replace_graphs(
    page: Page, graphs: Mapping[Id, bytes], targets: Sequence[Found], *, previews: Mapping[Id, bytes] | None = None
) -> Swapped:
    """find_graphs が返したもののうち、ユーザーが選んだものを替える。graphs と previews は copy_page と同じ。

    1つずつ替え、失敗したものは元のままにして次へ進む。資料ごとに、PowerPoint の「元に戻す」1回で全部戻る。
    """
    notices: list[Notice] = []
    packages: dict[tuple[Id, bool], bytes] = {}
    reasons: dict[tuple[Id, bool], str] = {}
    for key in dict.fromkeys((t.graph_id, t.as_picture) for t in targets if t.blocked is None):
        shapes = build_page(page, graphs, {key[0]}, as_picture=key[1], previews=previews)
        if shapes.count:
            packages[key] = pack(shapes)
            notices += shapes.notices
        else:
            hidden = "このグラフは、Folica のページで隠れているか、消えています。出してから、やり直してください。"
            reasons[key] = shapes.skipped[0].reason if shapes.skipped else hidden
    failed = [Failed(t, t.blocked or reasons[t.graph_id, t.as_picture]) for t in targets if (t.graph_id, t.as_picture) not in packages]
    ready = [t for t in targets if t.blocked is None and (t.graph_id, t.as_picture) in packages]
    failed += [Failed(t, t.blocked) for t in targets if t.blocked is not None and (t.graph_id, t.as_picture) in packages]
    done: list[Found] = []
    if ready:
        sizes = {i.id: (i.w * PT, i.h * PT) for i in page.items if isinstance(i, Graph)}
        with running_powerpoint() as app, _Lent(packages) as lent:
            for target in sorted(ready, key=lambda t: t.place.deck):
                new_deck = not done or done[-1].place.deck != target.place.deck
                try:
                    said = _one(app, target, lent, sizes[target.graph_id], new_deck)
                except PowerPointError as e:
                    failed.append(Failed(target, str(e)))
                except Exception as e:
                    if not hasattr(e, "hresult"):
                        raise
                    failed.append(Failed(target, explain(e) if is_busy(e) else f"{explain(e)}スライドは元のままです。"))
                else:
                    done.append(target)
                    notices += [Notice("replace", text) for text in said]
        notices += lent.notices
    return Swapped(tuple(done), tuple(failed), summarize(notices))


def _one(app: Any, target: Found, lent: "_Lent", size: tuple[float, float], new_deck: bool) -> tuple[str, ...]:
    place = target.place
    deck = next((d for d in items(app.Presentations) if d.FullName == place.deck), None)
    slide = next((s for s in items(deck.Slides) if s.SlideID == place.slide_id), None) if deck is not None else None
    if slide is None:
        raise PowerPointError(SEARCH_AGAIN)
    trouble = deck_trouble(app, deck)
    if trouble:
        raise PowerPointError(trouble)
    if new_deck:
        app.StartNewUndoEntry()  # 前にユーザーがしたことと、一緒に戻らないようにする
    fresh = Fresh(graph_mark(target.graph_id), *size, lambda s: lent.paste(s, (target.graph_id, target.as_picture)))
    return swap(slide, place.shape_id, place.leaf_id, fresh)


class _Lent:
    """クリップボードを借りる。最後に、前の中身を戻す。"""

    def __init__(self, packages: Mapping[tuple[Id, bool], bytes]):
        self.packages = packages
        self.notices: list[Notice] = []
        self.on_board: tuple[Id, bool] | None = None
        self.ours: int | None = None

    def __enter__(self) -> "_Lent":
        try:
            self.kept = clipboard.remember()
        except ClipboardError as e:
            raise PowerPointError(str(e)) from e
        return self

    def paste(self, slide: Any, key: tuple[Id, bool]) -> Any:
        try:
            if self.ours is not None and not clipboard.is_still(self.ours):
                raise PowerPointError(_INTERRUPTED)
            if self.on_board != key:
                self.ours = clipboard.put_shapes(self.packages[key])
                self.on_board = key
        except ClipboardError as e:
            raise PowerPointError(f"{e}スライドは元のままです。") from e
        return slide.Shapes.Paste()(1)

    def __exit__(self, *_error: object) -> None:
        if self.ours is None:
            return
        try:
            back = clipboard.put_back(self.kept, self.ours)
        except ClipboardError:
            back = False
            self.kept = clipboard.Kept({}, False)
        if back and self.kept.complete:
            return
        if not self.kept.complete:
            self.notices.append(Notice("clipboard", _CLIPBOARD_WAS_LOST))

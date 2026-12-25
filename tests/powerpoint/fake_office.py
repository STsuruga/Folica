"""作り物の PowerPoint。本物で測った決まりのうち、入れ替えに関わるものだけをまねる。

まねた決まり: まとまりの中は末端の部品だけが見える。解除すると中のまとまりが出てくる。写しは右下に 12 pt ずれる。
まとめたものは、いちばん手前のものの所に来る。消した図形の動きと、つながりは無くなる。
"""

import copy
from itertools import count
from types import SimpleNamespace

GROUP, BOX, CONNECTOR, GRAPHIC = 6, 1, 1, 28


class ComError(Exception):
    def __init__(self, hresult: int = -1):
        super().__init__(hresult)
        self.hresult = hresult


class List(list):
    """1から数える並び。"""

    def __call__(self, i):
        if not 1 <= i <= len(self):
            raise ComError
        return self[i - 1]

    @property
    def Count(self):
        return len(self)


class Shape:
    _ids = count(100)

    def __init__(self, name, left=0.0, top=0.0, width=10.0, height=10.0, kind=BOX, children=()):
        self.Id, self.Name, self.Type, self.children = next(self._ids), name, kind, list(children)
        self.frame = [left, top, width, height]
        self.Rotation, self.HorizontalFlip, self.VerticalFlip = 0.0, 0, 0
        self.Title = self.AlternativeText = ""
        self.Visible, self.LockAspectRatio, self.Decorative, self.Connector = -1, 0, 0, 0
        self.Shadow, self.Glow = SimpleNamespace(Visible=0), SimpleNamespace(Radius=0.0)
        self.SoftEdge, self.Reflection = SimpleNamespace(Type=0), SimpleNamespace(Type=0)
        self.presses = [SimpleNamespace(Action=0, Hyperlink=Link()) for _ in range(2)]
        for press in self.presses:
            press.Hyperlink.press = press
        self.slide = self.parent = None
        for child in self.children:
            child.parent = self

    def leaves(self):
        return [leaf for c in self.children for leaf in c.leaves()] if self.Type == GROUP else [self]

    def top(self):
        return self.parent.top() if self.parent else self

    def bounds(self):
        if self.Type != GROUP:
            return self.frame
        boxes = [c.bounds() for c in self.children]
        left, top = min(b[0] for b in boxes), min(b[1] for b in boxes)
        return [left, top, max(b[0] + b[2] for b in boxes) - left, max(b[1] + b[3] for b in boxes) - top]

    def _change(self, i, value):
        old = self.bounds()
        new = [*old[:i], value, *old[i + 1 :]]
        for leaf in self.leaves():
            f = leaf.frame
            for axis in (0, 1):
                scale = new[axis + 2] / old[axis + 2]
                f[axis], f[axis + 2] = new[axis] + (f[axis] - old[axis]) * scale, f[axis + 2] * scale

    Left = property(lambda s: s.bounds()[0], lambda s, v: s._change(0, v))
    Top = property(lambda s: s.bounds()[1], lambda s, v: s._change(1, v))
    Width = property(lambda s: s.bounds()[2], lambda s, v: s._change(2, v))
    Height = property(lambda s: s.bounds()[3], lambda s, v: s._change(3, v))
    Child = property(lambda s: -1 if s.parent else 0)
    ParentGroup = property(lambda s: s.top())

    @property
    def GroupItems(self):
        if self.Type != GROUP:
            raise ComError
        return List(self.leaves())

    def ActionSettings(self, i):
        return self.presses[i - 1]

    def Flip(self, way):
        name = "VerticalFlip" if way else "HorizontalFlip"
        setattr(self, name, 0 if getattr(self, name) else -1)

    def ZOrder(self, way):
        shapes = self.slide.Shapes
        i = shapes.index(self)
        assert way == 3 and i > 0
        shapes[i - 1], shapes[i] = shapes[i], shapes[i - 1]

    def Delete(self):
        self.slide.Shapes.remove(self)
        gone = {id(leaf) for leaf in self.leaves()}
        main = self.slide.TimeLine.MainSequence
        main[:] = [e for e in main if e.Shape is not self]
        for shape in self.slide.Shapes:
            for leaf in shape.leaves():
                if leaf.Connector:
                    leaf.ConnectorFormat.forget(gone)

    def Duplicate(self):
        slide, self.slide = self.slide, None
        effects = [e for e in slide.TimeLine.MainSequence if e.Shape is self]
        old = self.leaves()
        inside = {id(leaf) for leaf in old}
        ends = [(leaf, leaf.ConnectorFormat.ends) for leaf in old if leaf.Connector]
        for leaf, joined in ends:
            leaf.ConnectorFormat.ends = {}
            leaf.kept = {k: (old.index(o), site) for k, (o, site) in joined.items() if id(o) in inside}
        twin = copy.deepcopy(self)
        self.slide = slide
        for leaf, joined in ends:
            leaf.ConnectorFormat.ends = joined
        new = twin.leaves()
        for leaf in new:
            if leaf.Connector:
                leaf.ConnectorFormat.ends = {k: (new[i], site) for k, (i, site) in leaf.kept.items()}
        stack = [twin]
        while stack:
            shape = stack.pop()
            shape.Id = next(self._ids)
            if shape.Name.startswith("Group "):  # 自動で付いた名前は、番号が変わる
                shape.Name = f"Group {shape.Id}"
            stack += shape.children
        slide.add(twin)
        for leaf in twin.leaves():
            leaf.frame[:2] = leaf.frame[0] + 12, leaf.frame[1] + 12
        for e in effects:
            slide.TimeLine.MainSequence.append(effect(twin, e))
        return List([twin])

    def Ungroup(self):
        if self.Type != GROUP:
            raise ComError
        shapes = self.slide.Shapes
        i = shapes.index(self)
        shapes[i : i + 1] = self.children
        main = self.slide.TimeLine.MainSequence
        main[:] = [e for e in main if e.Shape is not self]
        for child in self.children:
            child.parent, child.slide = None, self.slide
        return List(self.children)

    def PickupAnimation(self):
        self.slide.picked = [e for e in [*self.slide.TimeLine.MainSequence, *self.slide.pressed()] if e.Shape is self]

    def ApplyAnimation(self):
        self.slide.TimeLine.MainSequence.extend(effect(self, e) for e in self.slide.picked)


class Link:
    """住所を入れると、押したときの動作がリンクになる。"""

    def __init__(self):
        self.__dict__.update(Address="", SubAddress="", ScreenTip="")

    def __setattr__(self, name, value):
        self.__dict__[name] = value
        if name == "Address" and value:
            self.press.Action = 7


class Joints:
    def __init__(self):
        self.ends = {}

    def forget(self, gone):
        self.ends = {k: v for k, v in self.ends.items() if id(v[0]) not in gone}

    def BeginConnect(self, shape, site):
        self.ends["Begin"] = (shape, site)

    def EndConnect(self, shape, site):
        self.ends["End"] = (shape, site)

    BeginConnected = property(lambda s: -1 if "Begin" in s.ends else 0)
    EndConnected = property(lambda s: -1 if "End" in s.ends else 0)
    BeginConnectedShape = property(lambda s: s.ends["Begin"][0])
    EndConnectedShape = property(lambda s: s.ends["End"][0])
    BeginConnectionSite = property(lambda s: s.ends["Begin"][1])
    EndConnectionSite = property(lambda s: s.ends["End"][1])


def connector(name, start=None, end=None):
    shape = Shape(name)
    shape.Connector, shape.ConnectorFormat = -1, Joints()
    if start:
        shape.ConnectorFormat.BeginConnect(start, 1)
    if end:
        shape.ConnectorFormat.EndConnect(end, 3)
    return shape


class Effect(SimpleNamespace):
    def MoveTo(self, i):
        self.line.remove(self)
        self.line.insert(i - 1, self)

    def Delete(self):
        self.line.remove(self)


def effect(shape, like=None, kind=10, start=1, press=None):
    timing = SimpleNamespace(TriggerType=start, Duration=0.5, TriggerDelayTime=0.0, TriggerShape=press)
    if like is not None:
        kind, timing = like.EffectType, SimpleNamespace(**{**vars(like.Timing), "TriggerShape": None})
    return Effect(Shape=shape, EffectType=kind, Exit=0, Timing=timing)


class Line(List):
    def append(self, item):
        item.line = self
        super().append(item)

    def extend(self, more):
        for item in list(more):
            self.append(item)


class Shapes(List):
    def __init__(self, slide):
        super().__init__()
        self.slide, self.board = slide, None

    def Paste(self):
        shape = self.slide.deck.app.paste()
        self.slide.add(shape)
        return List([shape])

    def Range(self, numbers):
        chosen = sorted(numbers)

        def group():
            members = [self[i - 1] for i in chosen]
            made = Shape("Group", kind=GROUP, children=members)
            made.slide = self.slide
            place = chosen[-1] - len(chosen)
            for m in members:
                self.remove(m)
            self.insert(place, made)
            return made

        return SimpleNamespace(Group=group)


class Slide:
    _ids = count(256)

    def __init__(self, *shapes):
        self.SlideID, self.SlideIndex, self.deck, self.picked = next(self._ids), 0, None, []
        self.Shapes = Shapes(self)
        self.TimeLine = SimpleNamespace(MainSequence=Line(), InteractiveSequences=List())
        for shape in shapes:
            self.add(shape)

    def add(self, shape):
        shape.slide = self
        self.Shapes.append(shape)

    def pressed(self):
        return [e for line in self.TimeLine.InteractiveSequences for e in line]


class Deck(SimpleNamespace):
    def __init__(self, name, *slides, **more):
        super().__init__(**{"Name": name, "FullName": f"/{name}", "Slides": List(slides), "ReadOnly": 0, "Final": False, **more})
        for i, slide in enumerate(slides):
            slide.deck, slide.SlideIndex = self, i + 1


class App:
    def __init__(self, *decks):
        self.Presentations, self.SlideShowWindows = List(decks), List()
        self.ProtectedViewWindows, self.undo_entries, self.paste = List(), 0, None
        for deck in decks:
            deck.app = self

    def StartNewUndoEntry(self):
        self.undo_entries += 1


def snapshot(slide):
    """見た目と、つながり・動きの全部。失敗した後に、元と同じかを比べる。"""
    leaves = [leaf for s in slide.Shapes for leaf in s.leaves()]
    return (
        [(s.Id, s.Name, s.Type, s.Rotation, s.AlternativeText) for s in slide.Shapes],
        [(e.Id, e.Name, *(round(v, 6) for v in e.frame)) for e in leaves],
        [{k: (o.Id, site) for k, (o, site) in e.ConnectorFormat.ends.items()} for e in leaves if e.Connector],
        [(e.Shape.Id, e.EffectType, e.Timing.TriggerType) for e in slide.TimeLine.MainSequence],
    )

"""入れ替えのテストで使う、作り物のページとスライド。"""

from fake_office import GRAPHIC, GROUP, Shape, Slide, connector, effect
from helpers import svg

from folica.model import document as dm
from folica.model.geometry import PT_TO_MM
from folica.powerpoint.mark import graph_mark

W, H = 100 * PT_TO_MM, 50 * PT_TO_MM
LINE = '<path d="M 10 10 L 30 30" style="stroke: #000000"/>'
MARK = graph_mark("g1")
SVGS = {"g1": svg(LINE), "g2": svg(LINE)}


def page(*ids, w=W, h=H, **more):
    graphs = tuple(dm.Graph(i, "見せない名前", 0, 0, w, h, project="x", **more) for i in ids or ("g1",))
    return dm.Page("p", "p", 200.0, 100.0, items=graphs)


def old_graph(name="g1", left=100.0, top=60.0, width=100.0, height=50.0, spill=0.0, picture=False):
    mark = graph_mark(name)
    if picture:
        return Shape(f"グラフ [{mark}]", left, top, width, height, GRAPHIC)
    parts = [Shape(f"patch_1 [{mark}]", left, top, width, height), Shape("text_1", left + 5, top + 5, width + spill, 5)]
    return Shape(f"グラフ [{mark}]", kind=GROUP, children=parts)


def nested():
    """外 ⊃ (札、内 ⊃ (ラベル、グラフ、中の矢印)、丸)。外から、札とグラフの中へ矢印がつながる。"""
    label, tag, dot = Shape("ラベル", 90, 50), Shape("札", 80, 40), Shape("丸", 210, 120)
    graph, far = old_graph(), Shape("遠い箱", 400, 5)
    inner = Shape("内", kind=GROUP, children=[label, graph, connector("中の矢印", label, dot)])
    inner.AlternativeText = "内の説明"
    outer = Shape("外", kind=GROUP, children=[tag, inner, dot])
    outer.AlternativeText = "外の説明"
    slide = Slide(Shape("奥"), outer, far, connector("外の矢印", far, tag))
    slide.TimeLine.MainSequence.append(effect(outer, kind=5))
    return slide

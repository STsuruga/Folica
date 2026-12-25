from contextlib import contextmanager
from types import SimpleNamespace

import pytest
from fake_office import GRAPHIC, App, Shape
from replace_cases import old_graph

from folica.powerpoint import clipboard, replace
from folica.powerpoint.mark import graph_mark


@pytest.fixture
def office(monkeypatch):
    """作り物の PowerPoint につなぐ。貼ると、線が3本のグラフができる。"""

    def use(*decks, spill=0.0, size=(100.0, 50.0), **app_more):
        app = App(*decks)
        vars(app).update(app_more)
        board = SimpleNamespace(count=0, kept=clipboard.Kept({13: "前の文字"}, True), back=[], whole=True)

        def put(package):
            board.count += 1
            board.package = package
            return board.count

        def paste():
            text = board.package
            name = "g1" if graph_mark("g1").encode() in text else "g2"
            if text.startswith(b"picture"):
                return Shape(f"グラフ [{graph_mark(name)}]", 0, 0, *size, GRAPHIC)
            new = old_graph(name, 0, 0, *size, spill=spill)
            new.children.append(Shape("line_new", 10, 10, 5, 5))
            new.children[-1].parent = new
            return new

        app.paste = paste
        monkeypatch.setattr(clipboard, "remember", lambda: board.kept)
        monkeypatch.setattr(clipboard, "can_put_back", lambda: board.whole)
        monkeypatch.setattr(clipboard, "put_shapes", put)
        monkeypatch.setattr(clipboard, "is_still", lambda ours: ours == board.count)
        monkeypatch.setattr(clipboard, "put_back", lambda kept, ours: board.back.append((kept, ours)) or ours == board.count)
        monkeypatch.setattr(replace, "pack", lambda shapes: (b"picture" if shapes.media else b"") + "".join(shapes.shapes).encode())

        @contextmanager
        def running():
            yield app

        monkeypatch.setattr(replace, "running_powerpoint", running)
        app.board = board
        return app

    return use

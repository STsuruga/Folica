"""最初から入っている部品の絵。Folica のために描いたもの(PySide6 に依存しない)。"""

from __future__ import annotations

from functools import lru_cache

from folica.model.document import Document

from . import equipment, glassware, materials, molecules


@lru_cache(maxsize=1)
def built_in_sets() -> tuple[tuple[str, Document], ...]:
    """(部品集の名前, 中身)。1ページが1つの部品。"""
    return tuple(
        (name, Document(pages=tuple(make() for make in module.PARTS)))
        for name, module in (
            ("化学: ガラス器具", glassware), ("化学: 装置", equipment), ("化学: 分子", molecules), ("化学: 材料と記号", materials),
        )
    )

"""グラフの名前を、重ならないようにする(PySide6 に依存しない)。

増やしたグラフは「名前 (2つ目)」。「(2)」にしないのは、「XRD (111)」のような、もとの名前の数字と区別できないため。
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Sequence
from dataclasses import replace

from folica.model.document import Document, Graph, Id, Item

_ORDINAL = re.compile(r"^(.*\S) \((\d{1,6})つ目\)$", re.DOTALL)


def split_ordinal(name: str) -> tuple[str, int]:
    """「名前 (2つ目)」を ("名前", 2) に分ける。番号が無ければ 1。"""
    found = _ORDINAL.match(name)
    return (found[1], int(found[2])) if found and int(found[2]) >= 2 else (name, 1)


def numbered(base: str, number: int) -> str:
    return base if number < 2 else f"{base} ({number}つ目)"


def name_copies(existing: Iterable[Item], added: Sequence[Item]) -> tuple[Item, ...]:
    """added のグラフのうち、同じシートの existing や互いに名前が重なるものに、番号を付ける。"""
    taken = {item.name.casefold() for item in existing if isinstance(item, Graph)}
    named: list[Item] = []
    for item in added:
        if isinstance(item, Graph):
            if item.name.casefold() in taken:
                base, number = split_ordinal(item.name)[0], 2
                while numbered(base, number).casefold() in taken:
                    number += 1
                item = replace(item, name=numbered(base, number))
            taken.add(item.name.casefold())
        named.append(item)
    return tuple(named)


def own_names(doc: Document) -> dict[Id, str]:
    """中身ごとの名前。同じ中身を使うグラフがいくつもあれば、番号のいちばん小さいもの。"""
    names: dict[Id, str] = {}
    for page in doc.pages:
        for item in page.items:
            if isinstance(item, Graph):
                old = names.get(item.project)
                if old is None or split_ordinal(item.name)[1] < split_ordinal(old)[1]:
                    names[item.project] = item.name
    return names

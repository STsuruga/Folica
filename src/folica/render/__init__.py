"""グラフ描画の共通インターフェース。FakeRenderer はここからは公開しない。"""

from folica.render.base import GraphRenderer, RenderRequest, RenderResult

__all__ = [
    "GraphRenderer",
    "RenderRequest",
    "RenderResult",
]

"""キャンバス上の道具。ここに書いた道具だけが、左の道具バーとキーから使える。"""

from .arrow import ArrowTool
from .base import CanvasTool
from .curve import CurveTool
from .direct import DirectTool
from .graph import GraphTool
from .image import ImageTool
from .select import SelectTool
from .shape import EllipseTool, PolygonTool, RectTool
from .text import TextTool

TOOL_CLASSES: dict[str, type[CanvasTool]] = {
    "select": SelectTool,
    "direct": DirectTool,
    "graph": GraphTool,
    "text": TextTool,
    "arrow": ArrowTool,
    "rect": RectTool,
    "ellipse": EllipseTool,
    "polygon": PolygonTool,
    "curve": CurveTool,
    "image": ImageTool,
}

__all__ = [
    "TOOL_CLASSES",
    "ArrowTool",
    "CanvasTool",
    "CurveTool",
    "DirectTool",
    "EllipseTool",
    "GraphTool",
    "ImageTool",
    "PolygonTool",
    "RectTool",
    "SelectTool",
    "TextTool",
]

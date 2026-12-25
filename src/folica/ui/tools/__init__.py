"""キャンバス上の道具。ここに書いた道具だけが、左の道具バーとキーから使える。"""

from .arrow import ArrowTool
from .base import CanvasTool
from .select import SelectTool
from .shape import EllipseTool, RectTool
from .text import TextTool

TOOL_CLASSES: dict[str, type[CanvasTool]] = {
    "select": SelectTool,
    "text": TextTool,
    "arrow": ArrowTool,
    "rect": RectTool,
    "ellipse": EllipseTool,
}

__all__ = ["TOOL_CLASSES", "ArrowTool", "CanvasTool", "EllipseTool", "RectTool", "SelectTool", "TextTool"]

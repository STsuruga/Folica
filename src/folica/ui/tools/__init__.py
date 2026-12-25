"""キャンバス上の道具。ここに書いた道具だけが、左の道具バーとキーから使える。"""

from .base import CanvasTool
from .select import SelectTool

TOOL_CLASSES: dict[str, type[CanvasTool]] = {
    "select": SelectTool,
}

__all__ = ["TOOL_CLASSES", "CanvasTool", "SelectTool"]

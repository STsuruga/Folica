"""新しいグラフを、スライドの古いグラフの所にどう置くか。長さは pt。"""

import math
from dataclasses import dataclass, replace

_SAME_RATIO = 0.005


@dataclass(frozen=True)
class Frame:
    """回す前の枠と、真ん中を中心に時計回りに回した角度(PowerPoint の持ち方)。"""

    left: float
    top: float
    width: float
    height: float
    rotation: float = 0.0


def fit(old: Frame, width: float, height: float) -> tuple[Frame, bool]:
    """(置く枠, 高さを変えたか)。縦横の比が違えば、ゆがめずに、左上の角と幅を古いものに合わせる。"""
    ratio = height / width
    if old.width <= 0 or old.height <= 0:
        return replace(old, width=width, height=height), True
    if abs(old.height / old.width / ratio - 1) < _SAME_RATIO:
        return old, False
    tall = old.width * ratio
    # 回っているときも、見えている左上の角が動かないようにする
    angle, grow = math.radians(old.rotation), (tall - old.height) / 2
    middle_x = old.left + old.width / 2 - math.sin(angle) * grow
    middle_y = old.top + old.height / 2 + math.cos(angle) * grow
    return Frame(middle_x - old.width / 2, middle_y - tall / 2, old.width, tall, old.rotation), True


def near(a: Frame, b: Frame, slack: float = 0.1) -> bool:
    turned = abs((a.rotation - b.rotation + 180) % 360 - 180)
    return turned < slack and all(
        abs(x - y) < slack for x, y in ((a.left, b.left), (a.top, b.top), (a.width, b.width), (a.height, b.height))
    )

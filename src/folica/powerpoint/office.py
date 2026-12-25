"""動いている PowerPoint につなぐ。つなぎ始めと終わりは、呼んだ側のスレッドで済ませる。"""

import ctypes
import gc
import sys
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from typing import Any

from folica.powerpoint.output import PowerPointError

GROUP, PICTURE, GRAPHIC = 6, 13, 28  # 図形の種類。GRAPHIC は SVG の図
_APARTMENT = 2  # 画面を持つスレッドと同じ始め方
_BUSY = {-2147418111, -2147417846}  # 窓が開いている、文字を打っている途中など
_NOT_RUNNING = "PowerPoint が動いていません。グラフを貼った資料を PowerPoint で開いてから、やり直してください。"
_ASLEEP = "PowerPoint が返事をしません。PowerPoint で開いている小さな窓を閉じてから、やり直してください。"


@contextmanager
def running_powerpoint() -> Iterator[Any]:
    """動いている PowerPoint。新しく起動はしない。PowerPoint が断ったときの理由は、画面に出せる文にする。"""
    if sys.platform != "win32":
        raise PowerPointError("PowerPoint とのやりとりは、Windows だけで使えます。")
    import pythoncom
    import pywintypes
    from win32com.client import dynamic

    # pythoncom の CoInitialize と CoUninitialize は、呼んだ側が始めた分まで終わらせることがあるので使わない
    ole = ctypes.windll.ole32
    started = ole.CoInitializeEx(None, _APARTMENT) in (0, 1)
    try:
        try:
            found = pythoncom.GetActiveObject(pywintypes.IID("PowerPoint.Application"))
            app = dynamic.Dispatch(found.QueryInterface(pythoncom.IID_IDispatch))
        except pywintypes.com_error as e:
            raise PowerPointError(_NOT_RUNNING) from e
        found = None
        try:
            yield app
        except pywintypes.com_error as e:
            raise PowerPointError(explain(e)) from e
    finally:
        # 終える前に手放さないと、PowerPoint が閉じられなくなることがある
        app = found = None
        gc.collect()
        if started:
            ole.CoUninitialize()


def is_busy(error: BaseException) -> bool:
    return getattr(error, "hresult", None) in _BUSY


def explain(error: BaseException) -> str:
    if is_busy(error):
        return _ASLEEP
    return "PowerPoint の中で、途中でうまくいかなくなりました。資料を開いたまま、もう一度やり直してください。"


def patiently(action: Callable[[], Any], seconds: float = 5.0) -> Any:
    """PowerPoint が手を離せない間、少し待ってやり直す。"""
    end = time.monotonic() + seconds
    while True:
        try:
            return action()
        except Exception as e:
            if not is_busy(e) or time.monotonic() > end:
                raise
            time.sleep(0.1)


def items(collection: Any) -> Iterator[Any]:
    """PowerPoint の並び(1から数える)。"""
    return (collection(i + 1) for i in range(collection.Count))

"""グラフを描く人の共通インターフェース。画面側はこれだけを知り、仮の絵か Graphica かを知らない。"""

from __future__ import annotations

from dataclasses import dataclass

from PySide6.QtCore import QObject, Signal

from folica.model.document import Id, Project


@dataclass(frozen=True)
class RenderRequest:
    """グラフ描画の依頼内容(不変)。"""

    item_id: Id
    project: Project
    width: float
    height: float
    font_pt: float | None
    font: str | None


@dataclass(frozen=True)
class RenderResult:
    """グラフ描画の結果(不変)。image は PNG 300 dpi、frames はグラフ左上からの mm。"""

    request: RenderRequest
    image: bytes
    pdf: bytes | None
    frames: tuple[tuple[float, float, float, float], ...]
    notice: str | None = None  # 絵は出たが、使う人に知らせること
    graphica: str = ""  # 描いた Graphica の版


class GraphRenderer(QObject):
    """非同期にグラフを描くクラスの土台。"""

    rendered = Signal(object)  # RenderResult
    failed = Signal(object, str)  # RenderRequest, 理由
    pdf_ready = Signal(object, bytes)  # RenderRequest, PDF
    pdf_failed = Signal(object, str)  # RenderRequest, 理由
    pdf_notice = Signal(object, str)  # RenderRequest, 使う人に知らせること。pdf_ready の直前に送る

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)

    def request(self, request: RenderRequest) -> None:
        """描画を依頼してすぐ戻る。終わったら rendered または failed を送る。"""
        raise NotImplementedError

    def request_pdf(self, request: RenderRequest) -> None:
        """手の空いたときに PDF を作ってもらう。できたら pdf_ready、だめなら pdf_failed。"""
        self.pdf_failed.emit(request, "グラフの PDF を作れません。")

    def close(self) -> None:
        """窓を閉じるときに呼ぶ。裏で動かしているものがあれば止める。"""

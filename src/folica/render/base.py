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


NO_DATA = "データを抜いて保存したファイルなので、描き直せません。元のファイルで直してください。"


@dataclass(frozen=True)
class SvgResult:
    """data が空なら失敗で、reason に理由。as_shapes は、文字を輪郭の形にしたもの(「図」として貼るとき)。"""

    request: RenderRequest
    as_shapes: bool
    data: bytes
    reason: str = ""
    notice: str | None = None


class GraphRenderer(QObject):
    """非同期にグラフを描くクラスの土台。"""

    rendered = Signal(object)  # RenderResult
    failed = Signal(object, str)  # RenderRequest, 理由
    pdf_ready = Signal(object, bytes)  # RenderRequest, PDF
    pdf_failed = Signal(object, str)  # RenderRequest, 理由
    svg_done = Signal(object)  # SvgResult。成功でも失敗でも、頼み1つに1回
    pdf_notice = Signal(object, str)  # RenderRequest, 使う人に知らせること。pdf_ready の直前に送る

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)

    def request(self, request: RenderRequest) -> None:
        """描画を依頼してすぐ戻る。終わったら rendered または failed を送る。"""
        raise NotImplementedError

    def request_pdf(self, request: RenderRequest) -> None:
        """手の空いたときに PDF を作ってもらう。できたら pdf_ready、だめなら pdf_failed。"""
        self.pdf_failed.emit(request, "グラフの PDF を作れません。")

    def request_svg(self, request: RenderRequest, as_shapes: bool) -> None:
        """SVG を作ってもらう。PDF と違い、後から来た別の頼みで捨てない。返事は svg_done。"""
        self.svg_done.emit(SvgResult(request, as_shapes, b"", "グラフの SVG を作れません。"))

    def cancel_svgs(self) -> None:
        """まだ描いていない SVG の頼みを捨てる。返事は来ない。"""

    def close(self) -> None:
        """窓を閉じるときに呼ぶ。裏で動かしているものがあれば止める。"""

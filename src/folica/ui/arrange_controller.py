"""そろえる帯・図の上の印・中身の変更をつなぐ。"""

from __future__ import annotations

from typing import TYPE_CHECKING

from PySide6.QtCore import QObject

from folica.model.arrange import (
    AlignOp,
    ArrangePlan,
    apply_arrange,
    has_graph_unit,
    plan_arrange,
    selection_units,
    unit_bounds,
    unit_label,
)
from folica.model.document import NO_MARGINS, Page
from folica.model.geometry import Rect
from folica.model.templates import TEMPLATES, TemplateError, apply_template

if TYPE_CHECKING:
    from .main_window import MainWindow


class ArrangeController(QObject):
    """帯のボタンと印を受けて、予告・実行・基準の表示を行う。"""

    def __init__(self, window: MainWindow) -> None:
        super().__init__(window)
        self._window = window
        self._bar = window.align_bar
        self._view = window.canvas_view
        self._bar.align_clicked.connect(lambda op, _label: self.run(op))
        self._bar.align_hovered.connect(self.preview)
        self._bar.align_hover_ended.connect(self.clear_preview)
        self._bar.keep_first_changed.connect(lambda _checked: self.sync())
        self._bar.to_page_changed.connect(lambda _checked: self.sync())
        self._bar.use_frames_changed.connect(lambda _checked: self.sync())
        self._view.page_previewed.connect(self._sync_basis)
        self._view.text_editor.active_changed.connect(lambda _active: self.sync())
        self._view.active_tool_changed.connect(lambda _name: self.sync())

    @property
    def _ungrouped(self) -> bool:
        return self._view.active_tool_name == "direct"

    def _plan(self, op: AlignOp) -> ArrangePlan | None:
        page = self._window.shown_page
        return plan_arrange(
            page, self._view.selected_ids, op, to_page=self._bar.to_page, use_frames=self._bar.use_frames,
            graph_frames=self._view.graph_frames(page), text_sizes=self._view.measure_page_text_sizes(page),
            ungrouped=self._ungrouped, keep_first=self._bar.keep_first,
        )

    def preview(self, op: AlignOp) -> None:
        """押したらどう動くかを図の上に出す。中身は変えない。"""
        plan = self._plan(op)
        if plan is None:
            self.clear_preview()
        else:
            self._view.overlay_layer.set_arrange_preview(plan.targets, plan.line)

    def clear_preview(self) -> None:
        """予告を消す。"""
        self._view.overlay_layer.clear_arrange_preview()

    def sync(self) -> None:
        """選択と中身に合わせて、帯と基準の印を更新する。"""
        self.clear_preview()
        page = self._window.shown_page
        ungrouped = self._ungrouped
        units = selection_units(page, self._view.selected_ids, ungrouped=ungrouped)
        self._bar.update_state(
            unit_count=len(units),
            basis_name=unit_label(page, units[0], ungrouped=ungrouped) if units else None,
            has_graph=has_graph_unit(page, units, ungrouped=ungrouped),
            has_margins=page.margins != NO_MARGINS,
        )
        self._sync_basis(page)

    def refresh_basis(self) -> None:
        """グラフの軸枠が届いたときに、基準の印だけを更新する(予告や編集は触らない)。"""
        if self._view.page is not None:
            self._sync_basis(self._view.page)

    def _sync_basis(self, page: Page) -> None:
        """page での基準の範囲に印を出す。引いている途中は、仮のページを受け取る。"""
        ungrouped = self._ungrouped
        units = selection_units(page, self._view.selected_ids, ungrouped=ungrouped)
        rect: Rect | None = None
        if len(units) >= 2 and self._bar.keep_first and not self._bar.to_page:
            rect = unit_bounds(
                page, units[0], use_frames=self._bar.use_frames,
                graph_frames=self._view.graph_frames(page), text_sizes=self._view.measure_page_text_sizes(page),
                ungrouped=ungrouped,
            )
        self._view.overlay_layer.set_basis_rect(rect)

    def run(self, op: AlignOp) -> bool:
        """そろえる。履歴は 1 つだけ積まれ、変わらなければ積まれない。"""
        if not self._window.finish_editing():
            return False
        self.clear_preview()
        page = self._window.current_page
        plan = self._plan(op)
        if plan is None:
            if op in ("sw", "sh") and len(selection_units(page, self._view.selected_ids, ungrouped=self._ungrouped)) >= 2:
                name = "幅" if op == "sw" else "高さ"
                self._window.show_toast(f"{name}を変えられるのは、グラフと四角と丸だけです")
            return False
        return self._window.apply_document(apply_arrange(self._window.document, page.id, plan), fit=False)

    def use_template(self, template_id: str) -> bool:
        """今のページのグラフと画像を、選んだ並びに置き直す。"""
        window = self._window
        if not window.finish_editing():
            return False
        page = window.current_page
        template = next(t for t in TEMPLATES if t.id == template_id)
        try:
            made = apply_template(window.document, page.id, template, self._view.measure_page_text_sizes(page))
        except TemplateError as exc:
            window.show_toast(str(exc))
            return False
        changed = window.apply_document(made.document, fit=False)
        notes = [f"「{template.name}」に並べました" if changed else "もう、この並びになっています"]
        if made.left_over:
            notes.append(f"場所が足りないので、残りの{made.left_over}個は動かしていません")
        if made.locked:
            notes.append(f"ロック中の{made.locked}個はそのままです")
        if made.others and changed:
            notes.append("ほかの文字や図形は動かしていません")
        window.show_toast("。".join(notes))
        return changed

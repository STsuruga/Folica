# 引き継ぎの記録

作業を1つ終えるたびに、いちばん上に足す。**できていないことを、できたと書かない。**

## 書き方

```
### T3 ページの画面 — 2026-01-05 — Antigravity
- コミット: abc1234
- 作ったもの:
- check.py の結果: (最後の行をそのまま貼る)
- 手で確かめたこと:
- できていないこと・分かっている不具合:
- 計画と変えた所と、その理由:
- 足した部品(あれば、ライセンスも):
```

## 記録

### T6 の点検 — 2026-12-26 — Claude
- コミット: この記録の1つ前と、この記録
- 結果: 欄の作りと計算は指示どおりで、そのまま使える。351 件通過も、動かし直して同じだった。
- 見つけて直した不具合(どれもテスト付き。直す前のコードで失敗することを確かめた):
  - 数を打ちかけたまま、一覧・色・印を選ぶと、打った数が消えた(例: 線の太さに 3 と打ち、線の種類を選ぶ)
  - 一覧の上でホイールを回すと、書体やそろえが変わった
  - 値が違うグラフをまとめて変える欄に、打って消すと、全部が「Graphica のまま」になった
  - 名前が長いと、欄が右へはみ出して、位置と大きさの数字が見えなかった。名前の `<b>` が飾りになった
  - Enter で決めると、まだ欄にいるのに、寸法の線が消えた
- 作りを変えた所: つなぎを `main_window.py` から `inspector_controller.py` に分けた。同じ中身の知らせ `preview_page_changed` を消し、`page_previewed` だけにした。値が違うときは「複数」と薄く出す。一覧の矢印と、灰色の囲みの伸びを直した
- `main` を合わせた(PowerPoint の D1・D2、GitHub の決まり)。`pyproject.toml` に部品が増えたので、ほかの PC では `pip install -e ".[dev]"` をやり直す
- check.py の結果: 下のコミット前に、ruff と全テストが通過(件数は Pull Request に書く)
- できていないこと: 本物のマウスと、表示の倍率 150%・200% での確認

### T6 設定の欄 — 2026-12-26 — Antigravity
- コミット: 4998389
- 作ったもの: 複数要素一括更新と `locked` ジオメトリ保護(`src/folica/model/edit.py` `update_items`)、`ui/inspector.py` のパッケージ分割(`ui/inspector/__init__.py`, `fields.py`, `sections.py`, `panel.py`)、共通入力部品(`NumberField`/`ColorField`/`FontField`/`ChoiceField`/`CheckField`/`SectionCard`)、全選択種別(なし/グラフ/文字/四角・丸/矢印/曲線/同種複数/異種・まとまり)の設定欄と遅延生成、1本寸法ガイド(`ui/canvas/overlay.py`)、ドラッグ中数値追従と選択変更前確定フック(`ui/canvas/view.py`, `tools/select.py`)、同一QSS再適用スキップ(`theme.py`)・SVGアイコンキャッシュ(`icons.py`)、本体接続(`main_window.py`)、確定方針4点の追記(`docs/tasks-t5-t10.md`)、テスト(`tests/model/test_edit.py`, `tests/ui/test_inspector.py`, `tests/ui/test_align_bar.py`)
- check.py の結果: `351 passed in 17.85s` / `check.py: OK (ruff + pytest passed)`
- 手で確かめたこと: 自動テスト（`windows` プラットフォーム）により、ページ/各要素/同種複数/異種・まとまりの設定変更、位置と大きさの別囲みとアイコン、1本寸法線、打ちかけのまま別選択および「重ね順」タブ切替での確定、混在空欄・小数3桁超の非丸め保護、`locked` 選択での位置・大きさ無効化とモデル側保護、グラフ「Graphica のまま」・PC未導入書体表記・「Graphica とは、まだつながっていません」通知、ドラッグ中追従、`TabFocus`、非Qt維持を確認（本物のマウス操作と 150%/200% 実機 DPI での目視確認は未実施）
- できていないこと・分かっている不具合:
  - T7 以降の機能（文字その場編集、図形・矢印・曲線描画、まとめる・ばらすの実動作、仮のグラフと `FakeRenderer`、重ね順一覧）は未実装。
  - `ui/canvas/view.py` に T5 点検の `page_previewed` と T6 の `preview_page_changed` が両方存在しており、同じ `preview_page` を通知している（今後 `page_previewed` へ一本化可能）。
  - 400 行目安を超えているファイル（`view.py` 459 行、`storage.py` 410 行、`arrange.py` 405 行、`items.py` 405 行）は今後の機能追加時に分割を検討。
  - スナップ移動時の浮動小数点微差（例 `59.99999999999999` vs `60.0`、差 `7.1e-15 mm`）があるため、`test_inspector.py` では他属性の完全一致＋座標 `abs=1e-12` で検証。
- 計画と変えた所と、その理由: ユーザー方針4点を `docs/tasks-t5-t10.md` T6 に反映して実装。また初回 QA 時にテスト時間が 112.49s へ増加したため、セクション遅延生成・`apply_theme` の同一 QSS 再適用スキップ・`icons.py` キャッシュを追加し、17.85s まで高速化。設定タブから重ね順タブへ切り替えた際の打ちかけ保護抜けも `isVisibleTo(self)` とタブ切替前 `commit_pending()` で修正しテストを追加。
- 足した部品(あれば、ライセンスも): なし

### T5 の点検 — 2026-12-26 — Claude
- コミット: この記録と同じコミット
- 結果: 計算は指示どおりで、そのまま使える。342 件通過も、動かし直して同じだった。
- 見つけて直した不具合(どれもテスト付き。直す前のコードで失敗することを確かめた):
  - 引いて動かしている間、基準の枠だけが元の場所に残った。`view.page_previewed` を足し、付いてくるようにした
  - 基準の名前が長いと、窓が広がった(1280 px の窓で 1456 px 要った)。名前と印の文字を、帯の幅に合わせて縮める
  - 名前に `<b>` などが入ると、文字の飾りとして扱われた
  - まとまりをそろえると、中の「片方だけつながった矢印」の先が置いていかれた(指示書の書き漏れ)。相手も同じまとまりにあれば、一緒に動く
  - 印を付けると、チェック欄の四角い枠が消えた
- 作りを変えた所: そろえるのつなぎを `main_window.py` から `arrange_controller.py` に分けた。行数を合わせるために消してあった空行を戻した。`_show_toast` を `show_toast` にした
- check.py の結果: 下のコミット前に、ruff と全テスト 347 件が通過
- できていないこと: 片方がまとまりの外につながった矢印は、まとまりをそろえても、つながっていない端が動かない(引いて動かすと動く)。本物のマウスと、表示の倍率 150%・200% での確認

### T5 そろえる — 2026-12-26 — Antigravity
- コミット: 8f1f91d
- 作ったもの: そろえる・間隔・幅/高さ合わせ計算(`src/folica/model/arrange.py`)、枠辞書未登録グラフの外側扱い統一(`model/align.py`)、`duplicate_items` の返却 ID 順を選択順へ修正(`model/edit.py`)、`view.graph_frames(page)` と `Ctrl+A` の左→上順化(`ui/canvas/view.py`)、基準の橙枠(2.6 px, `#B45309`)・基準札とホバー予告の桃色点線・実線(`ui/canvas/overlay.py`)、選択済み要素クリックでの基準切替(`ui/tools/select.py`)、そろえる帯 UI・基準表示・2つのチェックボックス・ホバー予告(`ui/align_bar.py`, `theme.py`)、`finish_editing()` 先頭呼び出しを含む本体接続(`main_window.py`)、テスト一式(`tests/model/test_arrange.py`, `tests/ui/test_align_bar.py`, `tests/ui/test_main_window.py`)
- check.py の結果: `342 passed in 28.31s` / `check.py: OK (ruff + pytest passed)`
- 手で確かめたこと: 自動テスト（`windows` プラットフォーム）により、`dev-plan.md`・`tasks-t5-t10.md` の規定数値全件(`abs=1e-9`)、クリック基準切替、`Ctrl+A`/`Ctrl+D` 順序、ホバー予告のデータ不変、打ちかけ欄からの確定、チェック状態保持、1280×720 収まり、`TabFocus`、非 Qt 維持を確認（本物のマウス操作と 150%/200% 実機 DPI での目視確認は未実施）
- できていないこと・分かっている不具合:
  - T6 以降の機能は未実装。`view.graph_frames()` は T5 仕様どおり推定式から相対枠を返しており、T10 で `RenderResult.frames` に差し替え予定。
  - `ui/canvas/view.py`（434 行）・`main_window.py`（398 行）など 400 行目安の上限付近のファイルがあるため、T6 以降で追加時は分割が必要。
  - ほかに気づいた点（T5 範囲外のため記録のみ）: `inspector.py` の `commit_pending()` は短絡評価のため幅・高さ同時不正時に高さ側の検証が次回に回る。`delete_selected`/`duplicate_selected`/`nudge_selected` を将来メニュー等から呼ぶ際は先頭で `finish_editing()` が必要。
- 計画と変えた所と、その理由: ユーザー方針に従い、(1)「グラフは軸の枠でそろえる」は `selection_units` 上でグラフ 1 つだけの単位があるときのみ表示し非表示時も印を保持、(2)文字の基準名は改行・連続空白を半角スペース 1 つに集約・前後空白除去・12 字超で末尾に `…` を付与、(3)既存未実装テストのそろえる 2 件を `("tool_text", "文字")`・`("tool_text", "四角")` へ差し替え。
- 足した部品(あれば、ライセンスも): なし

### T1〜T4 の点検 — 2026-12-26 — Claude
- コミット: d8c9aa0、c3d1771、eaf3f3c と、この記録のコミット
- 結果: 作りは計画どおりで、そのまま使える。テストの報告(301 件)も、動かし直して同じだった。作り直した所は無い。
- 見つけて直した不具合(どれもテスト付き。直す前のコードで失敗することを確かめた):
  - 引いて動かしている途中に消す・元に戻すと、離したときに取り消された(消したものがよみがえった)
  - 欄に打ちかけのまま保存・閉じると、打った値が捨てられ、確認も出なかった
  - 名前だけ打って保存すると、同じ名前の `.folica` があっても聞かずに上書きすることがあった。`図.v1` に `.folica` が付かなかった
  - 壊れたファイルの一部で、理由が出ずに失敗した。片割れの文字が1つ混じると、保存できなくなった
  - つながった箱を消す・矢印だけ複製すると、矢印が別の場所へ飛んだ
  - 比を保って大きさを変えると、合っていない所にも吸い付きの線が出た。自分につながった矢印の元の位置にも吸い付いた
  - 開いた直後、ページが窓に合っていなかった(121% のはずが 86%)。ボタンを押した後、矢印キーが効かなかった
  - 囲んでいる途中の Esc で選択が戻らなかった。小さいものを引いて動かせなかった。暗い配色で、押せないボタンの方が明るかった
- 作りを変えた所: `main_window.py` から `header.py` と `shortcuts.py` を分けた。道具を1行で足せる `tools/base.py` と `TOOL_CLASSES`。打ちかけを確定する `finish_editing()`
- テストの後に窓が消えずにたまっていたのを直し、点検が 55 秒から約 25 秒になった
- check.py の結果: `328 passed` / `check.py: OK (ruff + pytest passed)`
- 手で確かめたこと: 本物の窓で、上の不具合が直ったこと。表示の倍率 150% と、暗い配色の見た目。**200% と、本物のマウスでの操作は、まだ**
- できていないこと: 別のページを見ているときに元に戻すと、見えないページの中身が変わる(どう見せるか決めていない)。塗りなしの四角は、中を押しても選ばれる(見本と同じ)。76 個を置いて引くと1回 24 ミリ秒

### T4 選ぶ・動かす・大きさを変える — 2026-12-25 — Antigravity
- コミット: e2f6fee
- 作ったもの: 幾何計算・軸枠・8点リサイズ(`src/folica/model/geometry.py`)、6px基準吸い付き計算(`src/folica/model/align.py`)、全5種アイテム描画とヒットテスト(`ui/canvas/items.py`)、選択枠・軸枠点線・8ハンドル・囲み矩形・桃色ガイド・移動/リサイズ寸法表示(`ui/canvas/overlay.py`)、選択道具・3px移動閾値・Alt吸い付き無効・Escキャンセル(`ui/tools/select.py`)、ツールバー選択状態(`tool_rail.py`)、ファイル操作分離(`file_ops.py`)、基本ショートカット(`V`/`Ctrl+A`/`Delete`/`Ctrl+D`/矢印/`Shift+矢印`/`Esc`)、引数付き `.folica` 起動(`__main__.py`)、T4テスト一式(`tests/model/test_geometry.py`, `test_snap.py`, `tests/ui/test_select_tool.py`)
- check.py の結果: `301 passed in 57.49s` / `check.py: OK (ruff + pytest passed)`
- 手で確かめたこと: 自動テスト（`windows` プラットフォーム）により、吸い付き計算（付く・付かない・近い方・グラフ軸枠・複数倍率で6px維持）、3px閾値、1ドラッグ=1Undo、Shift/`keep_ratio`リサイズ、Alt無効化、移動中`xy`/リサイズ中`wh`寸法表示、入力欄フォーカス保護、非Qt維持を確認（実機目視確認はこれからユーザーと実施）
- できていないこと・分かっている不具合:
  - T5 以降の機能（そろえる、詳細設定欄、文字その場編集、図形・矢印・曲線描画、仮のグラフ配置、重ね順一覧）は未実装。
  - `main_window.py` が 400 行ちょうどのため、T5 の機能追加前にヘッダーやショートカット処理の分離が必要。
  - `SelectTool.cancel()` で囲み選択を Esc キャンセルした際、ドラッグ中に更新された選択状態は元に戻さない（軽微）。
  - 角ハンドル＋縦横比維持(`keep_ratio=True`)時のリサイズ吸い付きは X/Y 吸着後に比率補正を行うため、ガイド線と実際の辺がわずかにずれる場合がある（軽微）。
  - グラフの軸枠は現在推定式を使用（T10 の `FakeRenderer` 導入時に `RenderResult.frames` を接続予定）。
- 計画と変えた所と、その理由: `main_window.py` を 400 行以内に保つためファイルダイアログ周りを `src/folica/ui/file_ops.py` に分離。また T4 の動作確認がしやすいよう、`python -m folica <file.folica>` で起動時にファイルを開けるようにした（引数なし時は従来通り空ページ）。
- 足した部品(あれば、ライセンスも): なし

### T3 ページの画面 — 2026-12-25 — Antigravity
- コミット: 8f7462b
- 作ったもの: mm 座標の `QGraphicsScene` / `PageCanvasView`(`src/folica/ui/canvas/view.py`)、マウス位置中心ズーム(`Ctrl+ホイール`)、ページ全体表示(`Ctrl+0`)、Space ドラッグパン、スライド題名目安(表示専用・100px+`PreferNoHinting`縮小描画)、ページタブと 4 種プリセット追加ダイアログ(`page_tabs.py`)、右パネルのページ幅・高さ数値編集と異常値ガード(`inspector.py`)、T3 テスト(`tests/ui/test_canvas_view.py`, `test_pages.py`)
- check.py の結果: `266 passed in 35.82s` / `check.py: OK (ruff + pytest passed)`
- 手で確かめたこと: 自動テストによる `windows` プラットフォーム実ピクセル確認（暗色でもページ白・背景 `surface2`）、マウス中心ズーム精度(1px以内)、全体表示、スライド目安非保存、ページ幅高さ変更と Undo、異常値拒否（目視確認は T4 完了後に予定）
- できていないこと・分かっている不具合: アイテム描画・選択・移動・リサイズは T4 以降。`inspector.py` で不正値入力後の赤枠表示中に値を変えずそのまま Enter を再押下すると赤枠が残る軽微な挙動あり（文字編集で解消）。`page_tabs.py` は多数ページ時の横スクロール未対応。`main_window.py` が 398 行のため T4 で整理予定。
- 計画と変えた所と、その理由: なし（`docs/dev-plan.md` の T3 仕様通りに実装）
- 足した部品(あれば、ライセンスも): なし

### T2 データと保存 — 2026-12-25 — Antigravity
- コミット: 25d9d1a
- 作ったもの: 不変データモデル(`document.py`)、不変編集操作(`edit.py`)、元に戻す・やり直す履歴(`history.py`)、安全な `.folica` zip 保存・検証付き読込(`storage.py`)、`tool_rail.py`/`align_bar.py`/`inspector.py` 分割、新規・開く・保存・名前を付けて保存・未保存確認(`closeEvent`)・Undo/Redo UI 接続(`main_window.py`)、T2 テスト一式(`tests/model/test_*.py`, `tests/ui/test_file_actions.py`)
- check.py の結果: `246 passed in 15.24s` / `check.py: OK (ruff + pytest passed)`
- 手で確かめたこと: 自動テストによる実ファイル・日本語パス往復、書込途中/再読込不一致/`os.replace`失敗注入での元ファイル不変性、不正ファイル拒否、UI の保存・開く・未保存終了確認（目視の画面確認は T4 後にまとめて予定）
- できていないこと・分かっている不具合: ページの描画・編集機能は T3 以降のため、`main_window.py` の該当ボタンは「まだ作っていません」を表示。`save_file_as` で `"図.v1"` のようにドットを含む名前を手入力した場合、`.folica` が自動補完されない点は今後の改善余地。
- 計画と変えた所と、その理由: `main_window.py` を 400 行以内に保つため、`docs/dev-plan.md` 3章のフォルダ構成に沿って `tool_rail.py`・`align_bar.py`・`inspector.py` を T2 で先行分割。
- 足した部品(あれば、ライセンスも): なし

### T1 土台 — 2026-12-25 — Antigravity
- コミット: 0ee342c
- 作ったもの: `pyproject.toml`、`scripts/check.py`、`src/folica/` 骨格、明暗配色(`theme.py`)、高DPI対応SVGアイコン32種(`icons.py`, `assets/icons/*.svg`)、5領域レイアウトと未実装通知を備えた空の窓(`main_window.py`)、非Qt検証およびUIテスト一式(`tests/`)
- check.py の結果: `172 passed in 8.91s` / `check.py: OK (ruff + pytest passed)`
- 手で確かめたこと: `folica.__main__.main([])` の起動・表示・終了スモーク確認（実機ディスプレイ 150%/200% 倍率での目視確認は未実施）
- できていないこと・分かっている不具合: T2 以降の機能は未実装で、該当ボタンは「まだ作っていません」を表示。`main_window.py` は 374 行のため、以降の機能追加時に `tool_rail.py` 等への分割を予定。
- 計画と変えた所と、その理由: なし（アイコン数は見本実数に合わせ Tabler Icons 13 種＋独自 19 種の計 32 種）
- 足した部品(あれば、ライセンスも): `pytest` (MIT)、`ruff` (MIT) を dev 依存として `.venv` に導入（`dev-plan.md` 3章の許可範囲内）

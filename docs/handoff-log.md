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

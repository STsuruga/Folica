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

### E1 PNG・TIFF・SVG・PowerPoint のファイルに書き出す — 2026-12-26 — Claude(統括)
- 作ったもの: `export/raster.py`、`export/svg.py`、`export/files.py`(確かめてから置き換える所。PDF と共通)。書き出しの画面の4つの形が、全部動く
- PNG と TIFF は、書き出しと同じ PDF から描く。見た目が PDF とずれない
- SVG は、線は線、文字は文字のまま。グラフごとに部品の名前を変え、混ざらないようにした
- 本物での確認: 見本の図を画面のボタンから5つの形で書き出した。SVG はブラウザーで描き、600 dpi の PNG と重ねて、大きく違う画素は 0.28%(文字と線の縁)
- 見つけて直したこと: Qt は SVG の点線の長さに線の太さを掛けない。そのままだと、点線の間隔が画面と違う
- できていないこと: SVG を Illustrator や Inkscape で開く確認。書き出した .pptx を PowerPoint で開く確認は、部品だけなら D2 でした
- 文書に無く決めたこと:
  - PNG と TIFF の背景は白。画素の数は 1.5 億まで(180×240 mm の 1200 dpi は入る)
  - TIFF は、画質の落ちない圧縮(LZW)
  - SVG に、日時、ファイルの名前、作った道具の名前を入れない
- 次: E3(データを抜いて保存)、E4(配布)

### D PowerPoint を画面につなぐ — 2026-12-26 — Claude(統括)
- 「PowerPoint 用にコピー」「コピーのしかたを選ぶ」「スライドのグラフを入れ替える」が動く。決めたことと確かめたことは [log-powerpoint.md](log-powerpoint.md) の終わり
- 暗い配色で、書き出しの「気をつけること」の文が読めなかったのも直した
- テスト: 4つに分けて全部通過(996 件)
- 次: E1(PNG / TIFF / SVG / PowerPoint のファイル)

### C4 PDF に書き出す — 2026-12-26 — Gemini(実装2班・点検)と Claude(統括)
- 作ったもの: `export/pdf.py`、`ui/export_controller.py`、`ui/export_dialog.py`、描く役の `pdf_failed` と `pdf_notice`、`tests/export/`、`tests/ui/test_export_flow.py`。指示書は [tasks-c4.md](tasks-c4.md)
- 今のページを、mm どおりの PDF にする。グラフも図形も、線と文字のまま。重ね順どおり
- テスト: 4つに分けて 400 + 263 + 176 + 130 = 969 passed
- 本物での確認: 見本の図を画面のボタンから書き出し、180.0 × 100.0 mm、書体は全部入り、日本語・r²・λmax が文字として取り出せた。論文用1枚で約0.5秒(描く時間は別)
- 点検班の8件のうち7件を直した。残り1件(下)は、起こりにくく、書き出し自体は正しいので残した
- できていないこと: Illustrator や Acrobat で開く確認。TIFF / PNG、SVG、PowerPoint のファイル
- 分かっていること: 絵が出る前に書き出し、すぐにほかのページへ移ると、その PDF が `.folica` に残らないことがある(次にそのページを出すと作り直す)
- 文書に無く決めたこと:
  - 保存先を選んでいる間に Graphica で直した分も、書き出しに入れる
  - 別の図を開いたら、待っている書き出しはやめる
  - 選ぶ丸(ラジオボタン)の見た目を決めた(選んでいる印が見えなかったため)
- 次: E1(PNG / TIFF / SVG)か、D2・D3 を画面につなぐ

### C3 後半 拾えなかった保存を取り戻す — 2026-12-26 — Gemini(実装・テスト・点検・直しの4班)と Claude(統括)
- 作ったもの: `ui/graph_edit_restore.py`、`ui/graph_edit_dialog.py`、`model/graph_edit.py` の一覧と片付け、メニュー「Graphica で直したグラフを取り戻す...」、テスト2ファイル
- 閉じるときに作業用フォルダを消さない。次の起動で、図に入っていて7日より古いものだけ片付ける
- 前半の点検で見つかった7件と、後半の点検で見つかった8件を直した(保存と開くの途中の差し替え、消す直前の新しい保存、ほかの図に替えた後の保存など)
- テスト: 4つに分けて 436 + 263 + 177 + 40 = 916 passed
- 本物での確認: Graphica 自身の読み込みと保存の処理で題を変え、約2秒で新しい絵に替わる / Ctrl+Z / 閉じた後の保存を次に開いたときに取り戻す、まで通った
- できていないこと: Graphica の窓を開いて、手で保存する確認
- 文書に無く決めたこと:
  - 使えない数が設定の欄に残っていても、閉じる・替える前の保存は図に入れる
  - 作業用フォルダの鍵が取れなければ、開かない
  - ほかの確認の画面が出ている間は、取り戻すかを聞かず、閉じてから聞く
- 次: C4(PDF に書き出す)

### C3 前半 ダブルクリックで Graphica を開き、直したら差し替える — 2026-12-26 — Gemini(作る・点検)と Claude(統括)
- 作ったもの:
  - `src/folica/model/graph_edit.py`: PySide6 非依存の作業用ファイル操作(`safe_gra_filename`・`create_edit_file`・`read_stable_gra`・`write_edit_info`/`read_edit_info`・`is_owned_edit_folder`・`remove_edit_folder_if_clean` 等)
  - `src/folica/model/edit.py`・`src/folica/model/__init__.py`: `replace_project_data(doc, project_id, data)` を追加
  - `src/folica/render/locate.py`: `editor_command(path)` を追加(`FOLICA_GRAPHICA` → HKCU → HKLM の順。古い版も可、無ければ `None`)
  - `src/folica/ui/graph_edit_controller.py`: `GraphEditController`・`default_editing_folder`・`launch_graphica`(`BackupController` と同じ `start(folder)` / `close()` の形。フォルダ監視 + 2 秒見回り + 150 ms 待ち + 5 回連続失敗通知 + ドラッグ/入力エラー中の待機 + 閉じ際の先読み + 安全な片付け)
  - `src/folica/ui/main_window.py`・`src/folica/ui/inspector_controller.py`・`src/folica/__main__.py`: 最小限の接続(`graph_open_requested`・`openGraphicaButton`・`_replace_document`・`confirm_discard_or_save`・`closeEvent`・`__main__` の `start`)
  - テスト: `tests/model/test_graph_edit_files.py`・`tests/ui/test_graph_edit.py` を追加、`tests/model/test_edit.py` と `tests/render/test_locate.py` にテストを追加。既存の未接続確認(`tests/ui/test_inspector.py` の `openGraphicaButton` 確認と `tests/ui/test_graph_render_flow.py` のダブルクリック確認)を `open_graph` 呼び出し確認へ更新
- テスト: 分けて 425 + 440 + 11 = 876 passed(統括が実行)
- 点検班が、保存と開くの途中で直したグラフを失う道などを見つけた。[tasks-c3.md](tasks-c3.md) の「前半の点検で見つかったこと」。後半と一緒に直した
- 手での確認: 本物の Graphica の窓を開いての確認は、まだ
- 計画と変えた所と、文書に無く決めたこと:
  - `info.json` の `file_name` には、作業用フォルダ内に実際に書き出した安全なファイル名(`safe_gra_filename` 適用後)を入れる。C3 後半でフォルダと `file_name` から対象 `.gra` を一意に引けるようにした
  - 変化の見分けに `(更新時刻 ns, 大きさ, inode)` を使い、`info.json` を書き直す間は対象フォルダを `QFileSystemWatcher` から一時的に外して戻すことで、書き直しによる空回りを二重に防いだ
  - `delete_items` は Undo のため `doc.projects` を残す作りなので、`project_id` が今の図にあるかの判定は `project_id in doc.projects` に加え「いずれかのページにその `project_id` を指す `Graph` が残っているか」も確認するようにした
  - 閉じ際・別図への切替前の先読み(`flush_pending`)では、すでに図へ取り込んだ中身と一致しファイルも変わっていない場合は再適用しない(`Ctrl+Z` で戻した直後に閉じても、戻した変更が勝手に戻らないようにするため)
  - 作業用フォルダを `close()` で消す前に、`QFileSystemWatcher` の監視をすべて外し、フォルダ内が対象 `.gra` と `info.json` だけであること・中身と `info.json` の SHA-256 が `taken_sha256` と一致することを確かめてから消すようにした
  - 作業用ファイル自体の作成に失敗した場合(`OSError`)は、「Graphica に渡す作業用ファイルを作れませんでした。ディスクの空きを確かめてください」と出して中断するようにした
- 足した部品(あれば、ライセンスも): なし

### C2 仮の絵を本物に替える(その2: 最後の絵の保存) — 2026-12-26 — Claude(統括)
- 作ったもの: `model/renders.py`、`storage.py` の `load_with_renders`、`tests/model/test_renders.py`、`tests/ui/test_kept_renders.py`
- `.folica` に、グラフの最後の絵(PNG と PDF)を入れる。形式番号は 2。絵が無ければ 1 で書く。開いただけでは描き直さず、Graphica の無い PC でも見える
- PDF は、見せる絵が全部できてから、手の空いたときに作る
- テスト: 分けて 390 + 440 = 830 passed。本物の Graphica で描いて保存し、Graphica 無しで開くところまで確かめた(3つのグラフと PDF で 324 KB)
- 文書に無く決めたこと:
  - 壊れた絵は、無いものとして扱う(図は必ず開く)。絵を入れると 2 GB を超えるときは、入る分だけ入れる
  - 大きさを変えた後、描けないまま保存したら、同じ中身の最後の絵を入れる。中身の違う絵は、絶対に使わない
  - 今描いた Graphica の版が、ほかのグラフの版と違えば、1回知らせる
- 手での確認: 日本語入力、`.gra` をエクスプローラーから落とす、重ね順を引く、の3つは、ユーザーが試して問題なし
- 次: C3([tasks-c3.md](tasks-c3.md))

### C2 仮の絵を本物に替える(その1) — 2026-12-26 — Claude(統括)
- **アプリのグラフは、本物の Graphica が描く絵になった。** 仮の絵(`fake.py`)は、テストだけが使う
- Graphica 側: G1・G2・G3・G6 が Graphica の master に入った(公開はまだ)。約束の正は、Graphica のリポジトリの `docs/render_protocol/README.md`。plan.md 8章の下書きより、こちらが正しい
- 作ったもの: `render/locate.py`、`scripts/check_graphica.py`(本物とつないで、約束の見本 14 件を確かめる)、`samples/graphs/`(計算で作ったグラフ。Graphica の見本と同じ)
- 自分で試したこと: 本物とつないで、見本 14 件すべて約束どおり。`first.folica` を開いて約 6 秒で、論文(8 pt)とスライド(18 pt)のグラフが出た
- 動かし方(公開前): 環境変数 `FOLICA_GRAPHICA` に、Graphica のソースの `Graphica_project` フォルダを入れて起動する
- 文書に無く決めたこと:
  - Graphica が見つからないときは、仮の絵を出さず、理由を出す(本物と見間違えないため)
  - 描く役の登録が無い版と、登録とインストーラーの記録の版が違うときは、起動しない(古い版は、ふつうの窓が開くため)
  - 絵は出たが知らせること(書体に無い文字など)は、グラフの右上の橙の印と、その説明で出す
  - 背景は透明(plan.md 8章のとおり)。長い辺が 677 mm を超えるグラフだけ、300 dpi より粗くする
- できていないこと: PDF を裏で作ること、最後の絵をファイルに入れること(次に作る)。zip 版の Graphica の場所を選ぶ画面(E4 で考える)

### E2 自動保存と復旧 — 2026-12-26 — Claude(統括)
- 順番: Graphica 側の用意を待つ間に、ユーザーの返事をもらって C2 より先に作った
- 作ったもの: `model/backup.py`(控えの読み書き)、`ui/backup_controller.py`、`ui/backup_dialog.py`、`tests/model/test_backup_files.py`、`tests/ui/test_backup.py`
- テスト: 分けて 370 + 433 = 803 passed。本当に強制終了させてから戻すテストが入っている
- 自分で試したこと: 起動 → 知らせの画面 → 戻す。120 MB のグラフが入った図で、書くのに約 5 秒かかり、その間の画面の止まりは最大 0.16 秒
- 文書に無く決めたこと:
  - 5 秒ごとに見て、変わっていれば裏で控えを書く。打ちかけの文字も入る。使っている人のファイルは、保存するまで書き換えない
  - 控えの場所は、利用者ごとのアプリ用フォルダの `Folica/backup`。保存したとき、「保存しない」を選んだとき、元の状態に戻ったときに消す
  - 次の起動で「戻す・あとで・消す」を聞く。後からでも、メニューの「保存していない図を戻す...」で出せる。ほかの窓で開いている図は出さない
  - 元のファイルが後で変わったか、無くなっていれば、名前の無い図として戻す(Ctrl+S で、新しい方を上書きしないため)
  - 控えを書けないときは、1回だけ知らせて、次の回にまた試す
- できていないこと: 編集中だった Graphica のファイルを戻すこと(C3 で作る)
- 見つけて直したこと: C1 のテスト用の描く役が、遅い PC で止まることがあった。返事を書いている間に届いた頼みに気づかないため。`trials/render_worker.py` も同じ書き方なので、写すときは注意(Graphica の計画チャットにも書いた)

### C1 描く役とのやりとり(Folica の側) — 2026-12-26 — Claude(統括)
- 作ったもの: `render/protocol.py`(約束)、`render/worker_process.py`(起動1回ぶんのつなぎ)、`render/graphica.py`(`GraphicaRenderer`)、`tests/render/`。約束は plan.md 8章の下書きのとおり。Graphica 側(G1〜G3)は、同じ日に Graphica の計画チャットに頼んだ
- **アプリはまだ仮の絵のまま。** Graphica 側ができてから C2 で替える
- テスト: 分けて 361 + 416 = 777 passed。まねの相手(`pretend_worker.py`)を本当に起動し、落ちる・止まる・合言葉違い・版違い・壊れた返事を確かめた
- 自分で試したこと: 試し用の Graphica(`trials/`)につなぐと、6種類のグラフが Folica の画面に出た。描く役を止めても、起動し直して約4秒で描けた。最初の起動は 37 秒かかった(テストを同時に動かしていた)。入れた版での速さは、まだ分からない
- 文書に無く決めたこと:
  - 合言葉の環境変数は `FOLICA_TOKEN`。合言葉が合うまで、データの場所を送らない
  - 同じグラフで2回続けて落ちたら、あきらめて理由を出す。つながらない相手は、次に頼まれるまで起動し直さない
  - 頼んだ大きさと違う大きさで返ったら、縮めて置かずに「もう少し大きくしてください」と出す(縮めると文字の大きさが変わるため)
  - 文字の大きさと書体を変えられない Graphica に、変える頼みは送らず、理由を出す
  - グラフの中身は一時フォルダに置き、描くたびに消す。閉じるときに、フォルダごと消す
- 次の人へ(C2):
  - **G6 が C2 の前に要る。** グラフを置くと、論文は 8 pt のように文字の大きさが決まる(`graph_drop.py`)。G6 の無い Graphica では、置いたグラフが全部「変えられません」になる
  - **G3 の登録が無い Graphica を起動しない。** 古い版は `--render-worker` を知らず、ふつうの窓を開く。返事を待ち切れずに止めると、そこで始めた作業を失うかもしれない
  - PDF はまだ頼んでいない(PNG だけ)

### コピー・切り取り・貼り付け(Ctrl+C・X・V) — 2026-12-26 — Claude(統括)
- 作ったもの: `model/clip.py`(覚える・貼る計算)、`ui/clipboard_controller.py`、`tests/ui/test_clipboard.py`。dev-plan.md 4章の表にあり、どの作業にも入っていなかったもの
- check.py の結果: 741 passed、`check.py: OK (ruff + pytest passed)`
- 自分で試したこと: でたらめな操作を3通りで計 14,390 回(貼り付け 299 回、切り取り 144 回が入る)。鍵・隠す・まとまりの決まりは崩れず、全部戻すと最初の状態、保存して開いても同じ
- 文書に無く決めたこと:
  - Windows のクリップボードは使わない(「Folica の中だけ」)。ほかのアプリでコピーしたものは消えない。覚えたものは、別のページ・別のファイルを開いても貼れるが、Folica を閉じると消える
  - コピーしたページでは 4 mm ずつずらす。別のページと、切り取った後は、同じ位置。ページの外に出て見えなくなるときだけ、中へ寄せる
  - 貼ったものは、いちばん手前。鍵は掛けない。隠したものは覚えない。一緒に覚えない相手につながった矢印は、見えている位置で切り離す
  - 鍵の掛かったものは切り取らず、「動かないようにしたものは切り取っていません」と出す。1つも切り取れなければ、前に覚えたものを残す
  - グラフの中身も一緒に覚える。貼る先のファイルに、番号が同じで中身の違うグラフがあれば、新しい番号で入れる(相手のグラフは書き換えない)
- できていないこと: 2つの Folica の窓(別々に起動したもの)の間のコピー

### T10 後半の点検と、たたき台(T1〜T10)の終わりの確認 — 2026-12-26 — Claude(統括)
- 結果: 直して合格。`check.py` は続けて3回とも通った(734 件)
- 直したこと:
  - `tests/model/` と `tests/ui/` に同じ名前のテストがあり、まとめて動かすと止まった。名前を分けた(同じ名前のテストのファイルは作れない)
  - 重ね順の行を引いたまま端へ持っていくと、一覧が送られる(長い一覧で、見えていない所へ運べなかった)
  - ダイレクトで大きさをそろえるとき、まとまりのほかのものの鍵で止まっていた。「左」などと同じに、自分の鍵だけを見る
  - 鍵の掛かった曲線のテストが、曲線の無い所を押していた。線の上を押すように直した
  - テストの終わり方(下の「T10 前半の点検」に書いた)
- 自分で試したこと: 見本の図へ、でたらめな操作を3通りで計 17,733 回。1回ごとに次を確かめ、崩れなかった: 鍵の掛かったものは動かず消えない、まとまりが隠したものごと一緒に動く、まとまりに割り込まない・中の順が変わらない、1つだけのまとまりが残らない、一覧と中身と選んだものが合う。全部戻すと最初の状態、保存して開いても同じ。200 個で、1つ動かす・手前へ・選ぶは 5〜10 ms(ページを開くのは約 0.5 秒)。明暗の絵
- 6章の確認(マウスとキーの合図を窓に送って行った。人の手ではない):
  1. 軸の枠で上をそろえる: できた(文字が 8 pt と 12 pt でも枠の上の差 0 mm、基準は動かない)
  2. 角を引いて小さくする: できた(8 pt のまま。絵は 300 dpi で描き直す)
  3. 下付き・上付き・「α ≥ 5 µm」: できた(打ち直しても位置は同じ)
  4. 箱3つを矢印でつなぎ、真ん中を動かす: できた。ただし、箱のふちより外(1 px でも)から引くとつながらない。決まりどおり(相手の上に来たとき、青い枠が出る)
  5. 曲線の点を動かす: できた
  6. 20 回操作・戻す・やり直す: できた
  7. 保存して閉じ、開き直す: できた(ページの絵が1ドットも違わない)
  8. 100% と 150%: できた(絵で見て、ぼけていない)
- できていないこと: Ctrl+C・X・V(4章の表にあるが、T1〜T10 のどれにも書いていなかった → 上の記録で作った)。人の手での確認(日本語の変換、エクスプローラーから落とす、重ね順を本物のマウスで引く)
- 下の「決めたこと」は、全部そのまま採用した

### T10 後半 番号・重ね順・見本スクリプト — 2026-12-26 — Antigravity
- コミット: 未コミット(指示によりコマンド・テスト・コミット・push 未実施。統括の Claude 側で実施予定)
- 作ったもの:
  - `src/folica/model/numbering.py`: Qt 非依存の番号付け計算(`number_label` で `(a)`..`(z)`, `(aa)`..`(az)`, `(ba)`... 対応、`order_graphs_for_numbering` で各行先頭グラフとの差 10 mm 以内による行分け＋行内左順で入力順不変、`number_page_graphs` で対象ページの `number=True` を隠したもの・鍵付きも含め全削除＋1 つ残ったまとまり解消＋最前面へまとまりなしで配置＋id 以外完全一致時は変更なし)
  - `src/folica/model/layers.py`: Qt 非依存の鍵・隠す・まとまり・重ね順計算(`cleanup_singleton_groups`、`group_has_locked`、`is_item_locked_for_edit`、`expand_move_ids`、`set_items_locked`、`set_item_hidden`、`rename_item`、`delete_unlocked_visible_items`、`duplicate_visible_items`、`resolve_drop_slot`、`drop_reorder_items`、`step_z_order`、`can_step_z_order`、`select_layer_range` 等)
  - `src/folica/model/align.py`・`arrange.py`・`edit.py`・`__init__.py`: まとまり移動・そろえるで隠した仲間も一緒に動かしつつ外枠・基準・吸い付き計算から除外、隠れた鍵付き仲間があるまとまりの移動・そろえる抑止、`delete_items` での 1 つだけのまとまり自動解消を追加
  - `src/folica/assets/icons/eye.svg`・`eye-off.svg`・`lock.svg`・`lock-open.svg`・`LICENSE.txt`: 目と鍵の 4 種カスタム SVG アイコン(色だけでなく形でも状態が分かる)を追加
  - `src/folica/ui/layers.py`・`layers_controller.py`・`inspector/panel.py`・`theme.py`: 差分更新で変わった行だけ直す重ね順タブ(`LayersPanel`: 200 個対応・スクロール位置と名前編集中入力欄の保持・IME 変換中 Enter 抑止・Esc 取消・空名復帰・`finish_editing()` 連動・まとまりを割らないドラッグ並べ替え・手前へ/奥へボタン・目/鍵ボタンの `TabFocus` と明暗配色対応)と `LayersController`(ページと双方向選択同期・`(a)(b)` 番号付け接続)を追加
  - `src/folica/ui/shortcuts.py`・`main_window.py`・`tools/select.py`・`canvas/overlay.py`・`canvas/text_edit.py`: `Ctrl+]`/`Ctrl+[`(US・JIS 両対応)、鍵付き要素の移動/矢印キー/リサイズ/矢印端/曲線点/そろえる/設定欄/文字編集/Delete 抑止と Delete 案内(「動かないようにしたものは消していません」)、鍵付き複製時の鍵解除、隠した要素の移動連動・Delete/複製除外を接続
  - `scripts/make_sample.py`: 論文用(180×100 mm、グラフ 2 つ、`(a)(b)`、箱と接続矢印の流れ図、曲線、上付き・下付き文字)とスライド用(グラフ＋バンド図のまとまり)の 2 ページを固定 ID・作り物バイト列(`b"Folica sample..."`)で生成し `save_document` で保存するスクリプトを作成
  - テスト: `tests/model/test_number_rules.py`・`tests/model/test_layer_rules.py`・`tests/ui/test_numbering.py`・`tests/ui/test_layers.py`・`tests/test_make_sample.py` を追加。既存テストは `tests/ui/test_icons.py`(追加 4 アイコンを検証対象へ追加し 32→36 種)と `tests/ui/test_main_window.py`(実装済み `numberButton` 1 行を未実装一覧から除外)のみ更新
- check.py の結果: 未実行(指示によりコマンド・テスト未実行)
- 手で確かめたこと: なし(自動テスト・実機確認とも未実施)
- できていないこと・分かっている不具合:
  - `scripts/check.py`(ruff・pytest)の実行、`samples/first.folica` の生成、dev-plan.md 6 章の手動確認、Ctrl+C・X・V、コミット・push は指示どおり未実施(統括の Claude 側で実施予定)
- 計画と変えた所と、文書に無く決めたこと:
  - 既存テスト `tests/model/test_edit.py` の `duplicate_items` 検証を弱めず維持するため、`edit.duplicate_items` の既定動作は変えず、アプリ側の複製(`MainWindow.duplicate_selected`)は `model/layers.py` の `duplicate_visible_items`(見えている要素のみ・複製は `locked=False`・1 つだけのまとまり解消)を呼ぶ構成にした。一方 `edit.delete_items` は既存テストに影響がないため、削除後の 1 つだけのまとまり解消を直接組み込み、文字を空にして消した経路でも整合するようにした
  - まとまりの一部だけに鍵が掛かっているファイルを開いた場合や鍵付き要素を含めてまとめた場合でも一貫するよう、重ね順の鍵アイコンは「まとまり内に 1 つでも鍵があれば鍵あり」と表示し、押すとまとまり全体(隠したものも含む)の鍵を一括で切り替えられるようにした
  - 選択の道具で、まとまりの片方が隠れて見えているのが 1 つだけになった場合でも、単体リサイズハンドルや矢印端点ハンドルを出さず、まとまりの壊れや隠れた鍵付き仲間のすり抜けを防いだ(ダイレクト選択時は単体編集可)
  - 重ね順で隠した行をクリックしたときは、ページ上の選択(`canvas_view.selected_ids`)には入れず、一覧上だけ選んだ状態にして「手前へ」「奥へ」ボタンや `Ctrl+]`/`Ctrl+[` で隠した行も並べ替えられるようにした(ページで何か選ぶと解除され、Delete・複製は引き続きページ上の選択のみ対象)
  - 重ね順の下部に「手前へ」「奥へ」ボタンを配置し、最前面・最背面や未選択時は無効(`setEnabled(False)`)にして押せないことが見た目で分かるようにした
  - 重ね順のドラッグ＆ドロップで他まとまりの間に落とそうとしたときは、そのまとまりの近い側の外側(等距離ならドラッグ方向側)へ自動的に寄せ、ドロップ予告線も補正後の位置に描くようにした
  - 番号付けボタンは、変更があったとき「並び順に番号を付け直しました」をトースト表示し、結果が今と(id 以外)まったく同じときは履歴を増やさず何も変えないようにした
- 足した部品(あれば、ライセンスも): なし

### T10 前半の点検 — 2026-12-26 — Claude(統括)
- 結果: 直して合格。直した不具合には、テストを付けた
- 直した不具合:
  - **Shift を押しながら落とすと、「移動」として受け取っていた。** 送り側のアプリが、元の `.gra` を消すことがある。いつも「コピー」で受け取り、「移動」しか許さない相手は断る
  - 落とした処理の途中で読み込みと知らせの窓を出していた。その間、落とした側のアプリ(エクスプローラーなど)が固まる。受け取ってから読み込む
  - 1つ動かすたびに、ページの全部のグラフの中身を読み直していた。50 MB のグラフ5つで 262 ms → 3 ms。中身の指紋は `Project` ごとに1回だけ計算する
  - `FakeRenderer` が、頼みごとに `QTimer` を作って片づけていて、待っている途中に消すとプロセスごと落ちた。`startTimer` に替えた
  - 読み込みでメモリが足りないとき、理由を出す
- テストの終わり方: 画面のテストが全部通った後、10 回に 1 回ほどプロセスごと落ちていた。場所は `Qt6Widgets.dll` が自分の持ち物を片づける所(PySide6 6.11。`QObject::deleteLater`)で、Folica のコードは通っていない。どの部品かは分かっていない。`tests/conftest.py` で、結果を出し終えたらそこを通らずに終わるようにした。**最初に入れた `os._exit` では止まらず(32 回中 3 回落ちた)**、Windows の `TerminateProcess` に替えて 40 回中 0 回になった(「T10 後半の点検」で入れた)。失敗の番号はそのまま返る。アプリの終わり方は変えていない(48 回起動して閉じても落ちない)
- 自分で試したこと: でたらめな操作を2通りで計 3,014 回(絵が届く途中に引く・消す・戻す)。古い絵は残らず、全部戻すと最初の状態。保存して開いても同じ。元の `.gra` は変わらない。明るい配色の絵
- 分かっていて残したこと: 本物のエクスプローラーから落とすこと、暗い配色の絵(B4 で見る)。仮の絵は、PowerPoint に渡す道にはまだつながっていない
- 下の「決めたこと」は、全部そのまま採用した

### T10 前半 仮のグラフ — 2026-12-26 — Antigravity
- コミット: 未コミット(指示によりコマンド・テスト・コミット・push 未実施。統括の Claude 側で実施予定)
- 作ったもの:
  - `src/folica/render/base.py`・`fake.py`・`__init__.py`: 不変型 `RenderRequest`/`RenderResult` と `GraphRenderer`、300 dpi(長辺上限 4096 px)で枠・目盛り・sin 曲線・軸名を描いて 0.2 秒後に返す `FakeRenderer` と `fake_graph_frame`(余白式を `model/geometry.py` から移動)。`render/__init__.py` は `FakeRenderer` を公開せず、`fake` を読み込むのは `main_window.py` の 1 か所だけに限定
  - `src/folica/model/geometry.py`・`align.py`: `geometry.graph_frame` から推定の式を削除(描画済みの枠が無いグラフは `None` を返し、吸い付き・そろえるは外側のみを使用)。リサイズ時の吸い付きでも余白より小さく縮んで枠が消えたときは枠へ吸い付かず合っていない線を出さないように保護
  - `src/folica/ui/canvas/graph_item.py`・`items.py`・`overlay.py`・`view.py`: `_draw_fake_graph` を削除し、`RenderResult.image` 描画・待機中の薄い枠と「描いています」・失敗時の前画像保持＋「!」印と理由ツールチップを `graph_item.py` へ分離。`items.py` の `shows()` に `GraphVisual` の比較を追加。`view.py` に `refresh_graph_visuals()`(`set_document_page` を呼ばず途中操作を壊さずに絵と枠だけ描き直す)と `try_open_graph_at()` を追加
  - `src/folica/ui/graph_cache.py`・`graph_controller.py`: 合計 256 MB までの LRU キャッシュ(`GraphRenderCache`、今ページに見えている絵は保護して捨てない)と、非同期描画の依頼・受け取り・古い/逆順/重複/削除後/元に戻し後/別図後/窓終了後の返事破棄・リサイズ中の余白一定枠計算を行う `GraphController` を実装
  - `src/folica/ui/graph_drop.py`・`tools/graph.py`・`tools/__init__.py`・`select.py`・`direct.py`・`arrange_controller.py`・`main_window.py`: 窓・キャンバスへの `.gra` ドロップ(落とした場所中心・ページ内クランプ・複数時 4 mm ずらし・全部で履歴 1 つ・一部失敗時は読めたものだけ配置して失敗名と理由を通知・読み取り専用・`.GRA` 対応・フォルダ/空/2 GB 超拒否)と `GraphTool`(左上 10 mm 配置)、配置前の `finish_editing()`、選択/ダイレクト選択でのグラフダブルクリック案内(「Graphica とは、まだつながっていません」)を実装・接続
  - テスト: `tests/render/test_fake_renderer.py`・`tests/ui/test_graph_cache.py`・`tests/ui/test_graph_render_flow.py`・`tests/ui/test_graph_placement.py` を追加。既存テスト(`tests/model/test_geometry.py`・`test_snap.py`・`tests/ui/test_main_window.py`・`test_select_tool.py`)は枠引数化・グラフ実装済みの 1 行除外に合わせて最小限更新(軸の枠の検証内容は維持)
- check.py の結果: 未実行(指示によりコマンド・テスト未実行)
- 手で確かめたこと: なし(自動テスト・実機確認とも未実施)
- できていないこと・分かっている不具合:
  - `scripts/check.py`(ruff と pytest)の実行、実機での確認、コミット・push は未実施(統括の Claude 側で実施予定)
  - T10 後半(「番号」「重ね順」「仕上げ」: `(a)(b)` ボタン、重ね順タブ、`samples/first.folica`)は今回の対象外のため未実装
- 計画と変えた所と、文書に無く決めたこと:
  - 1 枚の仮グラフ画像の画素上限を長辺 `4096 px`(`MAX_IMAGE_SIDE_PX = 4096`)とした。通常の大きさは 300 dpi で描いて拡大してもぼけない解像度を保ちつつ、極端に大きなグラフ(例: 5000 mm)では縦横比を保って長辺 4096 px に収めてメモリ消費を抑える
  - 256 MB キャッシュの容量計算は、PNG/PDF の生バイト数に加えて表示用 `QImage` の展開バイト数(`image.sizeInBytes()`)の合計で計算する。キャッシュ鍵は `(project.id, len(data), sha256(data), width, height, font_pt, font)` とし、同じ `.gra` を別 `Project` として 2 回置いたときも色・内容が混ざらないようにした
  - グラフの道具(`GraphTool`)は選んですぐ `tool_finished` で選択道具へ戻してから複数選択可能なファイル選択ダイアログを開き、ページ左上 10 mm から 4 mm ずつずらして置く(キャンセル時は何も置かず選択道具に戻る)。窓のキャンバス外へドロップされた場合はページ中央を中心として置く
  - 複数の `.gra` を置いたときは、ページ内に収まるようにクランプした上で 4 mm ずつずらし、すべてを 1 つの履歴で追加して新しく置いたグラフ全部を選んだ状態にする
  - 空の `.gra`(0 バイト)およびフォルダ(名前に `.gra` が付くものを含む)は置かずに理由を出し、読めないファイルが混ざったときは読めたものだけ配置した上で置けなかった名前と理由を警告ダイアログでまとめて出す
  - 同じ依頼内容で失敗したグラフを位置だけ動かした場合は無限に頼み直さず、大きさ・書体・文字サイズが変わったときや元に戻したときに再評価する。絵が 1 度も無い状態で失敗したときは枠内に「描けませんでした」と赤い「!」を出し、前の絵があるときは前の絵の上に赤い「!」を重ね、どちらもマウスを乗せると失敗理由のツールチップが出る
  - 大きさを変えている途中で余白(左+右、または上+下)より小さく縮んで枠の幅や高さが 0 以下になるときは、負の枠を作らず枠なし(外側のみ)として扱い、存在しない枠への吸い付きや補助線も出さない
  - 選択・ダイレクト選択のどちらでもグラフをダブルクリックすると、設定欄の「Graphica で直す」と同じ文言「Graphica とは、まだつながっていません」をトースト表示する
- 足した部品(あれば、ライセンスも): なし

### T9 の点検 — 2026-12-26 — Claude(統括)
- 結果: 4つ直して合格。直した不具合には、前の動きだと失敗するテストを付けた(ボタンの見た目を除く)
- 直した不具合:
  - **描いている途中の曲線が、設定の欄で数や印を変えると全部消えた。** 数を確定するとページが作り直され、道具の `cancel()` が呼ばれていた。道具に `document_replaced(same_page=…)` を足し、曲線は同じページなら描きかけを続ける(ほかの道具は今までどおり取り消す)
  - 点を足す・消すの後に「元に戻す」と、同じ番号の別の点が選ばれたまま残り、次の Delete で違う点が消えた。点の数が変わったら、選んだ点を外す
  - 選択の道具でまとまりを選んでからダイレクトに替えて中の1つを押しても、1つにならなかった。持ってきたまとまりのときは、押した1つだけを選ぶ。ダイレクトで自分でいくつか選んだときは、今までどおり基準が変わる
  - 押せない「まとめる」「ばらす」が、押せるように見えた。薄くした
- 自分で試したこと: でたらめな操作を2通りで計 9,660 回(全部戻すと最初の状態。保存して開いても同じ)、曲線 400 本で範囲と見えている線のずれが最大 0.0006 mm(線を 300 分割して比べた粗さ)、明るい配色の絵
- 分かっていて残したこと:
  - まとまりの1つだけを複製する、または1つを残して消すと、1つだけの「まとまり」が残る。選択の道具では設定が出ないので、「ばらす」を押すかダイレクトで選ぶ。T10 の重ね順を作るときに決める
  - `overlay.py` が 500 行、`geometry.py` が 490 行になった。T10 では足さず、新しいファイルに分ける
  - 画面のテストを全部通した後、プロセスの終了のところで、たまに落ちた → 「T10 前半の点検」で片づけた
  - 本物のマウスと、暗い配色の絵(B4 で見る)
- 下の T9 の「決めたこと」は、全部そのまま採用した

### T9 曲線・ダイレクト選択・まとめる — 2026-12-26 — Antigravity
- コミット: 未コミット(指示によりコマンド・テスト・コミット・push 未実施。統括の Claude 側で実施予定)
- 作ったもの:
  - `src/folica/model/geometry.py`: `curve_segments(points, closed)`・`eval_cubic`・`curve_bounds`(3 次ベジェ極値まで含めた外接矩形、線の太さなし)・`curve_has_nonzero_span`・`curve_nearest_point` を追加し、`item_bounds` の `Curve` 計算を `curve_bounds` に統一(Qt なし)
  - `src/folica/model/edit.py`: `group_items` が、すでに 1 つのまとまりだけの選択(引数 `group_id=None`)では何も変えず元の `Document` を返すように修正(重ね順不変)
  - `src/folica/ui/canvas/items.py`: `make_catmull_rom_path`・`_FolicaShapeItem._compute_bounding_rect`・`_hit_curve` をすべて `geometry.curve_segments` 系に統一(`make_catmull_rom_path` の名前は維持、`shows()` は `Curve` の不変性から変更時に再生成されることを確認)
  - `src/folica/ui/canvas/curve_overlay.py`・`overlay.py`: ダイレクト選択時の曲線点ハンドル(四角印・選択点強調)と描きかけ曲線プレビュー(次の線の薄い予告・閉じる輪印)を別ファイルへ分離して追加。ダイレクト選択時はまとまり枠を広げず 1 つずつ選択枠を出すように対応
  - `src/folica/ui/tools/base.py`・`select.py`・`curve.py`・`direct.py`・`__init__.py`: `CanvasTool.finish()` を追加し、`CurveTool`(点クリック・吸い付き・同一点/長さ 0 防止・8 px 以内で閉じる・Enter/ダブルクリック確定・Backspace で 1 点戻る・Esc キャンセル・保存/閉じる/ページ切替/道具切替で 2 点以上確定)と `DirectTool`(`SelectTool` 継承、`ArrowEndpointSession` 共有、まとまり内単独選択・移動・囲み・そろえる `ungrouped=True`、曲線点の移動/線ダブルクリックで追加/選択点 Delete 削除(開 2 点・閉 3 点保護)、文字/箱ダブルクリックで `view.text_editor.start_at` 編集、選択道具復帰でまとまり全体を選択)を実装・登録
  - `src/folica/ui/canvas/view.py`・`text_edit.py`・`shortcuts.py`・`arrange_controller.py`・`inspector/sections.py`・`inspector/panel.py`・`inspector_controller.py`・`main_window.py`: `finish_editing()` に `finish_active_tool()` を追加、`Ctrl+G`/`Ctrl+Shift+G` と設定欄の「まとめる」「ばらす」ボタンを接続、`ArrangeController`/`InspectorController` をダイレクト選択の `ungrouped=True` と連動、`TextEditor._begin` でダイレクト選択時の単独選択を維持、`delete_selected`/`duplicate_selected`/`nudge_selected`/`group_selected`/`ungroup_selected` の先頭で `finish_editing()` を呼ぶように統一
  - テスト: `tests/model/test_t9_curve_group.py`・`tests/ui/test_curve_direct_group.py` を追加。既存テストは仕様変更に合わせて最小限更新(`tests/model/test_geometry.py` の曲線外接範囲を極値込みに更新、`tests/ui/test_main_window.py` の未実装一覧から実装済みの「ダイレクト」「曲線」を除外、`tests/ui/test_inspector.py` のまとめる/ばらす確認を実動作検証へ更新)
- check.py の結果: 未実行(指示によりコマンド・テスト未実行)
- 手で確かめたこと: なし(自動テスト・実機確認とも未実施)
- できていないこと・分かっている不具合:
  - `scripts/check.py`(ruff と pytest)の実行、実機でのマウス・キーボード・表示倍率確認、コミット・push は未実施(統括の Claude 側で実施予定)
  - T10 の機能(仮のグラフ・`FakeRenderer`・(a)(b) 番号・重ね順一覧・見本ファイル)は未実装
- 計画と変えた所と、文書に無く決めたこと:
  - `overlay.py` の肥大化を抑えるため、曲線の点ハンドルと描きかけ曲線プレビューの描画を `arrow_overlay.py` と同様に `ui/canvas/curve_overlay.py` に分離した
  - `powerpoint/item_shapes.py` は自前の `curve_segments` を持っており `items.py` を参照していなかった(指示により `powerpoint/` 配下は変更していない)。`items.py` の `make_catmull_rom_path` の名前は互換性のため残し、中身を `geometry.curve_segments` 呼び出しに一本化した
  - `CurveTool` で 3 点以上から最初の点 8 px 以内を押して閉じたときの塗りは、`tasks-t5-t10.md` T9 の「最初の値は `#1F77B4` 1.5 pt、塗りなし」を正として `fill=None` にした(見本では閉じると薄い青で塗るが文書を優先)
  - 描きかけ曲線で 1 点しか無いときに Enter・ダブルクリック・保存・ページ切替・道具切替を行った場合は、長さ 0 の見えない要素を作らないため何も確定せず描きかけを破棄する
  - 曲線の連続する点や吸い付き先が前の点から 0.1 mm 未満になる場合は吸い付きを外し、それでも 0.1 mm 未満なら重複点を足さない。確定時・点移動時・点削除時にも広がりが 0.1 mm 未満の退化曲線を作らないようにした
  - 曲線の描きかけ中に `Delete` を押しても、背景で選ばれている要素を誤って消さないよう無視する(`Backspace` は 1 つ前の点に戻す)
  - ダイレクト選択で曲線 1 つだけを選んだとき(非ロック)は外接枠の代わりに全点の四角ハンドルを出し、選んだ点だけ青く塗りつぶす。点が選ばれている間の `Esc` はまず点の選択を外し、次の `Esc` で要素の選択を外す
  - ダイレクト選択で線の上をダブルクリックしたとき、既存の点ハンドル上または隣接点から 0.1 mm 未満なら重複点を足さず、それ以外は `curve_nearest_point` で求めた曲線上の最寄り点(区間番号 + 1 の位置)に点を挿入してその点を選ぶ
  - ダイレクト選択でまとまり内の要素を 1 つだけ選んだときは、設定欄もその要素単体の設定(位置・大きさ・塗り・線等)を開けるようにし、`TextEditor` でダブルクリック編集したときもまとまりへ広げずその要素だけの選択を保つようにした
  - 設定欄の「まとめる」「ばらす」ボタンは、1 つのまとまりだけのときは「まとめる」を無効・まとまりが無いときは「ばらす」を無効にした
  - `tests/ui/test_main_window.py` の未実装確認一覧には残りの未実装ボタン 8 件がすべて既に入っていたため、実装済みの「ダイレクト」「曲線」の 2 行を外した
- 足した部品(あれば、ライセンスも): なし

### T8 の点検 — 2026-12-26 — Claude(統括)
- 結果: 2つ直して合格。ruff と 658 件のテストが通過
- 直した不具合(どちらも、前の動きだと失敗するテストを付けた):
  - 吸い付いた先がもう片方の端と重なると、長さ 0 の見えない矢印ができた(同じ角どうし、四角の中からその中心や縁へ、端の印をもう片方の端の上で離したとき)。重なるときは吸い付かず、それでも 0.1 mm より短ければ作らない
  - 片方だけつながった矢印を、ほかのものと一緒に引くと、動かない端まで動く前提で吸い付き、合っていない線が出た。本当に動く所(つながっていない端)だけで計算する
- 直したテスト: 丸につないだ端を、四角のときの数字と比べていた。`QTest.keyClicks` に日本語を渡すとテストのプロセスごと落ちるので、日本語入力の確定の知らせに替えた(**`QTest.keyClicks` には英数字だけを渡す**)
- 自分で試したこと: でたらめな操作 1,379 回(途中の Esc、消す、元に戻す、道具の切り替えを含む。全部戻すと最初の状態。保存して開いても同じ)、要素 200 個で1回の動き 3.8 ミリ秒、明るい配色の絵
- まだのこと: 本物のマウスでの確認、暗い配色の絵(B4 で見る)
- 下の T8 の「決めたこと」は、全部そのまま採用した

### T8 四角・丸・矢印 — 2026-12-26 — Antigravity
- コミット: 統括の Claude が点検してコミットした
- 作ったもの:
  - `src/folica/model/geometry.py`: `box_contains_point`・`hit_test_box`(非表示・グラフ・文字を除外し最前面の四角・丸を判定、まとまり内も対象)・`drag_box_rect`(4 mm 下限・正方形)・`constrain_angle_45`(45 度刻み)を追加(Qt なし)
  - `src/folica/model/align.py`: `compute_point_snap`・`compute_box_draw_snap`・`compute_arrow_end_snap` を追加。`compute_move_snap` で両端接続矢印は移動量 0・線なし、片端接続矢印は未接続端のみで吸い付くように調整
  - `src/folica/model/edit.py`: `move_items` が矢印の接続を尊重するように修正(両方つながっていれば動かさず同じ `Document` を返し履歴を増やさない、片方なら未接続端のみ動かす。`duplicate_items` のずらしは維持)
  - `src/folica/ui/canvas/arrow_overlay.py`・`overlay.py`: 矢印 1 つ選択時(非ロック)の両端丸ハンドル(直径 9 px、接続=塗りつぶし・未接続=白)と、接続先四角・丸の青い強調枠を別ファイルへ分離して追加
  - `src/folica/ui/tools/shape.py`: `RectTool`(角丸 1.5 mm)と `EllipseTool`(角丸 0 mm)。塗り `#E6EEF0`・線 `#0F4C5C` 1 pt、Shift で正方形/正円、4 mm 下限、3 px 閾値、吸い付き(Alt で解除)、寸法 `wh`、Esc キャンセル、描画後に選択して選択道具へ復帰
  - `src/folica/ui/tools/arrow.py`: `ArrowTool`(線 `#333333` 1.2 pt・終わり矢じり、Shift で 45 度刻み、四角・丸への接続と青枠表示、同箱同士の接続禁止、3 px 閾値、Esc キャンセル)と、`SelectTool`/将来のダイレクト道具で共有する `ArrowEndpointSession`(端点丸ハンドルでの再接続・解除)
  - `src/folica/ui/tools/__init__.py`・`select.py`: `TOOL_CLASSES` へ `arrow`・`rect`・`ellipse` を登録し、`SelectTool` に端点ドラッグ委譲と両端接続矢印の本体移動抑止を追加
  - テスト: `tests/model/test_t8_geometry.py`・`tests/ui/test_shape_arrow_tools.py` を追加。`tests/ui/test_main_window.py` の未実装確認の「丸」「四角」を「曲線」「コピーのしかたを選ぶ」に差し替え、`tests/model/test_edit.py` の `move_items` テストを T8 仕様に合わせて拡張
- check.py の結果: 未実行(指示によりコマンド・テスト未実行)
- 手で確かめたこと: なし(自動テスト・実機確認とも未実施)
- できていないこと・分かっている不具合:
  - `scripts/check.py`(ruff と pytest)の実行と、実機でのマウス・キーボード・表示倍率確認は未実施(統括の Claude 側で実施予定)
  - ダイレクト選択の道具自体は T9 のため未実装(`ArrowEndpointSession` は `SelectTool` から継承・共有できる形にした)
- 計画と変えた所と、文書に無く決めたこと:
  - `overlay.py` の行数を抑えるため、矢印端点丸ハンドルと接続先青枠の描画を `ui/canvas/arrow_overlay.py` に分離した
  - 矢印を 1 つだけ選んだとき(非ロック)は外接四角枠の代わりに両端の 9 px 丸ハンドルのみを表示する(見本と同じ。ロック時は外接枠のみ表示しハンドルを出さない)
  - 矢印を描いている間と端点ハンドルを引いている間の寸法は、既存の `CanvasOverlay` の `wh` 寸法線を使う
  - 矢印を新規作成・端点ドラッグで確定するとき、`arrow_endpoints` の見えている端点を `x1, y1, x2, y2` にも書き込んでおく。同じ相手につながったまま離した場合は元の矢印をそのまま残し履歴を増やさない
  - 矢印の道具で操作していない間も、四角・丸にマウスを乗せると接続できる目印として青い枠を出し、道具を替えると消す
  - Shift で 45 度制約中は、45 度にそろえた先の位置で接続先の四角・丸を判定する(見た目の先端が指す相手と食い違わないように)
  - 接続先の重なり判定で最前面の四角・丸がもう片方の端と同じ相手だった場合は、下の箱へすり抜けさせず接続なし(`None`)とする
  - `edit.move_items` の T8 変更に合わせ、`tests/model/test_edit.py` の `test_move_items_respects_lock_and_shifts_all_types` は両端接続(`a1`)の非移動と、未接続・片端接続矢印の移動を併せて検証する形に更新した
- 足した部品(あれば、ライセンスも): なし

### T7 と D3 の点検 — 2026-12-26 — Claude(統括)
- 結果: どちらも、そのまま `main` に入れた(Pull Request の 5 と 6)。合わせた状態で 638 件が通過
- 自分で試したこと: 外の四角を押して確定、変換中に別のものを選ぶ、打っている途中の保存・閉じる、貼り付けの変な文字、でたらめな操作 600 回(全部戻すと元の文字になる)、明るい・暗い配色の絵。D3 は、コードと、本物の PowerPoint の前後の絵を見た(入れ替えは自分では動かしていない)
- 直したこと: 四角を選んだ後に文字を選ぶと、設定の囲みが縦に伸びた(テスト付き)
- 後で考えること: 最初の書体が Arial なので、日本語を打つといつも「この書体に無い文字」と赤く出る。間違いではないが、うるさいかもしれない
- できていないこと: 本物の日本語入力での確認(ユーザーに頼む)

### T7 文字 — 2026-12-26 — Claude
- コミット: 7321c37(計算)、93ef486 と 45c2739(画面)、この記録のコミット
- 作ったもの:
  - `model/richtext.py`: 足す・消す・段落を分ける・上付き・下付き・太字・斜体(Qt なし)
  - `ui/canvas/text_layout.py`: 文字の置き場所。表示・大きさ・カーソル・クリックした場所で同じ計算を使う。切り出す前の描き方と、大きさも絵の画素も同じだと確かめた(書体3つ、そろえ3つ、文字と四角)
  - `ui/canvas/text_edit.py`(始めてから確定まで)、`text_buffer.py`(文字・選んだ範囲・編集の中の元に戻す)、`text_input.py`(キー・変換・マウス)、`text_marks.py`(カーソルなどの絵)、`text_breaks.py`(見た目の1文字)
  - `ui/tools/text.py`、選択の道具のダブルクリック。`TOOL_CLASSES` の足し方は変えていない
  - `ui/text_bar.py`・`text_bar_controller.py`・`symbols.py`: 小さな帯、特殊文字、最近使った8個
  - `ui/inspector/missing.py`: 「この書体に無い文字」の知らせ
- check.py の結果: `591 passed in 42.56s` / `check.py: OK (ruff + pytest passed)`(T7 で 114 件増えた)
- 手で確かめたこと: 自動テストと、窓の絵(明るい・暗い、表示の倍率 100% と 150%)。打っている途中の保存・閉じる・ページを替える・そろえる・大きさ/書体/色/そろえの変更で、文字と書式の両方が残ること。守りを1つずつ外すとテストが落ちること。76 個置いたページで、1文字は中央値 4 ミリ秒
- できていないこと・分かっている不具合:
  - **本物の日本語入力では、まだ確かめていない**(`QInputMethodEvent` を送るテストだけ)。見てほしい所: 変換の候補が文字のすぐ下に出るか、変換の途中で外をクリック・Ctrl+S したとき文字が二重にならないか、「変換」キーでの再変換
  - 本物のマウスとキーボード、倍率 200% での確認。日本語の配列での Ctrl+Shift+; と Ctrl+Shift+−
  - ダイレクトの道具はまだ無い。T9 で作るとき、`mouse_double_click` から `view.text_editor.start_at(場所)` を呼べば打ち直せる
  - 文字を1つ打つたびに、Ctrl+Z で1つ戻る(まとめては戻らない)
  - 文字が大きくて上下左右のどこにも空きが無いと、特殊文字の一覧は文字に重なる(窓の外には出ない)
- 計画と変えた所と、文書に無く決めたこと:
  - イベントは `view.event()` などの上書きではなく、打っている間だけ付ける受け口(`text_input.py`)で受ける。`view.py` を大きくしないため。働きは指示書と同じ
  - 数の欄を触っても、編集は終えない。値が決まったときに、文字を確定してから変える
  - まだ何も打っていない文字の書式を変えたときは、確定せずに続ける(確定すると、空なので消えてしまう)
  - 空白と改行だけの文字も「空」とみなして消す(見本と同じ)
  - 上付き・下付きの後で改行すると、次の行は普通の高さから始まる
  - 変換を始めても、選んでいた文字は確定するまで消さない。変換をやめれば元に戻る
  - まとまりの中の文字を打ち直しても、選んでいるのはまとまりのまま
  - 帯に、見本の「完了」ボタンは付けていない(計画書の表に無いため)
  - 四角より長い文字も、端まで描くように、絵の範囲を広げた
- ほかに気づいたこと(直していない): 四角を選んだ後に文字を選ぶと、設定の囲みが縦に間のびする(T6 から。`QStackedWidget` が、いちばん高い欄に合わせるため)。`delete_selected` などの先頭に `finish_editing()` が無い(今はキーからしか呼ばれず、打っている間は届かない)。テスト全体が 20 秒から 43 秒になった
- 足した部品(あれば、ライセンスも): なし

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

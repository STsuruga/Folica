# 画面と図形の作り直し(GUI2)

ユーザーと決めた内容(2026-12-26)。見た目と動きの手本は `docs/mockup/gui2.html`(コードは写さない)。食い違うときは、この文書が正。

## 1. 決まったこと

### 画面
- **タブとシートの2段。** タブは名前と大きさを持つ。タブの中に、同じ大きさのシートを何枚でも足せる。左に縦の一覧(1、2、3…)。足す・複製・消す・引いて並べ替え。足すボタンは「＋」の絵だけ。
- 幅と高さを変えると、そのタブのシート全部が変わる。中の物の位置と大きさは変えない。
- (a)(b) は、シートごとに (a) から。同期は、タブやシートに関係なく効く(今と同じ)。
- 前に作ったファイルは、1ページが「シート1枚のタブ」になる。
- 上の「無題」のタブと、その横の「+」は無くす。ファイル名は上の帯に文字で出す。「新しい図」は新しい窓で開く。
- 上の右のボタンは全部残す(元に戻す、やり直す、保存、スライドのグラフを入れ替える、PowerPoint 用にコピーと▾、書き出す)。
- 左の道具は絵だけ。「選択・図形・描く・入れる」に分ける。カーソルを合わせ続けると、名前と使い方が出る。
- 紙の上と左に mm の目盛り。0 は紙の左上。
- 右下に「全体」、−、つまみ、＋、%。% を押すと、その場に一覧が出る(全体に合わせる・400・200・100・66・50・33、数で決める)。**別の窓は開かない。**
- つまみで決める値は、どれも横の数値を押すと打ち込める。
- 書体は、この PC に入っているものを全部選べる。よく使うものを上に置く。
- 書き出しは「このシート」「このタブの全シート」「選んだシート」。PDF は1つのファイル、PNG などはシートごとに1つ。

### 図形
- 塗りの透明度 0〜100%。PowerPoint でも透ける。
- 角の丸み: 角の内側の丸い印を引くと4つとも変わる。印を1つ押して選んでから引くと、その角だけ。数でも入れられる。
- 多角形: 角は3〜12。描いた後も変えられる。Shift で正多角形。
- 矢印の先: 三角・細い三角・開いた矢・ひし形・丸・なし。大きさは小・中・大。始まりと終わりで別々。曲線にも付く。PowerPoint でも直せる。
- そろえる: 「基準を動かさない」の印。最初は付いている。外すと、選んだもの全体の端や中心に、全部が合う。

### アンカーポイント
- クリックで角の点、押したまま引くと曲がる点(方向線が2本)。ダイレクト選択で点と方向線を動かす。Alt+クリックで角と曲がりを切り替える。線の上に点を足せる。Delete で点を消す。
- 四角・丸・多角形の点を動かすと、自由な形に変わる(角の丸みと角の数は無くなる)。

## 2. 余白と大きさの決まり

Ant Design、Atlassian、Carbon、Fluent 2、Apple の配置の決まりを読んで決めた(2026-12-26。Material 3 は読めなかった)。どれも「小さな単位の倍数でそろえる」「近いものは詰め、まとまりの間は空ける」「道具と設定の幅は決めておき、紙の所だけが伸び縮みする」。

- 余白と大きさは **4 px の倍数**。使うのは 4・8・12・16・24・32・40・48。1〜2 px の線や枠は別。
- 4: 並んだ絵のボタンの間。8: 名前と欄、欄どうし、絵と文字の間。12: 帯の左右の端。16: 設定の端。24: 設定のまとまりの間。
- まとまりは、枠で囲まず、見出しと 24 px の空きで分ける。
- 押せるものは 32×32 以上(下の帯だけ 24)。
- 高さ: 上の帯 48、タブの帯 48、そろえる帯 40、下の帯 32、目盛り 20。幅: 道具 48、シートの一覧 136、設定 300。

## 3. 作る順

1. 画面(この文書の「画面」から、書き出しを除いたもの)
2. 図形と、まとめて書き出し
3. アンカーポイント

## 4. 画面の部品の割り当て

| 班 | ファイル |
|---|---|
| 目盛りと倍率 | `src/folica/ui/rulers.py`、`src/folica/ui/zoom_bar.py`、`tests/ui/test_rulers.py`、`tests/ui/test_zoom_bar.py` |
| シートの一覧 | `src/folica/ui/sheet_list.py`、`tests/ui/test_sheet_list.py` |
| 司令塔 | 上に無いもの全部(`model/`、`theme.py`、`main_window.py`、`tool_rail.py`、`header.py`、`page_tabs.py`、`tests/` の直し) |

見た目の指定(QSS)は `theme.py` に司令塔が書く。班は、下の objectName と role を付けるだけ。色を直接使って描くのは `rulers.py` だけで、色は `ThemePalette` から取る。絵のボタンは `role="icon"`(`header.py` の `_icon_button` と同じ作り)、`setFocusPolicy(TabFocus)`、`PointingHandCursor`。

### rulers.py
- `tick_steps(px_per_mm: float) -> tuple[float, float]`: 数字を書く間隔と、短い線の間隔(どちらも mm)。数字の間隔は 1・2・5・10・20・50・100・200・500… から、画面で 46 px 以上になる最小のもの。短い線はその 1/5。
- `RulerFrame(view: PageCanvasView, parent=None)`: `QFrame`、objectName `rulerFrame`。左上の角 20×20(「mm」と書く)、上の目盛り(高さ 20)、左の目盛り(幅 20)、残りに `view`。余白と間隔は 0。
- 目盛りは、描くたびに `view.viewportTransform()` から位置を求める(覚えておかない)。0 は紙の左上。負の側にも描く。数字は小数の余分な 0 を付けない。左の目盛りの数字は、下から上へ読む向き。
- `view.zoom_changed`、2つのスクロールバーの `valueChanged` と `rangeChanged`、`view.viewport()` の大きさの変化で描き直す。
- `view.viewport()` の上のカーソルの位置を、両方の目盛りに細い線で出す。離れたら消す。イベントは横取りしない(イベントフィルタは必ず False を返す)。
- `update_icons(palette)`: 色を替える。

### zoom_bar.py
- `ZoomBar(parent=None)`: `QWidget`、objectName `zoomBar`。合図 `zoom_requested(float)`(1.0 が 100%)と `fit_requested()`。左から `fit_button`「全体」、`minus_button`、`slider`(幅 128)、`plus_button`、`percent_button`(幅 52、右寄せ)。高さは全部 24。
- 倍率の下限と上限は `folica.ui.canvas.view` の `MIN_ZOOM`・`MAX_ZOOM`。つまみは対数(中央付近で細かく動く)。−と＋は 1.25 倍ずつ。
- `set_zoom(zoom: float, fitted: bool = False)`: 表示だけを合わせる。合図は出さない。% は `round(zoom*100)`。
- `percent_button` を押すと、`ZoomPopup`(`QFrame`、objectName `zoomPopup`、`Qt.WindowType.Popup`)を、ボタンの右端にそろえて上に出す。題名の付いた窓は出さない。画面の外にはみ出さない。中は、「全体に合わせる」、400%・200%・100%・66%・50%・33% のボタン(`role="zoomChoice"`、今の倍率には `active` を True)、線、「数で決める」の欄(`QLineEdit`、objectName `zoomInput`、右に %)。開くと欄に今の数が入って選ばれている。
- 欄は Enter で決まる。全角の数字と「%」が付いた数も受け取る。下限と上限を外れたら近い方にする。数でないものは、何もせず閉じずに `error` を True にする(`QLineEdit[error="true"]` の見た目は今ある)。Esc で閉じる。
- `update_icons(palette)`: −(`minus`)と＋(`plus`)の絵を作り直す。`minus.svg` は司令塔が置く。

### sheet_list.py
- `SheetList(parent=None)`: `QFrame`、objectName `sheetList`、幅 136。合図 `sheet_selected(str)`、`add_requested()`、`duplicate_requested()`、`delete_requested()`、`moved(str, int)`(動かしたシートの id と、入れた後の番号 0〜)。
- 中は、縦に送れる一覧(`QScrollArea`、objectName `sheetScroll`)と、下に `add_button`(`plus`)、`duplicate_button`(`copy`)、`delete_button`(`trash`)。ツールチップは「シートを足す」「シートを複製」「シートを消す」。
- `set_sheets(pages: tuple[Page, ...], current_id: str)`: 1枚につき `SheetCard`(`QFrame`、objectName `sheetCard_<id>`、`role="sheetCard"`、`active` は今のシートだけ True)。左に番号(幅 20)、右に絵(幅 92、高さは紙の縦横比どおり。24〜160 に収める)。**id の並びと大きさが同じなら作り直さず、`active` だけを変える**(作り直すと、引いている途中や送った位置が失われる)。1枚だけのときは `delete_button` を押せない。
- `set_thumbnail(page_id: str, image: QImage)`: その絵を差し替える。無い id は無視する。絵が来るまでは白い紙。
- 今のシートが見える所まで、自動で送る(選ばれたシートが変わったときだけ)。
- 左ボタンで押して離すと `sheet_selected`。`QApplication.startDragDistance()` より動いたら並べ替えになり、入る所に線(objectName `sheetDropLine`)を出し、離すと `moved`。同じ所なら出さない。Esc で取りやめる。引いた後の離しでは `sheet_selected` を出さない。`QDrag` は使わず、マウスの動きで作る。一覧の上下の端に近づいたら送る。
- キー: カードにキーの行き先があるとき、上下で前後のシート、Enter と Space で選ぶ。
- `update_icons(palette)`。

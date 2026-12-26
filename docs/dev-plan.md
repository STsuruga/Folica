# Folica 開発計画(詳細)

作る人(Antigravity、Claude、人)が、これだけ読めば作り始められるように書いた。
**T5〜T10 を作るときは、[tasks-t5-t10.md](tasks-t5-t10.md) も必ず読む**(今あるコードのどこにどう足すか)。
機能の決まりは [spec.md](spec.md)、背景と先の見通しは [plan.md](plan.md)、試して分かったことは [trial-results.md](trial-results.md)、
渡し方は [handoff.md](handoff.md)。**画面の動きの手本は [mockup/index.html](mockup/index.html)。** 食い違ったら、この文書を正とする。

## 1. 進め方

| 区切り | 作るもの | 作る人 | 進む条件 |
|---|---|---|---|
| A たたき台 | 画面、置く、そろえる、文字、図形、曲線、保存。**グラフは仮の絵** | Antigravity(Gemini)と Claude。統括の Claude が振り分ける | 5章の T1〜T10。**T1〜T10 は作って点検も済んだ(2026-12-26)** |
| B 引き取り | 中身とテストの点検、直し | Claude | 全部のテスト、手で触る確認 |
| C Graphica とつなぐ | 描く役、`.gra` を置く、大きさを変えて描き直す、ダブルクリックで編集、PDF 書き出し | Claude(G1〜G3 は Graphica の計画チャット) | 直して保存すると差し替わり、PDF になる |
| D PowerPoint | SVG を部品として読む、貼る、ファイルに書き出す、グラフだけ入れ替える | Claude | 本物の PowerPoint で、試しと同じ確認が通る |
| E 仕上げ | PNG・TIFF・SVG、自動保存と復旧、データを抜いて保存、配布 | 後で決める | 段階1の終わり |
| F 段階2 | 文字のまとめ替え、論文用とスライド用のページと同期、画像、部品集 | 後で決める | 使ってみてから |

A に入れないものは、試しで難しさが分かっている所(別のソフトとのやりとり、書き出しの正しさ)。**A では、手を出さずに差し込み口だけ用意する。**

## 2. 見本を触って出た改善点(ユーザー、2026-12-25)

見本は直してある。アプリでも同じにする。

| 出た点 | 決めたこと | 作る所 |
|---|---|---|
| 文字を編集すると、欄がひどく大きくなる | **その場で、見えている大きさのまま**打つ。枠は文字の長さに合わせて伸び縮みする。別の入力欄は出さない | T7 |
| 上付き・下付き・特殊文字 | 文字のそばに小さな道具を出す: x²、x₂、斜体、特殊文字の一覧。見たままで打てる。記号の書き方(`^{}` など)は使わせない | T7 |
| 位置合わせの基準が分からない | 基準は**1つに決め、画面に出す**。2つ以上選んだら最初に選んだものが基準で、動かない。「基準」の札と太い枠を付ける。1つだけならページが基準。ボタンに触れると、動く先を点線で予告する | T5 |
| 位置と大きさの区別がつきにくい | 「位置」と「大きさ」を別の囲みにし、欄の左に「左から・上から・幅・高さ」と書く。欄を選ぶと、図の上にその長さの線と数字が出る | T6 |

## 3. 作りの決まり

### 使うもの

| | |
|---|---|
| 言語 | Python 3.13(`requires-python = ">=3.11"`) |
| 画面 | PySide6 6.11 系。QML は使わず、Widgets と QGraphicsView |
| テスト | pytest。画面の操作は `PySide6.QtTest` |
| 点検 | ruff(1行 140 字まで) |
| A で足してよい部品 | 上の3つだけ。ほかが要るときは、入れる前にユーザーに聞く |
| D で使う部品 | python-pptx、lxml、pywin32(Windows だけ)。`powerpoint/` の中だけで使う(lxml は、SVG を組み立てる `export/` でも使う) |
| 画像に使う部品 | Pillow。`powerpoint/` と、画像の読み込みと加工、PNG・TIFF の書き出しで使う(2026-12-26 にユーザーが了承) |
| C4 で使う部品 | pypdf(BSD-3)。`export/` の中だけで使う(2026-12-26 にユーザーが了承) |
| E4 で使う道具 | PyInstaller と Inno Setup 6。配布用のファイルを作るときだけ使う(2026-12-26 にユーザーが了承) |

matplotlib と Graphica の部品は読み込まない。AGPL のコードは写さない(Tavotto を含む)。

### フォルダ

```
pyproject.toml
src/folica/
  __main__.py          起動(図のファイルを付けて起動すると開く)
  receive.py           Graphica の「Folica に送る」の使い。開いている Folica に渡す(F)
  self_check.py        まとめた Folica に、部品の欠けがないか確かめる(E4)
  model/               Qt を読み込まない。ここだけでテストできる
    document.py        ページと、置いたものの型
    geometry.py        範囲、枠、矢印の端、曲線
    align.py           吸い付き
    arrange.py         そろえる、間隔、幅・高さ(T5)
    richtext.py        文字の足し引きと書式(T7)
    numbering.py       (a)(b) の番号(T10)
    scale.py           いくつかの要素を、比を保って一緒に大きくする(F)
    templates.py       ひな形。グラフと画像を決まった並びに置き直す(F)
    part_library.py    部品を作る・置く・ファイルに入れる(F)
    edit.py            足す・動かす・消す・まとめる・重ね順(新しい Document を返す)
    history.py         元に戻す・やり直す
    storage.py         .fol の読み書き
    backup.py          自動保存の控えの読み書き(E2)
    graph_edit.py      Graphica で直すための作業用ファイル(C3)
    renders.py         グラフの最後の絵(C2)
    sync.py            同じグラフの同期を切る・入れる(F)
    picture.py         画像の切り抜きとスケールバーの計算(F)
    image_data.py      画像を読み、設定どおりの見た目にする(F)
  parts/               最初から入っている部品の絵。Qt を読み込まない(F)
  render/
    base.py            グラフを描く人の口(GraphRenderer)
    fake.py            仮の絵を描く人
    protocol.py  worker_process.py  graphica.py    Graphica の描く役とのやりとり(C1)
    locate.py          描く役のある Graphica を探す(C2)
    launch.py          Folica の部品の場所を渡さずに、Graphica を起動する(E4)
  export/pdf.py        1ページの PDF を作る(C4)
  powerpoint/          グラフと図を PowerPoint に渡す(D。Claude が作る。画面の作業では変えない)
  ui/
    main_window.py  header.py  tool_rail.py  align_bar.py  arrange_controller.py  page_tabs.py  shortcuts.py  file_ops.py  theme.py  icons.py
    inspector/(panel.py  fields.py  sections.py)  inspector_controller.py  layers.py(T10)
    backup_controller.py  backup_dialog.py            自動保存と復旧(E2)
    graph_edit_controller.py  graph_edit_restore.py  graph_edit_dialog.py  Graphica で直す・取り戻す(C3)
    export_controller.py  export_dialog.py            書き出し(C4・E1)
    powerpoint_controller.py  powerpoint_dialog.py    PowerPoint へのコピーと入れ替え(D)
    graph_svgs.py                                     グラフの SVG を集める(D・E1)
    share_controller.py                               データを抜いた写しを保存する(E3。中身は model/share.py)
    sync_controller.py  inspector/sync_card.py         グラフの同期の画面(F)
    picture_controller.py  image_view.py               画像を置く、切り抜く、消す色を選ぶ(F)
    inspector/picture_cards.py  canvas/picture_item.py  画像の設定と、描き方(F)
    update_controller.py  update_dialog.py             新しい版の知らせと「今すぐ更新」(中身の読み方は model/update_info.py)
    parts_controller.py  parts_panel.py                部品集の一覧、登録、受け渡し(F)
    canvas/  view.py  items.py  overlay.py  text_layout.py  text_edit.py  text_buffer.py  text_input.py  text_marks.py  text_breaks.py
    text_bar.py  text_bar_controller.py  symbols.py      文字を打つときの小さな帯と、特殊文字
    tools/   base.py(道具の共通の形)  select.py  shape.py  arrow.py  curve.py  text.py  direct.py  graph.py
  assets/icons/        Tabler Icons(MIT)
  assets/ui/           チェックの印など、画面の部品の絵
packaging/             まとめる設定(folica.spec)と、インストーラーの設定(folica.iss)(E4)
scripts/build_app.py   配布用のファイルを dist/ に作る(E4)
tests/                 src と同じ並び
```

- 1つのファイルは 400 行くらいまで。
- `model/` は PySide6 を読み込まない。文字の幅のように Qt が要る値は、引数で受け取る。

### 単位と向き

- 位置と大きさは **mm**(小数)、左上が原点。文字と線の太さは **pt**(1 pt = 25.4/72 mm)。
- 画面の座標(px)を `model/` に入れない。

### データは書き換えない

- `Document`、`Page`、置いたものは `@dataclass(frozen=True)`、並びは tuple。直すときは `dataclasses.replace` で新しく作る。
- 元に戻すは、前の `Document` を取っておくだけ。1回の操作(押してから離すまで)で1つ。引いている途中は履歴に入れない。
- 画面は `Document` を映すだけ。画面の部品にしか無い情報を作らない。選んでいるものは履歴に入れない。

### 型

```python
Id = str                                   # uuid4().hex[:8]

@dataclass(frozen=True)
class Stroke:  color: str; width_pt: float; dash: str = "solid"        # solid / dash / dot
@dataclass(frozen=True)
class Run:     text: str; script: str = "normal"; italic: bool = False; bold: bool = False   # normal / super / sub
@dataclass(frozen=True)
class RichText:
    paragraphs: tuple[tuple[Run, ...], ...]; font: str; size_pt: float; color: str; align: str = "left"

@dataclass(frozen=True)
class Item:    id: Id; name: str; group: Id | None = None; locked: bool = False; hidden: bool = False   # 共通

Graph(Item)    x y w h; project: Id; font_pt: float | None; font: str | None; keep_ratio: bool
Text(Item)     x y; text: RichText; number: bool = False              # number=True は (a)(b) の番号
Box(Item)      kind: "rect" | "ellipse"; x y w h; radius; fill: str | None; stroke: Stroke | None; text: RichText | None; keep_ratio
Arrow(Item)    x1 y1 x2 y2; from_id: Id | None; to_id: Id | None; stroke; head_start: bool; head_end: bool
Curve(Item)    points: tuple[tuple[float, float], ...]; closed: bool; fill: str | None; stroke

Page           id name width height kind: "paper" | "slide"; items: tuple[Item, ...]        # 後ろほど手前。画面では「シート」
               tab: Id | None = None                                  # 同じ値のページは、続けて並び、名前・大きさ・種類が同じ(1つのタブ)
Project        id file_name data: bytes                                # .gra の中身。書き換えない
Document       pages; projects: Mapping[Id, Project]
```

- 色は `#RRGGBB`。塗りなしは `None`。
- `font_pt` と `font` が `None` なら「Graphica で決めたまま」。
- まとまりは同じ `group` を持つもの同士。まとまりの中のまとまりは作らない。まとまりを含めてまとめ直したら、1つのまとまりになる。

### 保存の形(`.fol`)

zip。A では `folica.json` と `projects/` だけを入れる(`renders/` と `preview.png` は C で足す)。

```json
{"format": 1, "app": "0.1.0",
 "pages": [{"id": "p1", "name": "論文用", "kind": "paper", "width": 180.0, "height": 100.0,
   "items": [
     {"type": "graph", "id": "a1", "name": "グラフ A", "group": null, "locked": false, "hidden": false, "x": 2.0, "y": 7.0, "w": 86.0, "h": 68.0,
      "project": "j1", "font_pt": 8.0, "font": "Arial", "keep_ratio": false},
     {"type": "text", "id": "t1", "name": "文字", "group": null, "locked": false, "hidden": false, "x": 3.0, "y": 2.5, "number": false,
      "text": {"font": "Arial", "size_pt": 8.0, "color": "#111111", "align": "left",
               "paragraphs": [[{"text": "cm"}, {"text": "−1", "script": "super"}]]}}]}],
 "projects": [{"id": "j1", "file": "projects/j1.gra", "file_name": "吸光度.gra"}]}
```

- 上は一部を省いた例。実際の項目は `model/storage.py` にあり、書くときは全部書く。四角と丸の `type` は `box`、矢印は `arrow`、曲線は `curve`。
- 決めた形に無いファイルが zip に入っていると、今の版は開かない。**C で `renders/` などを足すときは、`format` を 2 に上げる。**
- `format` 6 で、ページに `tab` が付いた(同じタブのシート)。シートが1枚ずつのファイルは `tab` を書かず、前の版でも開ける番号のままにする。
- ページの幅と高さは 5000 mm まで。
- **データを失わないことが最優先。** 書く順: 同じフォルダに別の名前で書く → 閉じる → 読み直して、元の `Document` と同じか確かめる → `os.replace`。
  どこで失敗しても、前のファイルは残る。
- `format` 9 で、ページに `margins`(上・下・左・右、mm)が付いた。余白の無いファイルは書かない。
- `format` が 1 より大きければ、開かずに「新しい版の Folica で作られています」と出す。
- 開くときに調べる: zip として読めるか、中の名前が決めた形だけか(`..` や絶対パスは断る)、広げた大きさ(合計 2 GB まで)、数が有限か、
  大きさが正か、色の形、`id` の重なり、指す先があるか。だめなら理由を出し、元のファイルには触らない。
- 保存していない変更があるまま閉じるときは、保存する・しない・やめるを聞く。

### グラフを描く人の口

A では仮の絵、C で Graphica に替える。**画面の側は、どちらか知らない。**

```python
@dataclass(frozen=True)
class RenderRequest: item_id: Id; project: Project; width: float; height: float; font_pt: float | None; font: str | None
@dataclass(frozen=True)
class RenderResult:  request: RenderRequest; image: bytes; pdf: bytes | None; frames: tuple[tuple[float, float, float, float], ...]
                     # image は PNG 300 dpi。frames は軸の枠(左, 上, 幅, 高さ)、グラフの左上から mm

class GraphRenderer(QObject):
    rendered = Signal(object)      # RenderResult
    failed = Signal(object, str)   # RenderRequest, 理由
    def request(self, request: RenderRequest) -> None: ...   # すぐ戻る。描けたら rendered
```

- 同じグラフに新しい頼みを出したら、古い返事は捨てる。失敗したら前の絵を残し、小さな印と理由を出す。
- 仮の絵(`fake.py`): `QImage` に、枠・目盛り・sin の線・軸の名前を描く。色は project の id から決める。
  文字の大きさを u mm とすると、枠は 左 4.3u、上 0.8u、右 0.8u、下 3.4u の余白を除いた所(見本と同じ)。0.2 秒待ってから返す。

## 4. 画面

**2026-12-26 に作り直した。正は [work/gui2.md](work/gui2.md)、動きの手本は [mockup/gui2.html](mockup/gui2.html)。** 下の表は、それに合わせてある。古い見本の並びと違うときは、新しい方に従う。

古い見本: 道具は**左**。絵: [位置と大きさ](mockup/screen-size.jpg)、[文字](mockup/screen-text.jpg)、[そろえる基準](mockup/screen-align.jpg)。

| 場所 | 中身 |
|---|---|
| 上(48 px) | メニュー、ファイル名(変更があれば ●)、元に戻す・やり直す・保存、「スライドのグラフを入れ替える」「PowerPoint 用にコピー ▾」「書き出す」 |
| 左(48 px) | 道具の絵だけ。「選択」「図形」「描く」「入れる」に分け、乗せると名前とキーと使い方が出る |
| 左から2番目(136 px) | 今のタブのシートの一覧。下に、足す・複製・消す |
| 中央 | タブ、そろえる帯、mm の目盛り、シート |
| 右(300 px) | 「設定」と「重ね順」のタブ |
| 下(32 px) | 使っている道具の説明、選んだ数、配色、全体・−・つまみ・＋・% |

- A でまだ動かないボタン(PowerPoint、書き出し、画像、部品集)は、押すと「まだ作っていません」と出す。動いたふりをしない。
- 明るい配色と暗い配色。色は [mockup/template.html](mockup/template.html) の先頭の値を使う。**ページは、暗い配色でも白。**
- 選択の枠と丸は、拡大しても同じ太さと大きさ(px)にする。
- 窓は 1280×720 でも切れない。いちばん小さくて 1120×640。表示の倍率 150% と 200% でもぼけない。

| キー | 動き |
|---|---|
| V / A | 選択 / ダイレクト選択 |
| G T L R O P I | グラフ、文字、矢印、四角、丸、曲線、画像 |
| Ctrl+Z / Ctrl+Y(Ctrl+Shift+Z) | 元に戻す / やり直す |
| Ctrl+D / Ctrl+C・X・V | 複製(4 mm ずらす) / コピー・切り取り・貼り付け(Folica の中だけ) |
| Ctrl+G / Ctrl+Shift+G | まとめる / ばらす |
| Ctrl+A / Delete | 全部選ぶ / 消す |
| 矢印キー / Shift+矢印キー | 0.5 mm / 5 mm 動かす |
| Ctrl+] / Ctrl+[ | 手前へ / 奥へ |
| Ctrl+ホイール、Ctrl++、Ctrl+-、Ctrl+0 | 拡大・縮小、シート全体を表示 |
| Ctrl+N | 新しい図を新しい窓で開く |
| Space を押しながら引く | 画面を動かす |
| Esc | 途中の操作をやめる。何も無ければ選択を外す |

文字を打っている間は、1文字のキーを道具の切り替えに使わない。

## 5. たたき台の作業(T1〜T10)

上から順に、**1つずつ**作る。1つ終わるたびに、テストと点検を通し、コミットし、[handoff-log.md](handoff-log.md) に書く。

### T1. 土台

- `pyproject.toml`、`src/folica/`、空の窓、配色、アイコン。`python -m folica` で開く。
- `python scripts/check.py` で、ruff と pytest を続けて動かす。
- **できた形**: 窓が開いて閉じる。`check.py` が 0 で終わる。`model/` が PySide6 を読み込まないことを調べるテストがある。

### T2. データと保存

- `document.py`、`edit.py`、`history.py`、`storage.py`。新規・開く・保存・名前を付けて保存。
- **できた形**(テスト):
  - 全部の種類を1つずつ入れて保存し、開くと、同じ `Document` になる。日本語のパスと名前でも同じ。
  - 書いている途中と `os.replace` の直前でわざと失敗させても、前のファイルの中身が1バイトも変わらない。
  - `format` が 2 のもの、壊れた zip、`../x` を含むもの、NaN、重なった id、無い project を指すものを、それぞれ理由付きで断る。
  - 元に戻す・やり直すで、`Document` がまったく同じ値に戻る。戻した後に別の操作をすると、やり直しは消える。

### T3. ページの画面

- mm の座標の `QGraphicsScene`。表示の拡大は View の側で行う。ページのタブ、ページを足す(論文 1段 89 mm・2段 180 mm、スライド 16:9 と 4:3)。
- スライドには、題名の場所の目安を薄い点線で出す(保存も書き出しもしない)。
- **できた形**: 拡大はマウスの位置を中心にする。ページ全体を表示できる。ページの幅と高さを数字で変えられる。

### T4. 選ぶ・動かす・大きさを変える

- 選択の道具: クリック、Shift で足す・外す、何もない所から引いて囲む(全部入ったものだけ)。まとまりは丸ごと選ぶ。
- 引いて動かす。角と辺の8つの点で大きさを変える。Shift か「比を保つ」で縦横比を保つ。動きは、3 px 動くまで始めない。
- **吸い付き**: ほかのものの端と中心、ページの端と中心。グラフは外側と**軸の枠**の両方。画面で 6 px 以内。いちばん近いものに付き、線を出す。
  Alt を押している間は吸い付かない。
- 動かしている間は「左から・上から」、大きさを変えている間は「幅・高さ」を図の上に出す。
- **できた形**(テスト): 吸い付きの計算(付く・付かない・2つの候補の近い方)。1回引いて元に戻す1回で戻る。拡大率を変えても、吸い付く距離は画面で 6 px。

### T5. そろえる

- 左・左右の中心・右・上・上下の中心・下、左右の間隔・上下の間隔、幅・高さを基準に合わせる。
- **基準の決まり**

| 選んだ数 | 基準 | 見せ方 |
|---|---|---|
| 1つ | ページ | 帯に「基準: ページ」 |
| 2つ以上 | 最初に選んだもの。**動かない** | 太い橙の枠と「基準」の札。帯に「基準: グラフ A(動かない)」 |
| 2つ以上で「ページに合わせる」に印 | ページ | 帯に「基準: ページ」 |

- 選んだものの1つをもう一度クリックすると、それが基準になる。囲んで選んだときは、いちばん左(同じなら上)のものが基準。
- まとまりは1つのものとして動く。
- グラフを選んでいるときだけ「グラフは軸の枠でそろえる」を出す。最初は印あり。枠の位置がまだ無い(絵がまだ描けていない)グラフは、外側を使う。
- ボタンにマウスを乗せると、動く先を桃色の点線と線で予告する。離すと消える。**予告はデータを変えない。**
- 間隔は、3つ以上のとき。基準は使わず、全体の端から端までの長さを変えずに、隙間を同じにする。
- **できた形**(テスト)。A(10,10,40,30)、B(60,25,20,10)、C(100,5,30,50)、A が基準:

| 操作 | B | C |
|---|---|---|
| 左 / 左右の中心 / 右 | x = 10 / 20 / 30 | x = 10 / 15 / 20 |
| 上 / 上下の中心 / 下 | y = 10 / 20 / 30 | y = 10 / 0 / −10 |
| 左右の間隔(隙間 15) | x = 65 | x = 100(A も動かない) |

  縦に並んだ (0,0,10,10)、(0,12,10,10)、(0,40,10,10) の上下の間隔をそろえると、真ん中の y は 20。

  グラフ G(10,10,80,60)で枠が (14,3,60,45) のとき、A を基準に左をそろえると、枠でなら G の x は −4、外側でなら 10。

### T6. 設定の欄

- 何も選んでいなければページ。1つならその設定。同じ種類がいくつかなら、共通の設定(値が違えば欄を空にし、入れると全部に当たる)。
- **「位置」と「大きさ」は別の囲み。** 見出しにアイコン。欄の左に名前(左から、上から、幅、高さ)、右に mm。大きさに「縦と横の比を保つ」。
- 欄を選んでいる間、図の上に、その長さを桃色の線と数字で出す。
- Enter か欄を出たときに決まる。1回の入力で、元に戻す1回。数でないもの、0 以下の幅などは、赤い枠と理由を出し、前の値を残す。
- **できた形**: 欄から変えても、引いて変えても、同じ `Document` になる。文字の欄を選んでいるときに Delete を押しても、図が消えない。

### T7. 文字

- 道具で置くとすぐ打てる。文字はダブルクリックで打ち直す。四角と丸の中の文字も同じ。
- **その場で、見えている大きさ・書体・色のまま打つ。** 枠は中身に合わせて伸び縮みし、折り返さない。編集を始めても終えても、文字の位置が動かない。
- Enter は改行。Esc、外をクリック、Ctrl+Enter で終わる(見本は Enter で終わるが、アプリでは改行にする)。空にして終えたら消す。
- **文字の道具**を、文字のそばの空いている側に出す。ページや窓の外にはみ出さない。押しても、打っている所と選んだ範囲が外れない。

| ボタン | キー | 動き |
|---|---|---|
| x² / x₂ | Ctrl+Shift+; / Ctrl+Shift+−、ほかの配列では Ctrl+Shift+= / Ctrl+= | 選んだ所を上付き / 下付き。もう一度押すと戻る。選んでいなければ、次に打つ文字から |
| B / I | Ctrl+B / Ctrl+I | 太字 / 斜体 |
| Ω 特殊文字 | | 一覧から入れる。最近使ったものを先頭に |

- 特殊文字: ギリシャ文字(α〜ω、Ω などの大文字)、単位と記号(° ℃ Å µ ± × ÷ · − – ′ ″ ‰ †)、関係と計算(≤ ≥ ≠ ≈ ≡ ∝ ∞ ∂ ∇ ∫ √ ∑ → ← ↔ ⇌ ⊥ ∥ ∠)、
  よく使う(ħ ℓ ①②③④ ◯△□ ●▲■)。
- 上付きと下付きは、大きさ 0.68 倍、上に 0.38・下に 0.18(元の大きさに対して)。
- 貼り付けは文字だけを受け取る。日本語の変換中の Enter と Esc は、変換に使う。
- 書体に無い文字があれば、設定の欄で「この書体に無い文字: ħ」と知らせる。黙って消さない。
- **できた形**(テスト): 「cm」+上付き「−1」が保存して同じに戻る。選んだ一部だけ上付きにできる。上付きの途中に文字を足すと上付きになる。
  編集の前後で、文字の範囲の差が 0.1 mm 以内。改行のある文字も同じ。

### T8. 四角・丸・矢印

- 引いて描く。Shift で正方形・正円、矢印は 45 度ごと。描いたら選択の道具に戻る。
- 塗り、線の色・太さ・種類、角の丸み、中の文字、矢じり(始め・終わり)。
- **つながる矢印**: 端を四角か丸の上で離すとつながる。相手を動かすと付いてくる。端は、相手の中心へ向かう線と相手の外形の交わる所。丸は円周で交わる。
  つながる相手は四角と丸だけ。つながった端は塗りつぶした印にする。相手を消したら、矢印は今の位置に残り、つながりだけ外れる。
- **できた形**(テスト): (0,0,20,10) と (40,0,20,10) をつなぐと、端は (20,5) と (40,5)。相手が (40,40,20,10) なら (15,10) と (45,40)。
  2つを一緒に複製すると、複製同士がつながる。片方だけ複製すると、元のものにはつながらない。

### T9. 曲線・ダイレクト選択・まとめる

- 曲線: 点を順にクリック。Enter かダブルクリックで終わり、最初の点を押すと閉じる。途中は、次の線を薄く見せる。Backspace で1つ前の点に戻る。
- なめらかさは、点 P[i] から P[i+1] の間を、制御点 P[i]+(P[i+1]−P[i−1])/6 と P[i+1]−(P[i+2]−P[i])/6 の3次の曲線にする(端は同じ点を繰り返す)。
- **ダイレクト選択**: まとまりの中の1つを選ぶ。曲線と矢印は点を1つずつ動かせる。線の上をダブルクリックで点を足し、点を選んで Delete で消す(2点は残す)。
  グラフの中の線や文字は選べない。
- まとめる・ばらす。複製すると、新しいまとまりになる。
- **できた形**(テスト): (0,0)、(30,30)、(60,0) の曲線で、制御点は (5,5)、(20,30)、(40,30)、(55,5)。まとまりの中の1つを動かしても、ほかは動かない。

### T10. 仮のグラフ・番号・重ね順・仕上げ

- `.gra` を落とすか、グラフの道具で選ぶと置かれる。中身はそのまま `Project` に入れる(A では中を読まない)。絵は `FakeRenderer`。
- 大きさを変えている間は、前の絵を引き伸ばして見せ、離したら頼み直す。**文字の pt は変わらない。**
- ダブルクリックと「Graphica で直す」は「まだつながっていません」と出す。
- (a)(b) を付ける: グラフと画像に付ける。上から、同じ高さなら左から。もう一度押すと付け直す。元からある番号だけを消す。
- 重ね順の一覧。並べ替え、隠す、動かないようにする(`locked`)。一覧とページの選択が一致する。隠したもの(`hidden`)は、ページで選べず、書き出しにも出ない。
- 見本にある図(論文用と、バンド図のあるスライド用)を作って `samples/first.fol` に入れる。
- **できた形**: 6章の確認が全部通る。

## 6. たたき台の終わりの確認

自動: `python scripts/check.py`。続けて3回とも通ること。

手で(結果を [handoff-log.md](handoff-log.md) に書く。できないものは「できない」と書く):

1. グラフを2つ置き、軸の枠で上をそろえる。基準の方は動かない。
2. グラフの角を引いて小さくする。文字の大きさは変わらない。
3. 「E」と下付きの「C」、「cm」と上付きの「−1」、「α ≥ 5 µm」を打つ。打つ前と後で位置が動かない。
4. 箱を3つ矢印でつなぎ、真ん中を動かす。
5. 曲線を描き、ダイレクト選択で点を動かす。
6. 20 回操作し、20 回元に戻し、20 回やり直す。
7. 保存して閉じ、開き直す。見た目が同じ。
8. 表示の倍率 100% と 150% で、文字とアイコンがぼけない。

## 7. 試しで分かった、はまりやすい所

- **`QT_QPA_PLATFORM=offscreen` では、この PC の書体が使えず、文字が消える。** 文字の幅や絵を調べるテストは `windows` のまま、窓を表示せずに行う。
  全部のテストを流すときは `scripts/check_hidden.py`(見えないデスクトップの上で、分けて同時に流す)。
- QGraphicsScene を mm にすると、`QFont` の大きさが小さすぎて字の間隔が崩れる。書体は 100 px で作り、`pt × 25.4/72 ÷ 100` に縮めて描く。
  `QFont.setHintingPreference(PreferNoHinting)` にする。編集中と表示で、同じ仕組みを使う。
- `QImage` の中身を numpy に渡すときは `.copy()` する。しないと落ちる。
- ファイルを見張るときは、ファイルではなく**フォルダ**を見張る。Graphica は別の名前で書いてから置き換えるため、ファイルの見張りは外れる(C)。
- Qt の SVG 表示は、切り抜きに対応していない。グラフの表示には PDF か PNG を使う(C)。
- 描く解像度を変えると、Graphica の余白が変わる。300 dpi に決める(C)。
- python-pptx の要素は `.text` の意味が違う。XML を写すときは lxml で読み直す(D)。

## 8. 引き取りの後(B〜D)の要点

細かい作業は、A の出来を見てから書く。もとになる試しは動いている。

| 区切り | 作業 | もとになるもの |
|---|---|---|
| B | テストを足す、データを失う道が無いか調べる、画面と `model/` の分かれ方を直す | この文書の3章 |
| C1 | 描く役とのやりとり(合言葉、返事待ち、落ちたときの起動し直し) | [plan.md](plan.md) の8章、`trials/render_worker.py` |
| C2 | `FakeRenderer` を Graphica に替える。保存した直後は PNG、後から PDF | `trials/b_roundtrip.py` |
| C3 | ダブルクリックで Graphica を開き、保存されたら差し替える | `trials/b_roundtrip.py` |
| C4 | PDF に並べて書き出す | `trials/a_page.py` |
| D1 | Graphica の SVG を部品として読む(等高線の切り方、グラデーション、√ の横棒を直す) | `trials/c_native.py` |
| D2 | PowerPoint に貼る。Folica の文字・矢印・曲線も、PowerPoint のものにする | `trials/d_clip.py` |
| D3 | スライドのグラフだけ入れ替える | `trials/d_paste.py`、`trials/d_edge.py` |

C1 の前に、Graphica に G1〜G3 を頼む([plan.md](plan.md) の7章)。

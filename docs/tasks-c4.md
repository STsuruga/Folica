# C4: PDF に書き出す

作る前に、この文書、[dev-plan.md](dev-plan.md) の3章・4章、`trials/a_page.py`(並べ方の試し。通っている)、今のコードを読む。

## 使う人から見た動き

1. 「書き出す」を押す。形を選ぶ画面が出る(並びと文は `docs/mockup/index.html` の「書き出す」に合わせる)。今回動くのは PDF だけ。ほかは、押せない見た目にして「まだ作っていません」と添える。
2. 保存先を選ぶ。初めの名前は「<図の名前>_<ページの名前>.pdf」(使えない文字は `_`)。
3. 今のページが、mm どおりの大きさの PDF になる。グラフも、図形も、線と文字のまま(絵にしない)。終わったら「書き出しました」。

## ファイル

| ファイル | 中身 |
|---|---|
| `src/folica/export/pdf.py` | 1ページの PDF を作る。窓を知らない |
| `src/folica/ui/export_dialog.py` | 形を選ぶ画面 |
| `src/folica/ui/export_controller.py` | 集める、待つ、書く、知らせる |
| テスト | `tests/export/test_export_pdf.py`、`tests/ui/test_export_flow.py` |

`pypdf` は `src/folica/export/` の中だけで使う。

## 決まり

### PDF の中身

- 重ね順どおり。グラフとグラフの間にある図形と文字は、続いている分を1枚の PDF に描き、グラフの PDF と、奥から順に重ねる。図形をグラフの下に置いたら、下に出る。
- 図形と文字は、画面と同じ描き方の関数で描く(画面用と書き出し用を、別に作らない)。選択の枠、案内の線、ページの影、題名の目安、`!` の印、待っている表示は、絶対に入れない。
- 隠したもの(`hidden`)は入れない。グラフの絵の画素を、PDF の代わりに入れない。
- Qt の PDF は、ページの大きさが 1 pt 単位に丸まる。左上でそろえる(`trials/a_page.py`)。できた PDF のページの大きさは、ページの幅と高さから 0.01 mm 以内。
- 文字は文字のまま残り、書体が入っていること(PDF から文字を取り出して確かめる)。
- PDF の情報に、使っている人の名前、フォルダの場所、図のファイル名を入れない。作ったソフトは `Folica`。
- ページからはみ出したものは、ページの端で切れる。

### グラフの PDF をそろえる

- 先頭で `finish_editing()`(False なら書き出さない)と `graph_edit.flush_pending()`。その後の `Document` を1つ取り、**最後までそれを使う**。途中で図が変わっても、混ざらない。
- 使ってよいのは、**今の中身・大きさ・文字の大きさ・書体とぴったり同じ `render_key` の PDF だけ**。古いものや、大きさの違うものを、伸ばして使わない。
- 無ければ、描く役に頼んで待つ。「グラフを描いています(2/5)」と [やめる] を出す。やめたら、頼んだ分の返事が後から来ても、何も書かない。
- 今の `request_pdf` は、失敗しても何も送らない。`GraphRenderer` に `pdf_failed = Signal(object, str)` を足し、描く役の失敗、時間切れ、Graphica が無いときに送る。画面の知らせは増やさない(書き出しだけが使う)。頼みが新しいものに替わって捨てられたときの扱いも決める(待つ側が、いつまでも待たないこと)。
- 1つでも描けなければ、ファイルを作らない。「「<名前>」を描けなかったので、書き出しませんでした」と、理由を出す。
- グラフの PDF の大きさが、グラフの幅と高さから 0.1 mm より違えば、描けなかったものとして扱う。
- グラフに知らせ(□になった文字など)があれば、書く前に「気をつけること」として名前と文を並べ、[書き出す] [やめる] を聞く。
- Graphica の無い PC でも、`.folica` に合う PDF が入っていれば書き出せる。

### 書く

- 同じフォルダに別の名前で書く → 閉じる → 開き直して、1ページで、大きさが合うことを確かめる → `os.replace`。失敗したら、前からあるファイルはそのまま残し、途中のファイルは消す。
- ほかのソフトで開いていて書けないときは「ほかのソフトで開いているかもしれません。閉じてから、もう一度書き出してください」。
- 書き出しは、図の履歴も「保存済み」の印も変えない。

## テスト(作り物のデータで)

- 上の決まりを1つずつ。特に: 重ね順(グラフの上と下の図形) / 隠したもの / ページの大きさ / 文字が取り出せる / 合わない PDF を使わない / 1つ失敗したら何も書かない / やめた後の返事 / 途中で図が変わる / 前からあるファイルが残る / PDF の情報。
- グラフの PDF は、テストの中で `QPdfWriter` で作る。本物の Graphica を起動しない。
- 位置は、`QPdfDocument` で絵にして、決まった所の色で確かめる(0.2 mm 以内)。

## 班どうしのつなぎ目(司令塔が決めた。変えない)

`src/folica/export/pdf.py`:

```python
class ExportError(Exception):
    """str(exc) は、そのまま画面に出せる日本語。"""

def write_page_pdf(page: Page, graph_pdfs: Mapping[Id, bytes], target: Path) -> None:
    """page を target に書く。graph_pdfs は、隠していないグラフの item.id ごとの PDF。足りない・大きさが違う・書けないなら ExportError。"""
```

| 班 | ファイル |
|---|---|
| A | `src/folica/export/__init__.py`、`src/folica/export/pdf.py`、`tests/export/__init__.py`(ほかのテストのフォルダにあるときだけ)、`tests/export/test_export_pdf.py` |
| B | `src/folica/ui/export_dialog.py`、`export_controller.py`、`main_window.py` と `header.py` と `graph_controller.py` のつなぎ、`src/folica/render/base.py` と `graphica.py`(`pdf_failed`)、`tests/ui/test_export_flow.py`、`tests/render/test_graphica_renderer.py` |

B は、A ができる前に作るので、テストでは `write_page_pdf` を置き換える。

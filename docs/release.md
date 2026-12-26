# 公開の手順

タグとリリースは、**そのつどユーザーに聞いてから**行う。上から順に進める。

順番はユーザーが決めた(2026-12-26)。**リポジトリ・サイト・Wiki は先に公開し、インストーラー(0.1.0)は Graphica の次の版と同じ日に出す。** 次の版に付く「Folica に送る」ボタンで、Graphica の公開リポジトリに Folica の名前が出るため。

## リポジトリを公開する

- [x] 履歴に残っているコミットの連絡先が見えてよいか、ユーザーに確かめる
- [x] GitHub の Settings → General で、公開に切り替える(2026-12-26)
- [x] Settings → Pages のソースを「GitHub Actions」にする。Actions の「Pages」を手で動かし、https://stsuruga.github.io/Folica/ を開いて確かめる(2026-12-26)
- [x] Wiki を使えるようにし、`docs/wiki/` の中身を `Folica.wiki.git` に送る(2026-12-26)

Wiki の画像は、サイトの画像を見に行く。サイトを先に出す。

## 版を出す前に

Graphica v2.11.0 には、Folica のグラフを描く機能も、起動時のお知らせも入っていない。v2.12.0 から入る。

- [x] Graphica の次の版を、すぐ公開できる状態になったと、Graphica の側から知らせが来ている(ボタン、紹介の窓の「次回から表示しない」、テスト、インストーラー)
- [x] その版と Folica を本物どうしでつなぎ、グラフが見えることを確かめた
- [x] 決まった版の番号を、README・`docs/site/index.html`・`docs/wiki/`・CHANGELOG の「v2.11.0 より新しい版」と差し替えた

## 版を出す

- [x] サイト・README・`docs/wiki/01-はじめに.md` の「準備中」「まもなく公開」を消し、サイトのボタンを `releases/latest` に向ける
- [x] CHANGELOG の「未公開」を日付に替える。「試用版」とは呼ばず、0.1.0 として出す(ユーザーの決定)
- [x] `scripts/build_app.py` でインストーラーを作り、入れて動かす。リリースを下書きで作り、GitHub の Windows で入れる・点検・起動・消すを試すと、手元の PC を変えずに済む
- [x] タグ `v0.1.0` とリリースを作り、CHANGELOG の文と `Folica-0.1.0-setup.exe` を付ける
- [x] サイトの「ダウンロード」から、そのインストーラーが落ちてくる

## 同じ日に、Graphica の次の版

- [x] Graphica の側に、Folica を公開したと知らせる。Graphica の側が、ユーザーに確認して公開する
- [x] README と `docs/site/index.html` の「v2.12.0 は、まもなく公開します。」を消す
- [x] 公開された Graphica をダウンロードし、Folica のグラフが見えることを確かめる

ここまで済むまで、Folica を広く知らせない。

## 知らせる

- [x] サイト、Wiki、両方のダウンロードが開けることを確かめ、Graphica の側に知らせる
- [x] Graphica の側が、起動時に出る紹介を出す(Graphica の `docs/dev/STARTUP_NOTICES.md` の手順。文と画像は、出す前にユーザーに見せる)。「次回から表示しない」に印を付けずに閉じた人には、次の起動でも出す(ユーザーの決定)

## 次の版を出すとき

ユーザーに聞いてから始める。

**0.1.2 からの Folica は、GitHub の最新のリリースを見て、自分を新しくする。** 次の3つを変えると、更新できなくなる(`src/folica/model/update_info.py`)。

- タグは `v1.2.3`、インストーラーは `Folica-1.2.3-setup.exe`。リポジトリの名前と場所も変えない
- リリースの文は、変わったことを先に書き、その後に `## 入れ方` を置く。Folica の中では、`## 入れ方` の前までを見せる。「上から入れてください」のような、手で入れる人への文は、`## 入れ方` の後に書く
- `packaging/folica.iss` の `/UPDATE` `/WAITPID` `/OPEN` の働き。使うのは、更新される側の古い Folica なので、消さない

1. `src/folica/__init__.py` の版と、CHANGELOG の日付を直す(手元のテストは、`pip install --no-deps -e .` をしてから)。`docs/wiki/` に、変わった動きを書く
2. `scripts/build_app.py` でインストーラーを作り、リリースを下書きで作る
3. GitHub の Windows で試す(手元の PC には入れない)。前の版に上から入れて、公開中の Graphica とつなぎ、グラフが出るかを画面で見る。前の版の「今すぐ更新」で入れ替わるかも見る
4. 自動テストが通ったら `main` に入れ、下書きを公開する。`docs/wiki/` を Wiki に送る
5. サイトのボタンから、新しいインストーラーが落ちてくるかを見る。Graphica の側に知らせる

## 後から直すとき

- **2027-02-27 まで、サイトの URL と `images/poster.png` の場所を変えない。** Graphica の起動時の紹介が使っている。変えるときは、先に Graphica の側に知らせる
- サイト: `docs/site/` を直して `main` に入れると、自動で出る
- Wiki: `docs/wiki/` を直してから、`Folica.wiki.git` に送る。GitHub の画面では直さない
- 画面が変わったら `scripts/make_site_images.py` で画像を全部作り直す。紹介の一枚絵 `poster.png` は `scripts/make_poster.py`。描く機能のある Graphica が要る

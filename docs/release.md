# 公開の手順

公開への切り替え、タグ、リリースは、**そのつどユーザーに聞いてから**行う。上から順に進める。

順番はユーザーが決めた(2026-12-26)。**リポジトリ・サイト・Wiki は先に公開し、インストーラー(0.1.0)は Graphica の次の版と同じ日に出す。** 次の版に付く「Folica に送る」ボタンで、Graphica の公開リポジトリに Folica の名前が出るため。

## リポジトリを公開する

- [x] 履歴に残っているコミットの連絡先が見えてよいか、ユーザーに確かめる
- [ ] GitHub の Settings → General で、公開に切り替える
- [ ] Settings → Pages のソースを「GitHub Actions」にする。Actions の「Pages」を手で動かし、https://stsuruga.github.io/Folica/ を開いて確かめる
- [ ] Wiki を使えるようにする(非公開の間は使えない)
  1. Settings → General → Features の「Wikis」に印を付ける。「Restrict editing to collaborators only」にも印を付ける(ほかの人に書き換えられないように)
  2. Wiki のタブで「Create the first page」を押し、そのまま「Save page」を押す(これで `Folica.wiki.git` ができる)
  3. `docs/wiki/` の中身を `Folica.wiki.git` に送る。仮の1ページは `Home.md` で置き換わる

Wiki の画像は、サイトの画像を見に行く。サイトを先に出す。

## 版を出す前に

公開中の Graphica v2.11.0 には、Folica のグラフを描く機能も、起動時のお知らせも入っていない。次の版が出るまでの間、使う人にはグラフが見えない。

- [ ] Graphica の次の版を、すぐ公開できる状態になったと、Graphica の側から知らせが来ている(ボタン、紹介の窓の「次回から表示しない」、テスト、インストーラー)
- [ ] その版と Folica を本物どうしでつなぎ、グラフが見えることを確かめた
- [ ] 決まった版の番号を、README・`docs/site/index.html`・`docs/wiki/`・CHANGELOG の「v2.11.0 より新しい版」と差し替えた

## 版を出す

- [ ] サイト・README・`docs/wiki/01-はじめに.md` の「準備中」「まもなく公開」を消し、サイトのボタンを `releases/latest` に向ける
- [ ] CHANGELOG の「未公開」を日付に替える。「試用版」とは呼ばず、0.1.0 として出す(ユーザーの決定)
- [ ] `main` から `scripts/build_app.py` でインストーラーを作り、入れて動かす
- [ ] タグ `v0.1.0` とリリースを作り、CHANGELOG の文と `Folica-0.1.0-setup.exe` を付ける
- [ ] サイトの「ダウンロード」から、そのインストーラーが落ちてくる

## 同じ日に、Graphica の次の版

- [ ] Graphica の側に、Folica を公開したと知らせる。Graphica の側が、ユーザーに確認して公開する
- [ ] 公開された Graphica をダウンロードし、Folica のグラフが見えることを確かめる

ここまで済むまで、Folica を広く知らせない。

## 知らせる

- [ ] サイト、Wiki、両方のダウンロードが開けることを確かめ、Graphica の側に知らせる
- [ ] Graphica の側が、起動時に出る紹介を出す(Graphica の `docs/dev/STARTUP_NOTICES.md` の手順。文と画像は、出す前にユーザーに見せる)。「次回から表示しない」に印を付けずに閉じた人には、次の起動でも出す(ユーザーの決定)

## 後から直すとき

- サイト: `docs/site/` を直して `main` に入れると、自動で出る
- Wiki: `docs/wiki/` を直してから、`Folica.wiki.git` に送る。GitHub の画面では直さない
- 画面が変わったら `scripts/make_site_images.py` で画像を全部作り直す。描く機能のある Graphica が要る

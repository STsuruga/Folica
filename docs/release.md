# 公開の手順

公開への切り替え、タグ、リリースは、**そのつどユーザーに聞いてから**行う。上から順に進める。

## 先に要るもの

- [ ] **Graphica の次の版(v2.11.0 より後)が公開されている。** v2.11.0 には、Folica のグラフを描く機能も、起動時のお知らせの機能も入っていない。先に Folica だけを出すと、使う人にはグラフが見えない
- [ ] その版の Graphica を普通に入れた PC で、Folica に置いたグラフが見える
- [ ] 公開した Graphica の版の番号を、README・`docs/site/index.html`・`docs/wiki/`・CHANGELOG の「v2.11.0 より新しい版」と差し替える

## リポジトリを公開する

- [ ] 履歴に残っているコミットの連絡先が見えてよいか、ユーザーに確かめる
- [ ] GitHub の Settings → General で、公開に切り替える
- [ ] Settings → Pages のソースを「GitHub Actions」にする。Actions の「Pages」を手で動かし、https://stsuruga.github.io/Folica/ を開いて確かめる
- [ ] Wiki の最初のページを GitHub の画面で1つ作る(作るまで、Wiki の置き場所が無い)。その後、`docs/wiki/` の中身を `Folica.wiki.git` に送る

Wiki の画像は、サイトの画像を見に行く。サイトを先に出す。

## 版を出す

- [ ] CHANGELOG の「未公開」を日付に替える
- [ ] `main` から `scripts/build_app.py` でインストーラーを作り、入れて動かす
- [ ] タグ `v0.1.0` とリリースを作り、CHANGELOG の文と `Folica-0.1.0-setup.exe` を付ける
- [ ] サイトの「ダウンロード」から、そのインストーラーが落ちてくる

## 知らせる

- [ ] Graphica の側で、起動時のお知らせを出す(Graphica の `docs/dev/STARTUP_NOTICES.md` の手順。文と画像はユーザーが決める)。サイトとダウンロードが動いてから出す
- [ ] Graphica の「Folica に送る」ボタンを出す時期を、Graphica の側と決める

## 後から直すとき

- サイト: `docs/site/` を直して `main` に入れると、自動で出る
- Wiki: `docs/wiki/` を直してから、`Folica.wiki.git` に送る。GitHub の画面では直さない
- 画面が変わったら `scripts/make_site_images.py` で画像を全部作り直す。描く機能のある Graphica が要る

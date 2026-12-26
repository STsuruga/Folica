# Folica

[Graphica](https://github.com/STsuruga/Graphica) のグラフを並べ、番号・文字・矢印・図形を足して、論文の図や PowerPoint の図に仕上げる Windows のアプリです。

![Folica の紹介。同じグラフから作った論文用とスライド用の図](docs/site/images/poster.png)

- グラフの大きさを変えても、文字の大きさは変わりません。
- グラフをダブルクリックすると Graphica で開きます。直して保存すれば、図の中のグラフが替わります。
- 論文用とスライド用を、1つのファイルで作れます。
- PowerPoint に貼った後も、文字や線を直せます。グラフだけを新しくすることもできます。
- PDF・TIFF・PNG・SVG・PowerPoint に書き出せます。

![Folica の画面](docs/site/images/main_window.png)

[公式サイト](https://stsuruga.github.io/Folica/) ・ [使い方(Wiki)](https://github.com/STsuruga/Folica/wiki) ・ [変更点](CHANGELOG.md)

## 要るもの

- Windows(64 ビット)
- **Graphica v2.11.0 より新しい版。** グラフを描くのは Graphica です。v2.11.0 までの版では、Folica は起動しますが、グラフは表示されません。

## 入れ方

> インストーラーは準備中です。グラフを描く機能の入った Graphica の次の版と一緒に公開します。

1. [Releases](https://github.com/STsuruga/Folica/releases/latest) から `Folica-(版)-setup.exe` をダウンロードして開きます。Python は要りません。
2. 「Windows によって PC が保護されました」と出たら、「詳細情報」を押し、「実行」を選びます。発行元を証明する有料の署名を付けていないために出ます。
3. Folica を起動し、`.gra` ファイルをシートに落とします。

## まだ確かめていないこと

- Python も Graphica も入ったことのない PC での動き
- 書き出した PDF と SVG を、Illustrator や Acrobat で直すこと
- 拡大率が 200% の画面での見え方

おかしな所があれば、[Issues](https://github.com/STsuruga/Folica/issues) に書いてください。だれでも読める場所なので、未発表のデータは載せないでください。

## ソースから動かす

Python 3.11 以上が要ります。

```powershell
python -m venv .venv
.venv\Scripts\python.exe -m pip install -e ".[dev]"
.venv\Scripts\python.exe -m folica
```

点検とテストは `.venv\Scripts\python.exe scripts\check.py`、インストーラーを作るのは `scripts\build_app.py`(`.[build]` と Inno Setup 6 が要ります)です。

## ライセンス

[MIT License](LICENSE) です。一緒に配っているライブラリの許諾は [THIRD_PARTY_LICENSES.md](THIRD_PARTY_LICENSES.md) にあります。

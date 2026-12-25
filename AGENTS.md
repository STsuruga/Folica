# Folica で作業する AI への決まり

Folica は、Graphica で作ったグラフを並べ、図形や文字を足して、論文と PowerPoint の図に仕上げる Windows のアプリ(Python + PySide6)。

## 最初に読む

1. `docs/dev-plan.md`: 作るもの、作りの決まり、作業の順。**これが正。**
2. `docs/spec.md`: 機能の決まり
3. `docs/mockup/index.html`: 画面の動きの手本(コードは写さない。Python で作り直す)
4. `docs/handoff-log.md`: どこまで進んだか

## 必ず守る

- **結果が正しいことと、データを失わないことを、速さや見た目より優先する。**
- 作業は `docs/dev-plan.md` の5章の順に、1回に1つ。頼まれた作業だけをする。ほかに気づいたことは `docs/handoff-log.md` に書くだけにする。
- できていないことを、できたと言わない。テストを消したり、弱めたり、飛ばしたりして通さない。
- 動かないボタンは「まだ作っていません」と出す。
- 決まりと違う作りにしたくなったら、作る前にユーザーに聞く。

## してはいけない

- このフォルダの外を書き換えない。**隣の `../Graphica` と `../Graphica-*` には、書き込み・コミット・枝の切り替えをしない。**
- push しない。GitHub にリポジトリを作らない。何も公開しない。
- `main` に直接コミットしない。たたき台は `draft/antigravity` で作る。`git reset --hard`、`git clean`、履歴の書き換えをしない。
- `docs/dev-plan.md` の3章に無い部品を、聞かずに入れない。AGPL のコードを使わない(Tavotto のコードも見ない)。
- 研究データ、メールアドレス、名前、この PC のフォルダの場所を、コード・テスト・見本・コミット文に書かない。データは作り物だけを使う。
- 自分で起動していないプログラムを止めない。

## 作り方

- `src/folica/model/` は PySide6 を読み込まない。データは書き換えず、新しく作る(`frozen=True`)。
- 位置と大きさは mm、文字と線の太さは pt。
- 画面の文は日本語で、短く、専門用語を使わない。エラーは「何が起きたか」と「どうすればよいか」を書く。
- コードの説明文は、理由が分かりにくい所だけに書く。
- 直したら、その動きのテストを付ける。

## 動かし方(PowerShell)

```powershell
.venv\Scripts\python.exe -m pip install -e ".[dev]"
.venv\Scripts\python.exe -m folica
.venv\Scripts\python.exe scripts\check.py
```

## コミット

- 1つの作業を、意味のまとまりで1〜数個に分ける。文は日本語で `T5: 基準を決めてそろえる` のように書く。
- 作業の終わりに、`scripts/check.py` を通し、`docs/handoff-log.md` に書いてからコミットする。

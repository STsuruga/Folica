# 引き継ぎのしかた

**2026-12-26 から、T7〜T10 は統括の Claude が振り分ける(ユーザーの決定)。** ユーザーは頼みを貼らなくてよい。

- Gemini には、統括がコマンド(`agy`)から頼む。場所はこのフォルダ、枝は `draft/antigravity`。動いている間、統括はこのフォルダを変えない。
- Gemini はファイルを直すところまで。テストを動かす、コミットする、push するのは統括。
- Claude の下のチャットは、自分の作業場所と枝(`claude/…`)で作る。
- 片方の使用量がなくなったら、もう片方が続きを作る。どちらが作っても、統括が点検して `main` に入れる。

下の「1. Antigravity に渡す」は、ユーザーが自分で画面から頼むときのために残す。

Claude(計画)→ Antigravity(たたき台)→ Claude(引き取り、Graphica と PowerPoint につなぐ)の順に渡す。
渡すものは、このフォルダと手元の git。区切りごとに GitHub にも送る(決まりは `AGENTS.md` の「GitHub」)。

| ファイル | 役目 |
|---|---|
| `AGENTS.md` | AI への決まり。Antigravity はフォルダを開くと自動で読む。Claude も `CLAUDE.md` から同じものを読む |
| `docs/dev-plan.md` | 作るもの、作り方、T1〜T10、合格の形 |
| `docs/tasks-t5-t10.md` | T5〜T10 を、今あるコードのどこにどう足すかの詳しい指示 |
| `docs/mockup/index.html` | 画面の動きの手本 |
| `docs/handoff-log.md` | 進み具合と、できていないこと。両方の AI がここに書く |

## 1. Antigravity に渡す

1. Antigravity の左の「New Project」(フォルダに + のアイコン)→「Add Folder」で、この `Folica` フォルダを選び、「Create」。
   **`dev` フォルダごと選ばない**(隣の Graphica まで触れるようになる)。
2. 場所を聞かれたら「**Local**」を選ぶ。「New worktree」は選ばない(部品の入った `.venv` が付いてこない)。
3. 設定の Agent → Permissions の Permission preset は「**Request Review**」(最初の設定)のままにする。
4. 下の「T5 の頼み」を貼る。計画が出たら読み、よければ「Proceed」。直したい所は、文を選んでコメントを付ける。
5. 1つ終わるたびに、窓を開いて触り、**新しい会話で**「次の頼み」を貼る。**まとめて全部は頼まない。** 途中のおかしさが早く分かる。

### T5 の頼み(済み)

```
/plan AGENTS.md、docs/dev-plan.md の3〜5章、docs/tasks-t5-t10.md の「0. 全部の作業に共通」と「T5. そろえる」、docs/handoff-log.md のいちばん上の記録を、最後まで読んでください。
今の枝は draft/antigravity です。枝は変えず、T5 だけを作ってください。T1〜T4 は点検で直してあるので、今のコードを読んでから計画を立ててください。
作る前に、変えるファイル、足す関数、足すテストを計画として見せてください。文書に無いことや食い違いがあれば、自分で決めずに計画の中で質問してください。
「できた形(テスト)」に書いてあるテストを全部付けてください。今あるテストを消したり弱めたりしないでください。
終わったら scripts\check.py の結果を見せ、できていないことも含めて docs/handoff-log.md のいちばん上に書いてコミットし、git push origin draft/antigravity で送ってください。ほかの枝には push しないでください。
```

### 次の頼み(T6 は済み。次は T7。その後は数字だけ替える)

```
/plan AGENTS.md、docs/dev-plan.md の3〜5章、docs/tasks-t5-t10.md の「0. 全部の作業に共通」と「T7」の章、docs/handoff-log.md のいちばん上の記録を、最後まで読んでください。
今の枝は draft/antigravity です。枝は変えず、T7 だけを作ってください。今のコードを読んでから計画を立ててください。
作る前に、変えるファイル、足す関数、足すテストを計画として見せてください。文書に無いことや食い違いがあれば、自分で決めずに計画の中で質問してください。
書いてあるテストを全部付けてください。今あるテストを消したり弱めたりしないでください。
終わったら scripts\check.py の結果を見せ、できていないことも含めて docs/handoff-log.md のいちばん上に書いてコミットし、git push origin draft/antigravity で送ってください。ほかの枝には push しないでください。
```

計画が出たら、「Proceed」を押す前に次を見る: 頼んだ T だけか。`docs/tasks-t5-t10.md` にあるファイル名と関数名になっているか。質問があれば答える。迷ったら、計画の文を Claude のチャットに貼って聞く。

### おかしいとき

```
(何をしたら、どうなったか。どうなってほしいか)を直してください。
先に、この不具合で失敗するテストを付けてから直してください。ほかの所は変えないでください。
```

- 同じ所で2回直らなければ、そこで止めて Claude に渡す。`docs/handoff-log.md` に「直らない」と書いてもらう。
- 別の作業に移るときは、新しい会話を始める。決まりは `AGENTS.md` から読み直される。

## 2. 守ってほしいこと

- **同じときに、2つの AI にこのフォルダを触らせない。** Antigravity が作っている間、Claude はここを書き換えない。
- 見本に、本物の研究データを使わない。Antigravity に見せたファイルの中身は、Google のサービスに送られる。
- 許しを求められたとき: `git push origin draft/antigravity` は許してよい。それ以外の push(`main`、`--force`)、GitHub の設定の変更、フォルダの外の書き換えは断る。

## 3. Claude に戻す

T10 まで終わったとき、または途中で困ったとき。

1. Antigravity に、次を頼む。

```
作業を引き継ぎます。途中のものも含めてコミットし、git status に何も残らないようにしてください。
docs/handoff-log.md に、終わった T、できていないこと、分かっている不具合、計画と変えた所と理由、最後の check.py の結果を書いてください。
```

2. Claude のこのチャットに、次を貼る。

```
Antigravity のたたき台ができました。draft/antigravity を引き取ってください。
docs/handoff-log.md と docs/dev-plan.md を読み、書いてあることをうのみにせず、差分とテストで確かめてください。
```

3. Claude がすること:
   - `main` からの差分を全部読み、`check.py` を動かし直す。合格の数字のテストが、消されたり弱められたりしていないか見る。
   - データを失う道が無いか(保存の途中、壊れたファイル、元に戻す)を、わざと失敗させて調べる。
   - 6章の手での確認を、実際の窓で行う。
   - 使える所と作り直す所を分けて報告する。直してから Pull Request を作り、自動テストが全部通ったら `main` に入れる。
   - 続けて、Graphica とつなぐ所(C)に進む。

途中までで戻してもよい。**次は T7(文字)が終わった所で一度見せてもらうのがおすすめ。** いちばん難しく、打った文字を失う不具合が出やすいため。

## 確かめたこと

Antigravity の決まりの置き場所と操作の名前は、2026-12-25 に公式の説明で確かめた:
[決まり](https://antigravity.google/docs/rules)、[プロジェクト](https://antigravity.google/docs/projects)、
[計画](https://antigravity.google/docs/plan)、[許可](https://antigravity.google/docs/permissions)。
この PC の Antigravity の画面では試していない。ボタンの名前が違ったら、近いものを選ぶ。

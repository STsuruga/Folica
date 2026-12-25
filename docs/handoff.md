# 引き継ぎのしかた

Claude(計画)→ Antigravity(たたき台)→ Claude(引き取り、Graphica と PowerPoint につなぐ)の順に渡す。
渡すものは、このフォルダと手元の git だけ。GitHub は使わない。

| ファイル | 役目 |
|---|---|
| `AGENTS.md` | AI への決まり。Antigravity はフォルダを開くと自動で読む。Claude も `CLAUDE.md` から同じものを読む |
| `docs/dev-plan.md` | 作るもの、作り方、T1〜T10、合格の形 |
| `docs/mockup/index.html` | 画面の動きの手本 |
| `docs/handoff-log.md` | 進み具合と、できていないこと。両方の AI がここに書く |

## 1. Antigravity に渡す

1. Antigravity の左の「New Project」(フォルダに + のアイコン)→「Add Folder」で、この `Folica` フォルダを選び、「Create」。
   **`dev` フォルダごと選ばない**(隣の Graphica まで触れるようになる)。
2. 場所を聞かれたら「**Local**」を選ぶ。「New worktree」は選ばない(部品の入った `.venv` が付いてこない)。
3. 設定の Agent → Permissions の Permission preset は「**Request Review**」(最初の設定)のままにする。
4. 下の「最初の頼み」を貼る。計画が出たら読み、よければ「Proceed」。直したい所は、文を選んでコメントを付ける。
5. 1つ終わるたびに、窓を開いて触り、「次の頼み」を貼る。**まとめて全部は頼まない。** 途中のおかしさが早く分かる。

### 最初の頼み

```
/plan AGENTS.md と docs/dev-plan.md を最後まで読んでください。
main から draft/antigravity という枝を作り、docs/dev-plan.md の5章の T1 だけを作ってください。
作る前に、作るファイルと、確かめ方を計画として見せてください。
終わったら scripts/check.py の結果を見せ、docs/handoff-log.md に書いてコミットしてください。push はしないでください。
```

### 次の頼み(数字を替えて使う)

```
/plan docs/dev-plan.md の T2 だけを作ってください。AGENTS.md の決まりを守ってください。
「できた形」に書いてあるテストを全部付けてください。画面のあるものは docs/mockup/index.html の動きに合わせてください。
終わったら scripts/check.py の結果を見せ、できていないことも含めて docs/handoff-log.md に書いてコミットしてください。
```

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
- 「push」「GitHub に作る」「フォルダの外を書き換える」の許しを求められたら、断る。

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
   - 使える所と作り直す所を分けて報告する。直してから、ユーザーに聞いて `main` に入れる。
   - 続けて、Graphica とつなぐ所(C)に進む。

途中までで戻してもよい。**T4(選ぶ・動かす)まで**できた所で一度見せてもらうのがおすすめ。土台の作りがずれていると、後の全部に響くため。

## 確かめたこと

Antigravity の決まりの置き場所と操作の名前は、2026-12-25 に公式の説明で確かめた:
[決まり](https://antigravity.google/docs/rules)、[プロジェクト](https://antigravity.google/docs/projects)、
[計画](https://antigravity.google/docs/plan)、[許可](https://antigravity.google/docs/permissions)。
この PC の Antigravity の画面では試していない。ボタンの名前が違ったら、近いものを選ぶ。

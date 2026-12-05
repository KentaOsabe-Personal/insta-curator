# matt-skills の使い方と開発フロー（cc-sdd との比較）

このリポジトリに入れている [mattpocock/skills](https://github.com/mattpocock/skills)（以下 matt-skills）の使い方をまとめます。これまで使ってきた cc-sdd と比べながら整理します。

- スキルの実体は `.agents/skills/` にあり、Claude Code は `.claude/skills/` のシンボリックリンク経由で読みます。
- 迷ったときの一次情報は、各スキルの `SKILL.md` と、スキルの選び方を案内する `.agents/skills/ask-matt/SKILL.md` です。
- 課題管理先などの設定は `docs/agents/` にあります。

## 1. まず押さえる 3 つの違い

| 観点 | cc-sdd | matt-skills |
|---|---|---|
| 手順の進め方 | ツールが手順を持つ。`/kiro-discovery` が次のコマンドを案内する | 人が段階ごとにスキルを選んで呼ぶ。前のスキルが次を自動で呼ぶことはない |
| 仕様の置き場所 | `.kiro/specs/<feature>/` に requirements / design / tasks を残す | GitHub Issue に置く。実装が終われば閉じる使い捨て |
| 長く残すもの | spec 一式と steering | `GLOSSARY.md`（用語集）と `docs/adr/`（設計判断の記録） |

matt-skills のスキルは、呼ばれ方で 2 種類に分かれます。

- **人が呼ぶスキル**: 自分でコマンドを打ったときだけ動きます。AI も、ほかのスキルも呼べません。各段階の区切りで人が判断する、という作りです。
- **AI が自動で使うスキル**: 作業の内容に合わせて AI が自分で使います。人が明示的に呼んでも構いません。

呼び方はハーネスで違います。Claude Code では `/to-spec`、Codex では `$to-spec` です。

## 2. 作業の大きさで入口を選ぶ

迷ったら `/ask-matt` に状況を書けば、どのスキルを使うかを案内してくれます。

| 状況 | 流れ | cc-sdd で言うと |
|---|---|---|
| 小さな修正、原因がはっきりしたバグ | 普通に頼む（AI が必要に応じて `tdd` を使う）→ `code-review` | discovery で「spec なしで直接実装」 |
| 1 セッションで終わる機能（例: Issue #3） | `/grill-with-docs` →（必要なら `/to-spec`）→ 同じセッションで `/implement` | spec-init 〜 impl を 1 機能分 |
| 複数セッションにまたがる機能群 | `/grill-with-docs` → `/to-spec` → `/to-tickets` → `/implement`（チケットごと）または `/implement-spec`（一括） | spec-init → requirements → design → tasks → impl |
| ゴールまでの道筋が見えない大きな構想 | `/wayfinder` →（道筋が決まったら）`/to-spec` → `/to-tickets` → 実装 | spec-batch（ただし性質は違う。6 章を参照） |
| 外から来た Issue（バグ報告、要望） | `/triage` → `/implement` | 対応なし |
| 原因がつかめない難しいバグ | `diagnosing-bugs` → 修正後に `/retro` | 対応なし |
| 時間があるときのコードの手入れ | `/improve-codebase-architecture` → 選んだ候補を `/grill-with-docs` へ | 対応なし |

「1 セッションで終わるか」が一番大きな分かれ目です。終わるなら `/to-tickets` は使わず、そのまま `/implement` します。

## 3. メインフロー（アイデアから出荷まで）

```text
/grill-with-docs ──→ /to-spec ──→ /to-tickets ──→ /implement（チケットごと）
  要件を詰める          仕様を Issue に   縦切りのチケットに   または /implement-spec（一括）
  用語集・ADR を更新     まとめる          分ける                    │
                                                             tdd → code-review（自動で使われる）
                                                                    │
                                                         PR を出す（pr が本文の形を決める）
                                                                    │
                                                                 /retro
```

### 3-1. `/grill-with-docs`：要件を詰める

- **やること**: AI から質問を受けて、決めるべきことを全部決めます。
  - 質問は、いま答えられるものから順に、番号付きでまとめて出てきます。それぞれに AI のおすすめの答えが付きます。
  - おすすめでよければ「yes」で答えられます。
  - コードを調べればわかる事実は、AI が自分で調べます。人に聞かれるのは判断だけです。
  - 決まっていない分岐がなくなったら終わりです。
- **残るもの**: 用語が固まると `GLOSSARY.md` に、取り消しにくい判断は `docs/adr/` に、会話の途中で書き込まれます。
  - どちらのファイルも、書くことができたときに初めて作られます。最初から無くても問題ありません。
- **cc-sdd との違い**: requirements を作る前の対話にあたります。これまでもこの段階では grill-with-docs を使っていたので、使い方は変わりません。
- **コツ**: 文字で決めきれない疑問が出たら、`prototype` で捨てるつもりの試作を作って確かめます。
  - 状態遷移やロジックの確認なら、HTML ファイル 1 枚の試作です。
  - 画面の案なら、1 つのルートで切り替えられる複数のデザイン案です。

### 3-2. `/to-spec`：仕様を Issue にまとめる

- **やること**: それまでの会話を、仕様 1 枚にまとめて GitHub Issue として登録します。
  - 新しい質問はしません。テストを書く境目（seam）が想定どおりかだけ確認されます。
  - Issue には `ready-for-agent` ラベルが付きます。
- **仕様の構成**:
  - 解決したい課題（利用者の視点）
  - 解決策
  - 網羅的なユーザーストーリー
  - 実装上の決定（モジュール、インターフェース、スキーマ、API）
  - テスト方針
  - 対象外とすること
- **書かないもの**: ファイルパスとコード片です。すぐ古くなるからです。
- **cc-sdd との違い**: requirements.md と design.md を 1 枚にまとめたものです。EARS 形式の受け入れ条件はありません。受け入れ条件は次の `/to-tickets` で各チケットに付きます。
- **使わなくてよい場面**: 1 セッションで終わる作業なら、この段階を飛ばして `/implement` に進んでも構いません。ただし、議論の記録を Issue に残したいなら使ったほうがよいです。

### 3-3. `/to-tickets`：縦切りのチケットに分ける

- **やること**: 仕様を「縦切り（tracer bullet）」のチケットに分けます。
  - 1 枚のチケットで、DB・API・UI・テストまでを細く一通り通します。
  - 各チケットは単体で動作確認でき、新しいセッション 1 回で終わる大きさにします。
- **確認されること**: 分割案が番号付きで示され、次の点を聞かれます。承認するまで登録されません。
  - 粒度は適切か
  - 依存関係（どのチケットが終わるまで着手できないか）は正しいか
- **残るもの**: 依存関係の順に GitHub Issue が作られます。
  - 依存関係は、GitHub の Issue 依存関係（blocked by）として登録されます。
  - 元の Issue を引数に渡した場合、各チケットはその Issue のサブ Issue になります。
- **引数**: 仕様の Issue 番号や URL、ファイルパスを渡せます。cc-sdd の `design.md` を渡すこともできます。
- **cc-sdd との違い**: tasks.md にあたります。層ごとの横割りではなく機能ごとの縦割りで、依存関係がはっきりしているので並列にしやすいです。

### 3-4. `/implement` と `/implement-spec`：実装する

| | `/implement` | `/implement-spec` |
|---|---|---|
| 対象 | 仕様 1 件かチケット 1 枚。引数なしなら会話の内容 | `/to-spec` と `/to-tickets` で作った仕様とチケット一式（チケットが前提） |
| 進め方 | 今のセッションで実装する。`tdd` で進め、最後に `code-review` → 今のブランチにコミット | 統合用ブランチを作り、チケットごとにサブエージェントを worktree で並列に動かす。全部終わったら `code-review` を 1 回 |
| 向いている場面 | 1 セッションの機能、またはチケットを 1 枚ずつ自分で進めるとき | チケットが多く、全体を任せたいとき |
| cc-sdd で言うと | `/kiro-impl` を 1 タスクずつ | `/kiro-impl` を全タスク |

- **Issue を指定するとき**: `/implement #3` や `/implement <Issue の URL>` のように渡します。
- **チケットごとに進めるとき**: 1 枚終わるごとに `/clear` します。チケットに必要な情報は全部書いてあるので、前のチケットの会話は要りません。
- **統合用ブランチ**: このリポジトリでは `develop` を起点にします（`AGENTS.md` に記載）。
- **cc-sdd にあって無いもの**: feature flag での実装、タスクごとの個別レビュー、行き詰まったときの自動デバッグ。

### 3-5. 自動で使われるスキル（呼ばなくてよい）

| スキル | いつ使われるか | 中身 |
|---|---|---|
| `tdd` | 実装のとき | テストを書く境目を先に決め、失敗するテスト → 通す実装、を 1 つずつ繰り返す。リファクタリングはこの中ではやらず、レビューの段階で行う |
| `code-review` | 実装の最後 | 2 つの観点を並列にレビューする。**Standards**（リポジトリの規約と、Fowler のコードの悪臭）と **Spec**（元の Issue / 仕様どおりか）。単独で使うときは比較の基準（例: `develop`）を指定する |
| `pr` | PR 本文を書くとき | 概要（図や差分のスケッチ）、Before / After の証拠、マージの危険度（元に戻せる変更か、影響範囲） |
| `domain-modeling` | 用語や設計判断の話になったとき | `GLOSSARY.md` と ADR を更新する |
| `codebase-design` | モジュールの形を決めるとき | 「深いモジュール」（小さなインターフェースの裏に多くの機能を持つモジュール）の考え方と用語 |

### 3-6. `/retro`：振り返る

作業のあと、特にうまくいかなかったときに、同じセッションのまま実行します。直すのはコードではなく、AI の作業環境です。

- 機械的なミス → 自動チェックにする
- 判断のぶれ → コーディング規約にする
- ほかに、ナビゲーション用の記述、`AGENTS.md`、ツールの改善など

cc-sdd には対応するものがありません。

## 4. コンテキストの扱い（いつ会話をリセットするか）

matt-skills は、「いつ会話を区切るか」をはっきり決めています。cc-sdd では意識しなかった点です。

- `/grill-with-docs` → `/to-spec` → `/to-tickets` は、**同じセッションで続けます**。途中で `/compact` や `/clear` をしません。要件を詰めた議論を、そのまま仕様とチケットに使うためです。
- `/implement` はチケットごとに新しいセッションで始めます（`/clear`）。
- 段階の区切りで迷ったら、次の順に判断します。最初に当てはまったものを選びます。

1. **続ける**: 次の段階が今の議論を必要とする、または残りのコンテキストに余裕がある（目安は約 15 万トークン以内）
2. **`/clear`**: 今の会話が次の作業に関係ない
3. **`/handoff`**: ハーネスを変える（Claude Code → Codex など）、別のディレクトリに移る、他人に渡す、途中で見つけた別作業を切り出す
4. **サブエージェント**: 放っておいても進められる作業（自動レビューなど）
5. **`/compact`**: 上のどれでもないとき。`/compact QA に進む` のように、次に何をするかを添えます

## 5. スキル一覧

### 人が呼ぶスキル

| スキル | 使う場面 | 残るもの |
|---|---|---|
| `/ask-matt` | どのスキルを使えばいいか迷ったとき | なし（案内だけ） |
| `/grill-with-docs` | 要件や設計を詰める。リポジトリの中ではこちらを使う | `GLOSSARY.md`、ADR |
| `/grill-me` | リポジトリと関係ない計画や文章を詰める | なし |
| `/to-spec` | 会話を仕様にまとめる | GitHub Issue |
| `/to-tickets` | 仕様をチケットに分ける | GitHub Issue（サブ Issue、依存関係付き） |
| `/implement` | 1 件ずつ実装する | 今のブランチへのコミット |
| `/implement-spec` | 仕様とチケットを一括で実装する | 統合用ブランチ |
| `/wayfinder` | 1 セッションに収まらない、道筋の見えない構想を計画する | `wayfinder:map` ラベルの Issue と、論点ごとのサブ Issue |
| `/triage` | 外から来た Issue を整理し、実装できる状態にする | ラベルとコメント |
| `/improve-codebase-architecture` | コードを改善できる箇所を探す | 一時フォルダの HTML レポート |
| `/retro` | 作業を振り返り、作業環境を改善する | 改善案 |
| `/handoff` | 別のハーネスや別の人に作業を渡す | 一時フォルダの Markdown |
| `/wait-what` | AI の説明がわからなかったとき、言い直させる | なし |
| `/to-questionnaire` | 他人にしか答えられないことを質問票にする | Markdown の質問票 |
| `/teach` | 概念を複数回に分けて学ぶ | 学習用ファイル |
| `/setup-matt-pocock-skills` | リポジトリごとに最初の 1 回だけ実行する（実行済み） | `docs/agents/*.md`、`AGENTS.md` の追記 |

### AI が自動で使うスキル（人が呼んでもよい）

| スキル | 使う場面 |
|---|---|
| `grilling` | 質問攻めの本体。`grill-with-docs`、`triage`、`wayfinder` などが内部で使う |
| `domain-modeling` | 用語集と ADR の更新 |
| `codebase-design` | モジュールの設計 |
| `tdd` | テスト駆動での実装 |
| `code-review` | 2 つの観点でのレビュー |
| `pr` | PR 本文の作成 |
| `prototype` | 設計の疑問に答えるための、捨てるつもりの試作 |
| `research` | 一次情報を調べ、出典付きの Markdown に残す（バックグラウンドで動く） |
| `diagnosing-bugs` | 難しいバグの診断。まず確実に失敗を再現する手順を作り、そこから原因を絞る |
| `wizard` | 人にしかできない手順（認証情報の設定など）を、対話式の bash スクリプトにする |
| `writing-for-agents` | スキルや `AGENTS.md` など、AI が読む文書の書き方 |

## 6. cc-sdd のスキルとの対応

| cc-sdd | matt-skills | 補足 |
|---|---|---|
| `/kiro-discovery` | `/ask-matt` | ask-matt は案内だけで、ファイルは作らない |
| `/kiro-steering`、`/kiro-steering-custom` | `AGENTS.md`、`GLOSSARY.md`、`docs/adr/` | 専用スキルはない。`AGENTS.md` は手で書き、`/retro` で育てる |
| `/kiro-spec-init` 〜 `/kiro-spec-design` | `/grill-with-docs` → `/to-spec` | 要件と設計で 2 回あった承認が 1 回の会話になる |
| `/kiro-validate-gap`、`/kiro-validate-design` | なし | `/to-spec` の境目の確認と、`prototype` で補う |
| `/kiro-spec-tasks` | `/to-tickets` | 縦切り＋依存関係 |
| `/kiro-impl` | `/implement`、`/implement-spec` | 3-4 を参照 |
| `/kiro-validate-impl` | `code-review` | 仕様どおりかを Spec の観点で確かめる |
| `/kiro-spec-batch` | `/wayfinder` | 性質が違う。wayfinder は仕様を一括で作るのではなく、決めるべき論点を 1 つずつ解決する計画専用のスキル |
| なし | `/retro`、`/triage`、`/improve-codebase-architecture`、`/handoff` | 作業環境の改善やコードの手入れ |

## 7. 例：Issue #3 の場合

[Issue #3](https://github.com/KentaOsabe-Personal/insta-curator/issues/3)（アカウント登録の前にプロフィールを確認する）を題材に、実際の流れと、matt-skills に沿った流れを比べます。

**実際の流れ**

1. 普通の会話で設計案を出し、論点を決めた（`/grill-with-docs` は呼んでいない）
2. AI に Issue の下書きを書かせ、そのまま登録した（`/to-spec` のテンプレートではない）
3. 別のセッションで、どのスキルで実装するかを確かめてから Issue を実装し、PR #6 を出した

**matt-skills に沿った流れ**

この Issue は 1 セッションで終わる大きさなので、`/to-tickets` は使いません。

```text
/grill-with-docs   「登録前にプロフィールを確認したい」と始める
                   → 「API エラー時に登録させるか」「メモ欄をどこに置くか」などを質問の往復で決める
                   → 「確認（lookup）」を用語として残すかもここで決まる
/to-spec           同じセッションで実行 → 仕様が Issue になる（ready-for-agent）
/implement         同じセッションで続ける（議論をそのまま使えるため）
                   → tdd で実装 → code-review → コミット
PR                 pr の形式で本文を書き、Closes #<番号> を付けて develop 宛てに出す
/retro             （必要なら）作業環境の改善点を聞く
```

議論のセッションと実装のセッションを分けたい場合は、`/to-spec` のあとで `/clear` し、新しいセッションで `/implement #<番号>` とします。仕様は Issue に残っているので、議論の結論は失われません。ただし、議論の細かな経緯は Issue に書かれた範囲しか引き継がれません。

## 8. よくある迷いどころ

**Issue を実装させたいときは、`/implement` と `/implement-spec` のどちら？**
Issue 1 件なら `/implement #<番号>` です。`/implement-spec` は、`/to-tickets` で作ったチケット一式があることを前提にしています。

**`/to-spec` や `/to-tickets` は毎回必要？**
いいえ。1 セッションで終わる作業なら、`/grill-with-docs` のあとそのまま `/implement` して構いません。`/to-tickets` が必要なのは、複数セッションにまたがるときだけです。

**`/to-spec` が何も質問してこない**
仕様どおりの動作です。`/to-spec` は会話をまとめるだけです。詰めるのは、その前の `/grill-with-docs` の役目です。

**スキルを呼んでも、次のスキルに進んでくれない**
人が呼ぶスキル同士は、互いに呼び出せない作りです。各段階の区切りで、次のスキルを自分で打ちます。

**自分で作った Issue に `/triage` を使うべき？**
いいえ。`/triage` は、外から来た整理されていない Issue のためのものです。`/to-spec` や `/to-tickets` で作った Issue は、最初から実装できる状態（`ready-for-agent`）です。

**`GLOSSARY.md` や `docs/adr/` が無いけれど大丈夫？**
大丈夫です。書くべき用語や判断が出てきたときに作られます。前もって作る必要はありません。

**`code-review` を単独で使いたい**
比較の基準を付けて頼みます（例:「develop からの差分をレビューして」）。仕様はコミットメッセージの `#<番号>` などから自動で探してくれます。

**Codex で使うときは？**
`/` の代わりに `$` で呼びます（例: `$implement #3`）。`AGENTS.md` と `docs/agents/` は両方のハーネスで共通です。

**スキルを更新したい**
`npx skills@latest update` で更新し、差分を確認してからコミットします。自分で書き換える場合は、実体の `.agents/skills/` を編集します。

## 9. このリポジトリでの標準手順

| 作業の大きさ | 手順 |
|---|---|
| 小さな修正 | develop からブランチを切る → 普通に頼む → `code-review` → PR |
| 1 セッションの機能 | `/grill-with-docs` → `/to-spec` → `/implement` → PR → 必要なら `/retro` |
| 複数セッションの機能群 | `/grill-with-docs` → `/to-spec` → `/to-tickets`（ここまで同じセッション）→ `/implement-spec`、またはチケットごとに `/clear` → `/implement #<番号>` → PR → `/retro` |
| 迷ったとき | `/ask-matt <状況>` |

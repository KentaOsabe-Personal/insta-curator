# Gitleaks と Semgrep の調査

調査日: 2026-12-19。公式の README・ドキュメント・料金ページ・ソースコードを読んでまとめた。「判断」と書いたところは、資料ではなくこちらの考え。

## 結論

| | Gitleaks | Semgrep |
|---|---|---|
| 見つけるもの | コードや git の履歴に混ざった秘密情報（API キー、パスワード、トークン） | コードの書き方の問題（脆弱性、危険な設定） |
| 形態 | 手元や CI で動かす CLI | CLI（Community Edition）と、クラウドの管理画面（AppSec Platform） |
| このリポジトリでの料金 | 0 円 | 0 円（CE。Platform も Free の枠に収まる見込み） |
| アカウント登録 | 不要 | CE は不要、Platform は必要 |
| 注意点 | 機能追加は終了。作者は後継の Betterleaks へ移った | CE は 1 ファイル・1 関数の中しか追えず、見逃しがある |

判断:

- 役割が違うので、どちらか一方を選ぶものではない。
- 秘密情報の検出をこれから入れるなら、Gitleaks より後継の **Betterleaks** がよい。
- このリポジトリでは GitHub の secret scanning と push protection がすでに有効なので、秘密情報の検出は「push の前に手元で止める」ための上乗せになる。
- Semgrep を入れる意味が大きいのは Terraform と Dockerfile。Python と TypeScript だけなら、GitHub の CodeQL でも足りる。

## このリポジトリの現状

GitHub の API で確かめた（2026-12-19）。

- 公開リポジトリで、持ち主は個人アカウント
- secret scanning と push protection は有効。アラートは 0 件
- プロバイダー以外のパターン（`secret_scanning_non_provider_patterns`）は無効
- CodeQL（code scanning の default setup）は未設定
- 言語は Python、TypeScript、HCL（Terraform）の順に多い

## Gitleaks

### どういうものか

- git の履歴、ファイル、標準入力から、パスワード・API キー・トークンを正規表現などで探す CLI。ライセンスは MIT。[README][gl]
- 最新版は v8.30.1（2026-03-21）。[リリース][gl-rel]
- README の冒頭に、機能は完成していて新機能は取り込まない、今後はセキュリティ修正だけを出す、作者は Betterleaks に軸足を移す、と書かれている。[README][gl]
- 公式サイトには、Truffle Security がメンテナンスしていると書かれている。[gitleaks.io][gl-site]

### 料金

- CLI は無料。
- GitHub Action（`gitleaks-action`）は MIT ではなく独自の利用許諾。個人アカウントのリポジトリならライセンスキーは不要。Organization のリポジトリではキーが必要だが、キーは無料でもらえる。[Action の README][gla]、[許諾][gla-lic]

### 導入方法

手元で試す:

```bash
brew install gitleaks
```

```bash
gitleaks git -v --redact
```

`--redact` を付けると、見つけた値を伏せて表示する。見つかると終了コード 1 になる。[README][gl]

ほかの入れ方:

- **コミット前に止める**: [pre-commit](https://pre-commit.com/) の設定に `gitleaks` のフックを書く。README の例の `rev` は v8.24.2 と古いので、最新版に直す。
- **CI で動かす**: `gitleaks/gitleaks-action@v3` を使う。
  - v2 は、GitHub のランナーから Node 20 がなくなった 2026-09-16 以降は動かない。[Action の README][gla]
  - 公式の例は、履歴を全部見るために checkout に `fetch-depth: 0` を付けている。
  - PR にコメントを書く機能が既定で有効。このリポジトリの CI は `contents: read` だけなので、`GITLEAKS_ENABLE_COMMENTS: false` にするか、`pull-requests: write` を足す。

誤検知は、行に `gitleaks:allow` を書くか、`.gitleaksignore` や `.gitleaks.toml` で除外する。

## Betterleaks（Gitleaks の後継）

- Gitleaks の作者が開発している。MIT ライセンスで無料。開発は Aikido が支援。最新版は v2.0.3（2026-12-16）。[README][bl]
- `gitleaks:allow` のコメントはそのまま効く。[scanning.md][bl-scan]
- 見つけたキーが今も使えるかを、提供元の API に問い合わせて確かめる機能がある。既定では無効。[移行ガイド][bl-mig]
- **`-v` の意味が Gitleaks と違う。** Gitleaks では「詳しく表示」だが、Betterleaks v2 では「見つけたキーを提供元に送って確かめる」になる。付けなくても結果は表示されるので、`-v` は付けない。[移行ガイド][bl-mig]
- v2 は出たばかりなので、バージョンを固定して使う。
- README とドキュメントには、公式の GitHub Action の案内は見つからなかった。CI で動かすなら Docker イメージ（`ghcr.io/betterleaks/betterleaks`）を使う。

手元で試す:

```bash
brew install betterleaks
```

```bash
betterleaks git . --redact
```

コミット前に止めるなら、ルートに `.pre-commit-config.yaml` を置いて `pre-commit install` を実行する。フックは `git diff --cached`（コミットする差分）だけを調べる。[フックの定義][bl-hook]

```yaml
repos:
  - repo: https://github.com/betterleaks/betterleaks
    rev: v2.0.3
    hooks:
      - id: betterleaks
```

## Semgrep

### どういうものか

- コードの構造を理解して検索し、脆弱性や危険な書き方を見つける静的解析ツール。30 以上の言語に対応し、Python、TypeScript、TSX、Terraform、Dockerfile、Bash を含む。[README][sg]
- 最新版は v1.190.0（2026-12-17）。[リリース][sg-rel]

大きく 2 つに分かれる。[比較][sg-cmp]

| | Community Edition（CE） | AppSec Platform |
|---|---|---|
| 使い方 | CLI の `semgrep scan` | 登録して `semgrep ci`、または管理画面 |
| コードの解析 | 1 ファイル・1 関数の中だけ | ファイルや関数をまたいで追える |
| ルール | コミュニティのルールと自作ルール | 加えて Pro ルール |
| 依存ライブラリの脆弱性 | なし | Supply Chain |
| PR へのコメント、結果の管理 | なし | あり |

公式の README は、CE は解析範囲が狭く多くの問題を見逃すので、セキュリティ目的なら Platform を強く勧めるとしている。自社の有料製品への案内でもある点は割り引いて読む。[README][sg]

### 料金

[料金ページ][sg-price]より。

| プラン | 料金 | 主な内容 |
|---|---|---|
| CE | 無料 | CLI は LGPL-2.1。Platform の利用制限は受けない（[CE の CI ガイド][sg-ce-ci]） |
| Free | 無料 | Code と Supply Chain。10 人まで、非公開リポジトリは 10 個まで、AI クレジットは月 60 |
| Teams | Code と Supply Chain が各 30 ドル、Secrets が 15 ドル（1 人あたり月額） | SSO、サポート、AI クレジットは 1 人あたり月 20 |
| Enterprise | 見積もり | 専任担当、自社設置の SCM への対応など |

- 秘密情報を探す Semgrep Secrets は Free に含まれない。
- 料金ページの比較表では、公開リポジトリの数はどのプランでも無制限。課金対象の人数も、**非公開**リポジトリに過去 90 日でコミットした人だけを数える。[課金の説明][sg-bill]
- 資料のとおりなら、このリポジトリは Free で足りる。登録して確かめてはいない。
- Semgrep が管理するルールは、自分の業務の中での利用に限られる。再配布や、サービスとしての提供はできない。[ルールの許諾][sg-rules]

### 外に送られる情報

- ソースコードは送られない。[metrics][sg-metrics]
- `p/python` のように Registry のルールを使うと、既定で利用状況（実行時間、件数、IP アドレス、プロジェクト名のハッシュなど）が送られる。`--metrics off` で止められる。[metrics][sg-metrics]
- `--config auto` はプロジェクトの URL を Registry に送る。[CLI][sg-cli] `--metrics off` と一緒に使うとエラーになる。[ソースコード][sg-scan]
- Platform に登録して `semgrep ci` を使うと、ファイル名や検出結果も送られる。[metrics][sg-metrics]

### 導入方法

手元で試す。公式は `pipx` か `uv` を勧めていて、Homebrew 版は更新が遅れることがあるとしている（調査日の時点では、どちらも 1.190.0）。[CE の手順][sg-ce]

```bash
brew install semgrep
```

```bash
semgrep scan --metrics off --config p/python --config p/django --config p/typescript --config p/react --config p/terraform --config p/dockerfile
```

`semgrep scan` は、問題が見つかっても既定では終了コード 0 になる。CI で失敗させるには `--error` を付ける。[CLI][sg-cli] 公式の CE 用の例には付いていない。

CI に入れるなら、今の `ci-*.yml` に合わせて次の形になる（未実行）。

```yaml
name: CI (semgrep)

on:
  pull_request:
    branches: [main]
    types: [opened, synchronize, reopened, ready_for_review]

permissions:
  contents: read

concurrency:
  group: ${{ github.workflow }}-${{ github.ref }}
  cancel-in-progress: true

jobs:
  semgrep:
    if: ${{ !github.event.pull_request.draft }}
    runs-on: ubuntu-latest
    container:
      image: semgrep/semgrep:1.190.0
    steps:
      - uses: actions/checkout@v7
      - run: >-
          semgrep scan --error --metrics off
          --config p/python --config p/django
          --config p/typescript --config p/react
          --config p/terraform --config p/dockerfile
```

いきなり `--error` で入れると、既存のコードの指摘で PR が止まりうる。先に手元で 1 回動かし、直すものと無視するものを決めてから入れる。

Claude Code 用の公式プラグインもある（`/plugin marketplace add semgrep/mcp-marketplace`）。[README][sg]

## GitHub の標準機能との重なり

| やりたいこと | GitHub の標準機能 | 足りないところ |
|---|---|---|
| 秘密情報の検出 | secret scanning と push protection。公開リポジトリは無料で、有効になっている（[secret scanning][gh-ss]） | コミットの前には止められない。プロバイダー以外のパターンは無効になっている |
| コードの脆弱性の検出 | CodeQL。公開リポジトリなら追加のライセンスなしで使える（[code scanning][gh-cs]）。今は未設定 | 対応言語に Terraform と Dockerfile がない（[対応言語][codeql-lang]） |

## 決めたこと（2026-12-19）

CI で機密情報の漏洩と脆弱性を調べるために、次の組み合わせにした。どれも無料で、新しいサービスへの登録は要らない。

| 見るもの | 使うもの |
|---|---|
| 機密情報 | Betterleaks（CI とコミット前のフック） |
| Terraform、Dockerfile | Semgrep CE（CI） |
| Python、TypeScript、ワークフロー | CodeQL（GitHub の設定で有効にする） |
| 使っているライブラリ | dependency-review（CI）と Dependabot の通知（GitHub の設定で有効にする） |

- Semgrep を Terraform と Dockerfile に絞ったのは、CE ではファイルや関数をまたぐ問題を追えないため。Python と TypeScript は、またいで追える CodeQL に任せる。
- 導入の前に全体を調べた結果、本物の機密情報は 0 件だった（見つかった 4 件は CI のテスト用 DB のダミー）。Terraform と Dockerfile への指摘 5 件は、開発専用のイメージや、独自のドメインがないことによる意図した設計なので、理由を書いて除いた。
- Semgrep は、Intel の Mac では Homebrew で入らなかった。手元で動かすときは、CI と同じ Docker イメージを使う。

[gl]: https://github.com/gitleaks/gitleaks/blob/master/README.md
[gl-rel]: https://github.com/gitleaks/gitleaks/releases
[gl-site]: https://gitleaks.io
[gla]: https://github.com/gitleaks/gitleaks-action/blob/master/README.md
[gla-lic]: https://github.com/gitleaks/gitleaks-action/blob/master/LICENSE.txt
[bl]: https://github.com/betterleaks/betterleaks
[bl-scan]: https://github.com/betterleaks/betterleaks/blob/main/docs/scanning.md
[bl-mig]: https://github.com/betterleaks/betterleaks/blob/main/docs/v2_migration.md
[bl-hook]: https://github.com/betterleaks/betterleaks/blob/main/.pre-commit-hooks.yaml
[sg]: https://github.com/semgrep/semgrep/blob/develop/README.md
[sg-rel]: https://github.com/semgrep/semgrep/releases
[sg-cmp]: https://docs.semgrep.dev/semgrep-pro-vs-oss
[sg-price]: https://semgrep.dev/pricing/
[sg-bill]: https://docs.semgrep.dev/usage-and-billing/overview
[sg-rules]: https://semgrep.dev/legal/rules-license
[sg-metrics]: https://docs.semgrep.dev/metrics
[sg-cli]: https://docs.semgrep.dev/cli-reference
[sg-scan]: https://github.com/semgrep/semgrep/blob/develop/cli/src/semgrep/commands/scan.py
[sg-ce]: https://docs.semgrep.dev/getting-started/quickstart-ce
[sg-ce-ci]: https://docs.semgrep.dev/deployment/oss-deployment
[gh-ss]: https://docs.github.com/en/code-security/concepts/secret-security/secret-scanning
[gh-cs]: https://docs.github.com/en/code-security/concepts/code-scanning/code-scanning
[codeql-lang]: https://codeql.github.com/docs/codeql-overview/supported-languages-and-frameworks/

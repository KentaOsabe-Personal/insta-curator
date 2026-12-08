# AWS で外出時だけ動かす（Terraform）

規模：大（1〜2週間。Terraform の学習を含む）／前提：なし（アプリ側の変更を先にやる）

## 目的

- 外出先の iOS から、Mac がスリープしていても使えるようにする。
- Terraform でインフラを作る練習をする。

使うのは外出時だけなので、**使うときだけ iOS から起動し、使い終わったら止める**。止めている間の費用を小さくする。

## 現状

- アプリは `docker compose` でローカルだけで動いている（ポートは `127.0.0.1` だけに公開）。スマホからは ngrok の開発用ドメイン経由で使っている。
- Mac がスリープしていると、外から使えない。MacBook Air は、電源につないでいるときは自動でスリープしない設定になっている。ただし、バッテリーで動いているときや、蓋を閉じたときはスリープする。
- アプリには認証がない。
- フロントは同じオリジンの `/api/...` を呼ぶ（開発中は Vite のプロキシが中継）。
- 保存した投稿の画像は、ローカルのボリューム（`SAVED_IMAGES_DIR`）に置いている。
- バックエンドは外部と通信する（Instagram Graph API、Anthropic API、Instagram の CDN からの動画の中継と画像のダウンロード）。
- `/api/health` は DB に触らない。

## 決めたこと（2026-12-08）

| 論点 | 決定 |
|---|---|
| 使い方 | **外出時だけ**。iOS から起動・停止する |
| 作り方 | **Terraform** |
| アクセスの制限 | **Basic 認証**（CloudFront Functions）。IP 制限はしない。モバイル回線で IP が変わっても使え、費用もほぼかからない（下の「アクセスの制限」） |
| ドメイン | **取らない前提で進める**（必須ではないため）。CloudFront のデフォルトのドメイン（`xxxx.cloudfront.net`）と、そのデフォルトの証明書を使う |
| 利用時間 | 月 60 時間より少ない見込み |

## 決めること

`/grill-with-docs` で詰める。

- **止めているときに何を残すか**（費用と起動の速さの選択）
  - **B. ALB と ECS を使うときだけ作る（おすすめ）**：月 約 $4〜11（WAF なし）。起動して使えるまで 5〜10 分。Terraform で作って消すことが日常になるので、学習になる
  - **A. ALB は常設し、ECS のタスク数だけ 0 ⇄ 1 にする**：月 約 $28〜34（WAF なし。B より ALB の分だけ約 $23〜25 高い）。起動は 1〜2 分
  - 下の「設計案」と「費用」は B で書いている
- **WAF を付けるか**：アクセスの制限は Basic 認証で足りるので、WAF は必須ではない。付けるなら、パスワードの総当たりを抑えるレート制限のルールを置く（Terraform の練習にもなる）。月 約 $6〜7 増える
- **0 ACU の自動停止が、Aurora MySQL 8.4 で使えるか**。資料で確かめられたのは、Aurora MySQL 3.08 以上で使えることだけ。8.4 で使えなければ、8.0 互換の 3.x にする（Django 6.0 は MySQL 8.0 をまだサポートしている。6.1 で 8.4 以上が必須になる予定）。最低 0.5 ACU で常時動かすと、月 約 $55 かかる
- **保存画像の置き場所**：S3（django-storages などのコードの変更がいる）か EFS（コードの変更はいらない。マウントするだけ）
- **ローカルのデータを移すか**：空の DB から始めるか、`mysqldump` でタブ・アカウント・保存を Aurora に移すか
- **自動で止める条件**：毎晩決まった時刻に止めるだけにするか、起動から N 時間で止めるか
- **公開することを ADR に残すか**：「認証なしのローカル専用ツール」という前提を、AWS の上では変えることになる。ローカルの compose の設定（`127.0.0.1` だけに公開）は変えない
- **Instagram の長期トークンの更新**：約 60 日ごとの更新を、SSM Parameter Store の値の書き換えで済ませるか

## 設計案

「決めること」の B（ALB と ECS を使うときだけ作る）で書く。

### 構成

```text
iOS（Safari）
  └→ CloudFront（xxxx.cloudfront.net）＋ CloudFront Functions（Basic 認証）
       ├→ S3（ビルドしたフロント）                       … 常設
       └→ /api/* → ALB → ECS Fargate（バックエンド 1 タスク） … 使うときだけ
                            ├→ Aurora Serverless v2（0 ACU で自動停止） … 常設
                            ├→ S3 か EFS（保存画像）                … 常設
                            └→ インターネット（Graph API、Anthropic、Instagram CDN）
```

| 区分 | リソース |
|---|---|
| 常設 | VPC（2 AZ。パブリックサブネットと DB 用のプライベートサブネット）、S3（フロント）、CloudFront、CloudFront Functions と KeyValueStore（Basic 認証）、Aurora Serverless v2、ECR、SSM Parameter Store（秘密情報）、S3 か EFS（保存画像）、CloudWatch Logs、IAM |
| 使うときだけ | ALB、ECS サービス（タスク 1 つ）、CloudFront の `/api/*` のオリジン |
| 一度だけ作る | Terraform の state 用の S3 バケット、GitHub Actions の OIDC プロバイダーと IAM ロール |

- **NAT Gateway は使わない**（月 約 $45 かかる）。Fargate のタスクはパブリックサブネットに置いてパブリック IP を付け、セキュリティグループで ALB からの通信だけを受ける。外への通信はそのパブリック IP から出る。
- **Aurora はプライベートサブネット**に置き、ECS のタスクからだけ接続できるようにする。
- **ALB の直接アクセスを防ぐ**：ALB のセキュリティグループは、CloudFront のマネージドプレフィックスリスト（origin-facing）からだけ受ける。さらに、CloudFront がオリジンに付ける秘密のヘッダーを ALB のリスナールールで確かめ、ほかの CloudFront ディストリビューションからの通信も弾く。
- **CloudFront の `/api/*` はキャッシュしない**。Range ヘッダーと Cookie をオリジンに渡す（動画の中継のため）。
- **HTTP は HTTPS にリダイレクトする**（Basic 認証の ID とパスワードを平文で流さない）。
- WAF を付ける場合：CloudFront 用の WAF は **us-east-1 に作る**決まりがある。Terraform では us-east-1 の provider を別名（`alias`）で用意し、WAF だけそちらで作る。ほかは東京リージョン。

### 起動と停止の切り替え

ドメインを取らないので、ALB を作り直すたびに DNS 名が変わる。そこで CloudFront のディストリビューションは常設したまま、`/api/*` のオリジンだけを付け外しする。

- Terraform のルートモジュールは 1 つにして、変数 `enabled`（bool）で使うときだけのリソースを `count` で作る・消す。ディストリビューションの API のオリジンとビヘイビアは `dynamic` ブロックで付け外しする。
- 起動：`terraform apply -var="enabled=true"`
- 停止：`terraform apply -var="enabled=false"`（常設のリソースは残す。`destroy` は使わない）
- 起動のたびにディストリビューションの更新が入るので、使えるようになるまで 5〜10 分かかる見込み。
- 別の案：ドメインを取って（年 約 $15 ＋ ホストゾーン月 $0.5）、API のオリジンを固定の名前（ALB への別名）にすれば、ディストリビューションの更新はいらなくなる。state を常設とオンデマンドに分けやすくなる。

### iOS からの起動・停止

iOS の「ショートカット」アプリ → GitHub API → GitHub Actions で `terraform apply`。

1. 起動のショートカット：GitHub の `workflow_dispatch` API（`POST /repos/{owner}/{repo}/actions/workflows/{id}/dispatches`）を呼び、`enabled=true` を入力として渡す
2. GitHub Actions
   1. OIDC で AWS の IAM ロールを引き受ける（アクセスキーは置かない）
   2. `terraform apply` を実行する
   3. 起動したら、ECS の単発タスクで `migrate` を実行する
3. 停止のショートカット：同じワークフローを `enabled=false` で呼ぶ
4. 止め忘れの保険：定期実行のワークフロー（毎晩、`enabled=false` で `apply`）

- ワークフローには `concurrency` を付け、`apply` が同時に走らないようにする。
- iPhone には、このリポジトリの Actions の実行だけに権限を絞った fine-grained token を置く。
- state は S3 に置き、S3 のネイティブのロック（Terraform 1.10 以降の `use_lockfile`）を使う。DynamoDB はいらない。
- A を選んだ場合：ショートカット → Lambda の関数 URL → Lambda が ECS の `desiredCount` を 0 ⇄ 1 にする。止める予定は EventBridge Scheduler に入れる。

### アクセスの制限

- **CloudFront Functions の viewer request で Basic 認証をかける**。フロント（S3）と `/api/*` の両方のビヘイビアに付け、`Authorization` ヘッダーが合わなければ 401 と `WWW-Authenticate` を返す。アプリのコードは変えない。
- **ID とパスワードは CloudFront KeyValueStore に置く**。Terraform のコードと state には書かず、値は CLI で一度だけ入れる。パスワードは長いランダムな文字列にする。
- IP 制限はしない。外出先のモバイル回線で IP が変わっても、そのまま使える。
- 止めている間は API がないので、誰も操作できない。起動中に操作できるのは、ID とパスワードを知っている人だけになる。
- 費用：CloudFront Functions は 100 万回の実行で $0.10。個人の利用ではほぼ 0 円。

### アプリ側の変更（インフラより先にやる）

- バックエンドの本番用イメージ：`runserver` を gunicorn に、`DJANGO_DEBUG=false`。ARM（Graviton）向けにビルドする
- 起動時の `migrate` をやめ、単発タスクで実行する
- `ALLOWED_HOSTS`：CloudFront から届く Host と、ALB のヘルスチェック（Host がタスクの IP になる）を通す
- 保存画像を S3 か EFS に置く（「決めること」を参照）
- フロントは `npm run build` の成果物を S3 に置く
- 秘密情報（`IG_ACCESS_TOKEN`、`ANTHROPIC_API_KEY`、`DJANGO_SECRET_KEY`、DB のパスワード）は SSM Parameter Store から ECS のタスク定義に渡す

## 費用

東京リージョン、1 ドル 150 円で換算。単価は記憶にある値での概算なので、構築の前に [AWS Pricing Calculator](https://calculator.aws/) で確かめる。

| 項目 | 常設（月） | 使うときだけ（1 時間あたり） |
|---|---|---|
| Aurora（ストレージと I/O。停止中はコンピュートの課金なし） | 〜$0.5 | 〜$0.1（0.5〜1 ACU × $0.15） |
| ECR、S3、CloudWatch Logs、SSM | 〜$0.5 | ― |
| CloudFront と CloudFront Functions（無料枠の月 1TB に収まる） | 〜$0 | ― |
| ALB（時間 ＋ パブリック IPv4 2 つ） | ― | 〜$0.034 |
| Fargate（ARM、0.5 vCPU / 1GB ＋ パブリック IPv4） | ― | 〜$0.03 |
| **合計** | **約 $1** | **約 $0.16（約 25 円）** |

| 月の利用時間 | 月額 |
|---|---|
| 20 時間 | 約 $4（約 650 円） |
| 40 時間 | 約 $7.5（約 1,100 円） |
| 60 時間 | 約 $10.5（約 1,600 円） |

- WAF を付けるなら、どれも月 約 $6〜7（約 1,000 円）増える。

- Anthropic API の費用は別（1 投稿あたり約 $0.0004）。
- GitHub Actions の実行時間：1 回の外出で起動と停止に 15 分ほど使う。リポジトリが private なら、無料枠（月 2,000 分）に収まる見込み。
- AWS Budgets で、月の予算（たとえば 2,000 円）を超えそうなときに通知する。

## 実装ステップ

1. **アプリ側の変更**：本番用イメージ、gunicorn、`ALLOWED_HOSTS`、保存画像の置き場所。ローカルの compose で動作を確かめる
2. **Terraform の準備**：state 用の S3 バケット、GitHub Actions の OIDC と IAM ロール（手で一度だけ `apply`）
3. **常設のリソース**：VPC、S3、CloudFront（フロントだけ）、Basic 認証の CloudFront Functions と KeyValueStore、ECR、Aurora、SSM（WAF を付けるならここで）
4. **デプロイのワークフロー**（GitHub Actions）
   - バックエンド：ARM のイメージをビルドして ECR に push する
   - フロント：`npm run build` の成果物を S3 に同期し、CloudFront のキャッシュを消す（invalidation）
   - CloudFront の URL で画面が出ることと、ECR にイメージがあることを確かめる
5. **使うときだけのリソース**：`enabled` で ALB、ECS サービス、`/api/*` のオリジンを作る・消す。PC から `apply` して、iOS で一通り使えることを確かめる
6. **起動・停止のワークフロー**（GitHub Actions）：起動・停止（`workflow_dispatch`）、`migrate`、毎晩の自動停止
7. **iOS のショートカット**：起動と停止
8. **README** に、構成、デプロイと起動・停止のしかた、費用の目安を書く

## テスト方針

- アプリ側の変更：今までどおり、バックエンドとフロントのテストとチェックを通す。
- Terraform：`terraform fmt -check` と `terraform validate` を CI に足す。`plan` の差分を PR で確かめる。
- 起動と停止を何度か繰り返し、毎回きれいに `apply` が通ること、停止したあとに ALB と ECS のサービスが残っていないことを、コンソールか CLI で確かめる。
- Basic 認証：ID とパスワードがないと、フロントと `/api/*` のどちらも 401 になることを `curl` で確かめる。
- iOS で確かめること：モバイル回線で起動して使えること、Safari が ID とパスワードを覚えていること、動画が再生できること（動画の Range のリクエストにも認証が付くこと）、ホーム画面に追加したときも使えること。

## リスク

- **長い API のタイムアウト**：CloudFront のオリジンの応答タイムアウト（初期値 30 秒）を超えるおそれがある API が 2 つある。超えるなら、タイムアウトを延ばすか、1 回の処理を小さくする。
  - `/api/extractions/run`：最大 10 件を同期で抽出する
  - `POST /api/saved`：画像（カルーセルは子メディアも全部）をダウンロードしてから 201 を返す
- **起動直後の待ち時間**：ディストリビューションの更新（数分）と、Aurora の停止からの再開（約 15 秒）がある。
- **止め忘れ**：毎晩の自動停止と、AWS Budgets の通知で防ぐ。
- **トークンの扱い**：iPhone に GitHub のトークンを置く。権限を絞り、期限を付ける。
- **Basic 認証の限界**：ログアウトや試行回数の制限がない。パスワードを長くし、漏れたら KeyValueStore の値を変える。総当たりが気になるなら、WAF のレート制限を足す。
- **単価の変動**：概算は記憶にある値。構築の前に確かめる。

## 対象外

- 独自ドメイン（必要になったら「起動と停止の切り替え」の別の案と一緒に検討する）
- Cognito などでのログイン（Basic 認証で足りなくなったら検討する）
- 複数タスクでの冗長化、Multi-AZ の Aurora
- 本番とは別の検証環境

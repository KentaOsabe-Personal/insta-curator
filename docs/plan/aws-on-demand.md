# AWS で使うときだけ動かす（Terraform）

規模：大（1〜2週間。Terraform の学習を含む）／前提：なし（アプリ側の変更を先にやる）

## 目的

- 外出先の iOS から、Mac がスリープしていても使えるようにする。
- Terraform でインフラを作る練習をする。

**使うときだけ iOS から起動し、使い終わったら自分で止める**。止めている間の費用を小さくする。家でも AWS を使い、データは AWS のものだけを正とする。

## 現状

- アプリは `docker compose` でローカルだけで動いている（ポートは `127.0.0.1` だけに公開）。スマホからは ngrok の開発用ドメイン経由で使っている。
- Mac がスリープしていると、外から使えない。MacBook Air は、電源につないでいるときは自動でスリープしない設定になっている。ただし、バッテリーで動いているときや、蓋を閉じたときはスリープする。
- アプリには認証がない。
- フロントは同じオリジンの `/api/...` を呼ぶ（開発中は Vite のプロキシが中継）。
- 保存した投稿の画像は、ローカルのボリューム（`SAVED_IMAGES_DIR`）にファイルとして置いている（`backend/instagram/saved_posts.py` の `_write_images` と `saved_image`）。
- バックエンドは外部と通信する（Instagram Graph API、Anthropic API、Instagram の CDN からの動画の中継と画像のダウンロード）。
- Instagram のトークンは、起動時に環境変数 `IG_ACCESS_TOKEN` から読む。期限切れのエラー文は「.env の IG_ACCESS_TOKEN を更新してください」になっている。
- `/api/health` は DB に触らない。
- GitHub のリポジトリは public。

## 決めたこと

公開すること、AWS のデータを正にすることの理由は [ADR 0002](../adr/0002-publish-on-aws-with-basic-auth.md) に書いた。

### 2026-12-08

| 論点 | 決定 |
|---|---|
| 使い方 | **使うときだけ**。iOS から起動・停止する |
| 作り方 | **Terraform** |
| アクセスの制限 | **Basic 認証**（CloudFront Functions）。IP 制限はしない。モバイル回線で IP が変わっても使え、費用もほぼかからない（下の「アクセスの制限」） |
| ドメイン | **取らない**（必須ではないため）。CloudFront のデフォルトのドメイン（`xxxx.cloudfront.net`）と、そのデフォルトの証明書を使う |

### 2026-12-11

| 論点 | 決定 |
|---|---|
| データの正 | **AWS のデータだけを正とする**。家でも AWS を起動して使う。ローカルは開発用の別データにする（2 か所に保存が分かれると見返しにくいため） |
| 止めているときに何を残すか | **ALB と ECS を使うときだけ作る**。起動して使えるまで 5〜10 分かかるが、ALB を常設するより月 約 $23 安く、Terraform で作って消すことが日常になるので学習になる。待つのがつらくなったら、ALB だけ常設に変えられる |
| WAF | **付けない**。長いランダムなパスワードの Basic 認証で足りる。付けると月 約 $6〜7 増え、20 時間の月なら費用が約 2.5 倍になる。必要になったら足す |
| Aurora のバージョン | **Aurora MySQL 8.4.10 以上**。0 ACU の自動停止が使える（8.4.7、8.4.8 で使えるかは資料で確かめられなかった）。東京の Serverless v2 で使える |
| 保存画像の置き場所 | **S3**。コードは Django の Storage API（`default_storage`）を通して読み書きし、ローカルは `FileSystemStorage`、AWS は django-storages の `S3Storage` を設定で切り替える。バケットはフロントのものと分けて非公開にする。画像の URL は今の `/api/saved/<id>/images/<name>` のまま（バックエンドが S3 から読んで返す） |
| ローカルのデータ | **切り替えの日に一度だけ丸ごと移す**。ローカルの使用をやめ、DB を `mysqldump` で丸ごと Aurora に入れ、画像を `aws s3 sync` で S3 に移す。取得した投稿と抽出の結果も移るので、抽出をやり直す費用はかからない |
| 自動で止めるか | **止めない**。使い終わったら自分で止める。止め忘れには、AWS Budgets の通知で気づけるようにする |
| Instagram の長期トークンの更新 | **SSM Parameter Store の値を手で書き換える**（`aws ssm put-parameter --overwrite`）。次に起動したタスクから新しい値を使う。自動で更新する仕組みは作らない |
| public のリポジトリでの Actions | **public のまま**。`terraform` の出力はログに出さず、結果の 1 行だけにする。IAM ロールの信頼ポリシーは `main` ブランチからの実行だけに絞る |
| デプロイ | **`main` に入ったら自動**で、イメージを ECR に、フロントを S3 に反映する。起動のたびに単発タスクで `migrate` を実行する |
| AWS の有料プラン | ~~上げない~~ → **2026-12-11 に上げた**（下の「2026-12-11（ステップ 3 の apply のあと）」） |
| AWS をやめるとき | **データはローカルに戻さない**。やめるのは使わなくなったときなので |
| 止めている間に開いたとき | **特別な表示は作らない**。API が無いのでエラーになるが、個人で使うので困らない |

### 2026-12-11（ステップ 3 の apply のあと）

| 論点 | 決定 |
|---|---|
| AWS の有料プラン | **上げた**（コンソールの Billing から。Organizations は使わない）。無料プランでは Aurora MySQL を作れなかった（`FreeTierRestrictionError`）。無料プランの Aurora は、Aurora PostgreSQL を express configuration で作るものだけで、ストレージは 1 クラスター 1 GB まで（[Amazon Aurora on the AWS Free Tier](https://docs.aws.amazon.com/AmazonRDS/latest/AuroraUserGuide/aurora-free-tier.html)）。Fargate も、無料プランで使えるかを資料で確かめられなかった。残っているクレジットは、上げたあとも期限まで請求に充てられる（[Free Tier FAQs](https://aws.amazon.com/free/free-tier-faqs/) の Free Plan Q8） |

### 2026-12-12（ステップ 5）

| 論点 | 決定 |
|---|---|
| 使うときだけ作るもの | **ALB（ターゲットグループ、リスナー、リスナールール）、ECS サービス、CloudFront の `/api/*` のオリジンとビヘイビア、秘密のヘッダーの値**。どれも消したあとに何も残らない |
| ECS のクラスター、タスク定義、IAM のロール、ALB のセキュリティグループ | **常設**（置いておくだけなら無料）。クラスターは、止めている間もデプロイと `migrate` の単発タスクが同じ名前で指せる。IAM のロールを常設にすると、Actions のロールに IAM のロールを作る権限を持たせずに済む。ALB のセキュリティグループは、ALB を消した直後は ENI が残って消せないことがあり、停止が失敗するため |
| 変数 `enabled` の既定の値 | **置かない**。常設のリソースを変えるだけの `apply` でも毎回選ばせ、起動中のアプリをうっかり止めないようにする |
| CloudFront から ALB へ | **HTTP**。ドメインを取らないので、ALB に合う証明書が無い。CloudFront は POST などでは `Authorization` ヘッダーをオリジンに渡すので、**Basic 認証の関数で、確かめたあとに `Authorization` を消す** |
| 秘密のヘッダー | `X-Origin-Verify`。値は **起動のたびに Terraform が作り直す**（`random_password`）。CloudFront のオリジンとリスナールールに書くので state に残り、HTTP では平文で流れる。SG で CloudFront からしか受けないうえでの 2 つ目の守りなので、これで足りるとする |
| `/api/*` に渡すもの | マネージドポリシーの **CachingDisabled** と **AllViewer**（Host、Range、Cookie、クエリ文字列をすべて渡す）。Host は `xxxx.cloudfront.net` のまま届くので、`DJANGO_ALLOWED_HOSTS` はそれだけにする。HTTP で来た `/api/*` はリダイレクトせずに断る（`https-only`） |
| タイムアウト | CloudFront のオリジンの応答タイムアウトを **120 秒**（申請なしの上限）、ALB のアイドルタイムアウトを **180 秒**（短いと ALB が先に切る）、gunicorn の keep-alive を **190 秒**（ALB より短いと、ALB が使い回そうとした接続を先に閉じて、ときどき 502 になる） |
| 起動の `apply` が終わるとき | ECS のタスクが ALB のヘルスチェックに通るまで待つ（`wait_for_steady_state`）。終われば API が使える |
| Actions の権限（ステップ 5 で足したもの） | 常設の新しいリソースの読み取り、デプロイでのサービスの入れ替え（`ecs:UpdateService`）、起動・停止で使うときだけのリソースを作って消す権限（`toggle-app`）。**ディストリビューションの更新（`cloudfront:UpdateDistribution`）だけは、常設のリソースの設定を書き換える例外**として付ける。`/api/*` を付け外しするのに要るため。IAM は、常設の 2 つのロールをタスクに渡す `iam:PassRole` だけ |
| Aurora への接続 | **TLS でつなぎ、証明書とホスト名を確かめる**（`VERIFY_IDENTITY`）。Aurora MySQL 8.4 は既定で TLS の接続しか受けない（`require_secure_transport` が ON）。最初の `migrate` がこれで失敗した。本番用イメージに RDS の CA の証明書を入れ、`MYSQL_SSL_CA` を指定したときだけ TLS にする。ローカルの compose とテストは今のまま。パラメータグループで TLS を切る案は、VPC の中でも暗号化しておきたいので取らない |
| Aurora の `sql_mode` | **Django の接続ごとに、ローカルの MySQL 8.4 の既定と同じ値にする**（`init_command`）。Aurora の既定は strict でなく、最初の `migrate` で Django が警告した（`mysql.W002`）。strict でないと、長すぎる値などが黙って切り詰められ、ローカルとテストでは起きないので気づきにくい。パラメータグループで変える案は、Aurora の再起動がいるので取らない |
| フロントのバケットポリシー | data の `aws_iam_policy_document` をやめ、`jsonencode` で書く。data のままだと、ディストリビューションに変更がある `apply`（起動と停止のたび）でポリシーの書き換えが plan に出て、Actions のロールに無い権限が要るため |

### 2026-12-12（ステップ 6）

| 論点 | 決定 |
|---|---|
| ワークフロー | `.github/workflows/toggle-app.yml`。`workflow_dispatch` の boolean の入力 `enabled` で起動・停止する。実行の名前は「起動」か「停止」にして、iOS から一覧で見分けられるようにする |
| `migrate` の順番 | **起動の `apply` の前に**実行する。クラスター、タスク定義、タスクのセキュリティグループは常設なので、止めている間でも単発タスクを動かせる。失敗したら起動しない（ALB を作って 10 分待つ前に分かる。新しいイメージを古いスキーマで動かさない）。Aurora もここで再開する |
| 常設のリソースの差分 | **`plan` を見て、使うときだけのリソースとディストリビューションの更新のほかに差分があれば、`apply` せずに止める**。`main` のコードを手元でまだ `apply` していないと、権限の無い変更の途中で失敗して作りかけが残るか、ディストリビューションの差分を黙って戻すため。手元から `apply` するのは `main` に入ったコードだけにする |
| 失敗したときのログ | 結果の 1 行に加えて、**失敗したリソースのアドレスと、足りない権限の名前だけ**を出す。Actions のロールの権限が足りないことは Actions でしか分からず、1 行だけでは直せないため。エラーの本文（バケット名、ドメイン、ARN が入る）は出さない |
| `budget_email` | Secrets の `BUDGET_EMAIL` から `TF_VAR_budget_email` で渡す |
| `concurrency` | 起動・停止だけのグループにし、キャンセルしない。デプロイと同じグループにすると、待っている実行が 1 つに絞られ、片方が取り消されるため |

### 2026-12-12（ステップ 7）

| 論点 | 決定 |
|---|---|
| ショートカットの数 | **1 つにして、メニューで「起動」「停止」「状態」を選ぶ**。トークンを置く場所が 1 か所になり、更新で書き換えるのも 1 か所で済む |
| 状態の確かめ方 | **ショートカットの「状態」で、Safari で Actions の `toggle-app.yml` の実行の一覧を開く**。起動に 15〜20 分かかるので、使えるようになったかを iPhone だけで知るため。public のリポジトリなのでサインインはいらず、失敗したときのログもそのまま見られる。API の応答をショートカットで読み解くより、組むのが簡単 |
| 起動・停止の結果 | **応答をそのまま表示し、`message` があれば失敗と見る**。応答は API の版によって空（204）か実行の ID（200）なので、中身の形に頼らない。`X-GitHub-Api-Version` は `2022-11-28` に固定する |
| `enabled` の送り方 | **文字列の `"true"` と `"false"`**。PC からの `gh workflow run -f` と同じ形にして、どちらかで確かめれば両方に通じるようにする |
| ショートカットの作り方 | **Mac でファイルを作って取り込む**（`infra/ios/build_shortcut.py`。macOS の `shortcuts sign` で署名する）。アプリで一から組むのは手順が多く、まちがえやすいため。トークンはファイルに入れず、取り込むときに貼る |
| トークン | **fine-grained token。このリポジトリだけ、「Actions」の Read and write だけ、期限 90 日**。期限が来たら「Regenerate token」で作り直してショートカットに貼り直す。同じトークンで `deploy.yml` も動かせるが、`main` をデプロイし直すだけなので許す |

### 2026-12-12（ステップ 8、9）

| 論点 | 決定 |
|---|---|
| データの移行（ステップ 8） | **手順書を作らず、手で移す**。データが少ないので、AWS の動作確認を兼ねて自分で移す |
| README（ステップ 9） | **ルートの `README.md` には、構成、起動と停止、デプロイ、トークンとキーの更新、費用の目安の概要だけを書く**。最初の構築や失敗したときの細かい手順は `infra/app/README.md` と `infra/bootstrap/README.md` に置き、リンクする。同じ手順を 2 か所に書くと、片方だけ直してずれるため |

## 設計

### 構成

```text
iOS（Safari）
  └→ CloudFront（xxxx.cloudfront.net）＋ CloudFront Functions（Basic 認証）
       ├→ S3（ビルドしたフロント）                       … 常設
       └→ /api/* → ALB → ECS Fargate（バックエンド 1 タスク） … 使うときだけ
                            ├→ Aurora Serverless v2（0 ACU で自動停止） … 常設
                            ├→ S3（保存画像。ゲートウェイエンドポイント経由） … 常設
                            └→ インターネット（Graph API、Anthropic、Instagram CDN）
```

| 区分 | リソース |
|---|---|
| 常設 | VPC（2 AZ。パブリックサブネットと DB 用のプライベートサブネット、S3 のゲートウェイエンドポイント）、S3（フロント）、S3（保存画像）、CloudFront、CloudFront Functions と KeyValueStore（Basic 認証）、Aurora Serverless v2、ECR、SSM Parameter Store（秘密情報）、CloudWatch Logs、IAM（タスクの実行ロールとタスクロール）、ECS のクラスターとタスク定義、ALB とタスクのセキュリティグループ、AWS Budgets |
| 使うときだけ | ALB（ターゲットグループ、リスナー、リスナールール）、ECS サービス（タスク 1 つ）、CloudFront の `/api/*` のオリジンとビヘイビア |
| 一度だけ作る | Terraform の state 用の S3 バケット、GitHub Actions の OIDC プロバイダーと IAM ロール |

- **NAT Gateway は使わない**（月 約 $45 かかる）。Fargate のタスクはパブリックサブネットに置いてパブリック IP を付け、セキュリティグループで ALB からの通信だけを受ける。外への通信はそのパブリック IP から出る。
- **S3 のゲートウェイエンドポイント**（無料）を置き、タスクから保存画像の S3 への通信をインターネットに出さない。
- ECS のタスクロールには、保存画像のバケットへの `s3:GetObject`、`s3:PutObject`、`s3:DeleteObject` と `s3:ListBucket` を付ける。`ListBucket` がないと、無い画像の読み出しが 404 ではなく 403 になり、API が 500 を返す。タスク定義の環境変数には `SAVED_IMAGES_BUCKET` と `AWS_REGION` を渡す。
- **Aurora はプライベートサブネット**に置き、ECS のタスクからだけ接続できるようにする。
- **ALB の直接アクセスを防ぐ**：ALB のセキュリティグループは、CloudFront のマネージドプレフィックスリスト（origin-facing）からだけ受ける。さらに、CloudFront がオリジンに付ける秘密のヘッダーを ALB のリスナールールで確かめ、ほかの CloudFront ディストリビューションからの通信も弾く。
- **CloudFront から ALB へは HTTP**（ALB に合う証明書が無いため）。Basic 認証の `Authorization` ヘッダーは、CloudFront Functions で確かめたあとに消し、ALB へは送らない。
- **CloudFront の `/api/*` はキャッシュしない**。Range ヘッダーと Cookie をオリジンに渡す（動画の中継のため）。
- **HTTP は HTTPS にリダイレクトする**（Basic 認証の ID とパスワードを平文で流さない）。

### Aurora

- Aurora MySQL 8.4.10 以上、Serverless v2、最小 0 ACU。`SecondsUntilAutoPause` は既定の 300 秒。
- 0 ACU からの再開はふつう約 15 秒。24 時間を超えて止まっていると深い休止に入り、30 秒以上かかることがある。Django の DB の接続タイムアウトは、これより長くする。
- 接続が 1 本でも開いていると止まらない。RDS Proxy と binlog レプリケーションも止まるのを妨げるので使わない。ECS のタスクを消せば接続も切れる。
- 自動バックアップは既定（保持 1 日）のまま。

### 起動と停止の切り替え

ドメインを取らないので、ALB を作り直すたびに DNS 名が変わる。そこで CloudFront のディストリビューションは常設したまま、`/api/*` のオリジンとビヘイビアだけを付け外しする。

- Terraform のルートモジュールは 1 つにして、変数 `enabled`（bool）で使うときだけのリソースを `count` で作る・消す。ディストリビューションの API のオリジンとビヘイビアは `dynamic` ブロックで付け外しする。
- 起動：`terraform apply -var="enabled=true"`
- 停止：`terraform apply -var="enabled=false"`（常設のリソースは残す。`destroy` は使わない）
- 起動のたびにディストリビューションの更新が入るので、使えるようになるまで 5〜10 分かかる見込み。家で使うときも、使い始める少し前に起動しておく。
- 止めている間は `/api/*` のビヘイビアがないので、API へのリクエストはフロントの S3 に流れてエラーになる。特別な表示は作らない。
- 別の案：ドメインを取って（年 約 $15 ＋ ホストゾーン月 $0.5）、API のオリジンを固定の名前（ALB への別名）にすれば、ディストリビューションの更新はいらなくなる。state を常設とオンデマンドに分けやすくなる。

### iOS からの起動・停止

iOS の「ショートカット」アプリ → GitHub API → GitHub Actions で `terraform apply`。

1. ショートカットで「起動」を選ぶ：GitHub の `workflow_dispatch` API（`POST /repos/{owner}/{repo}/actions/workflows/{id}/dispatches`）を呼び、`enabled=true` を入力として渡す
2. GitHub Actions
   1. OIDC で AWS の IAM ロールを引き受ける（アクセスキーは置かない）
   2. `terraform plan` を実行し、常設のリソースに差分があれば止める
   3. 起動のときは、ECS の単発タスクで `migrate` を実行する（`apply` の前）
   4. 2 の `plan` を `apply` する
3. ショートカットで「停止」を選ぶ：同じワークフローを `enabled=false` で呼ぶ
4. ショートカットで「状態」を選ぶ：Safari で Actions の実行の一覧を開き、最後の実行の名前（起動か停止）と進み具合を見る

- ショートカットは 1 つにして、メニューで起動・停止・状態を選ぶ（トークンを 1 か所に置くため）。

- 自動では止めない。止め忘れには AWS Budgets の通知で気づく。
- ワークフローには `concurrency` を付け、`apply` が同時に走らないようにする。
- iPhone には、このリポジトリの Actions の実行だけに権限を絞った fine-grained token を置く。
- state は S3 に置き、S3 のネイティブのロック（Terraform 1.10 以降の `use_lockfile`）を使う。DynamoDB はいらない。
- Terraform のルートモジュールは 2 つに分ける。`infra/bootstrap`（state のバケット、OIDC、IAM ロール。手で `apply` する。state のキーは `bootstrap/terraform.tfstate`）と、ステップ 3 以降のリソースを置くもの（state のキーは `app/terraform.tfstate`）。`enabled` の切り替えで、state のバケットや Actions のロールに触れないようにするため。
- Actions のロールの権限は、state の `app/` の読み書きと、ステップ 3 の常設のリソースの読み取り。常設のリソースの設定を変えるのは手元からの `apply` だけにし、設定の書き込みの権限は付けない（例外は、`/api/*` を付け外しするためのディストリビューションの更新だけ）。使うときだけのリソースは、作って消す権限を付ける。デプロイ（ステップ 4）のために、中身の書き込み（ECR へのイメージの push、フロントのバケットのオブジェクトの置き換え、CloudFront のキャッシュの消去）だけは付ける。ステップ 3〜6 でリソースを足すたびに、そのステップで要る権限を `infra/bootstrap` に足して、手で `apply` する。`app` の `apply` は state にあるリソースをすべて読み直すので、常設のリソースの読み取りも要る。ロールは、起動・停止とデプロイで 1 つを共有する。
- state のバケット名と、ロールの ARN（アカウント ID を含む）は、コードに書かない。手元は gitignore した `backend.hcl`、Actions は Secrets（`TF_STATE_BUCKET`、`AWS_ROLE_ARN`）で渡す。

### public のリポジトリで Actions を動かす

public のリポジトリでは、Actions のログを誰でも読める。`terraform` の出力には、CloudFront のドメインや、ARN に含まれる AWS のアカウント ID が出る。

- `plan` と `apply` の出力はログに出さず、成功したか失敗したかの 1 行だけを出す。
- IAM ロールの信頼ポリシーは、このリポジトリの `main` ブランチからの実行だけに絞る。fork からの PR では AWS に入れない。
  - このリポジトリは 2026-07-15 より後に作ったので、`sub` は owner と repo の ID を含む不変の形式になる（`repo:KentaOsabe-Personal@277162837/insta-curator@1459782959:ref:refs/heads/main`）。名前だけの形式では合わない。
  - ワークフローのジョブに `environment:` を付けると、`sub` が `repo:...:environment:<name>` に変わって合わなくなる。`environment:` は使わない。
- 秘密情報はコードと state に書かない（SSM Parameter Store と KeyValueStore に、CLI で入れる）。

### デプロイ

`main` に入ったら、GitHub Actions で次を実行する。

- バックエンド：ARM のイメージをビルドして ECR に push する
- フロント：`npm run build` の成果物を S3 に同期し、CloudFront のキャッシュを消す（invalidation）
- 起動中なら、ECS のサービスのタスクを入れ替えて新しいイメージを使わせる（`update-service --force-new-deployment`。タスク定義は `latest` のまま）

止めているときは、次に起動したタスクが新しいイメージを使う。

- ワークフローは `.github/workflows/deploy.yml`。`main` への push と、手での実行（`workflow_dispatch`）で動く。
- イメージのタグは `latest` とコミットの SHA。タスク定義は `latest` を使う。ARM のランナー（`ubuntu-24.04-arm`）でビルドする。
- フロントのバケット名とディストリビューションの ID は、Secrets（`FRONTEND_BUCKET`、`CLOUDFRONT_DISTRIBUTION_ID`）で渡す。
- `index.html` は `Cache-Control: no-cache`、名前にハッシュの付いた `assets/` は長くキャッシュさせる。

### アクセスの制限

- **CloudFront Functions の viewer request で Basic 認証をかける**。フロント（S3）と `/api/*` の両方のビヘイビアに付け、`Authorization` ヘッダーが合わなければ 401 と `WWW-Authenticate` を返す。サイトのアイコン（置いていない）だけは、認証を求めず 404 を返す。アプリのコードは変えない。認証に通って画面を開いたら、1 年有効な署名付きの Cookie を渡し、次からは Cookie だけでも通す（iOS のホーム画面からアプリとして開けるように。ADR 0002）。
- **ID とパスワードは CloudFront KeyValueStore に置く**。Terraform のコードと state には書かず、値は CLI で一度だけ入れる。パスワードは長いランダムな文字列にする。
- IP 制限はしない。外出先のモバイル回線で IP が変わっても、そのまま使える。
- 止めている間は API がないので、誰も操作できない。起動中に操作できるのは、ID とパスワードを知っている人と、ログインの Cookie を持つ端末だけになる。
- 費用：CloudFront Functions は 100 万回の実行で $0.10。個人の利用ではほぼ 0 円。

### 秘密情報

`IG_ACCESS_TOKEN`、`ANTHROPIC_API_KEY`、`DJANGO_SECRET_KEY`、DB のパスワードは、SSM Parameter Store から ECS のタスク定義に渡す。

- パラメータの名前は `/insta-curator/<環境変数の名前>`（`IG_USER_ID` も入れる）。
- DB のパスワードと `DJANGO_SECRET_KEY` は、最初の `apply` で Terraform がランダムに作り、Aurora と SSM に write-only の引数（`master_password_wo`、`value_wo`）で渡す。state には残らない（Terraform 1.11 以降）。
- `IG_USER_ID`、`IG_ACCESS_TOKEN`、`ANTHROPIC_API_KEY` は、Terraform が仮の値でパラメータを作り、本当の値を CLI で上書きする。

- Instagram の長期トークンは約 60 日ごとに発行し直し、`aws ssm put-parameter --overwrite` で書き換える。次に起動したタスクから新しい値を使う（起動中なら ECS のサービスを更新する）。
- 期限が近いときの警告と、期限切れのエラー文は「.env を更新」と言っているので、AWS でも通じる文言に直す。

### アプリ側の変更（インフラより先にやる）

- バックエンドの本番用イメージ：`runserver` を gunicorn に、`DJANGO_DEBUG=false`。ARM（Graviton）向けにビルドする
- 起動時の `migrate` をやめ、単発タスクで実行する
- `ALLOWED_HOSTS`：CloudFront から届く Host を `DJANGO_ALLOWED_HOSTS` で通す。ALB のヘルスチェック（Host がタスクの IP になる）には、Host を確かめる前にミドルウェア（`health/middleware.py`）が答える
- 保存画像の読み書きを Django の Storage API に移す。ローカルは `FileSystemStorage`、AWS は `S3Storage`（django-storages）にする。テストはファイルのままで動く
- DB の接続タイムアウトを、Aurora の再開（30 秒以上かかることがある）より長くする
- トークンの警告とエラーの文言を直す
- フロントは `npm run build` の成果物を S3 に置く

### データの移行

切り替えの日に一度だけ行う。

1. ローカルの使用をやめる
2. `mysqldump` で DB を丸ごと出し、Aurora に入れる。Aurora はプライベートサブネットにあるので、ECS の単発タスクなどで流し込む（やり方は実装のときに決める）
3. 保存画像を `aws s3 sync` で保存画像のバケットに移す。キーは今のディレクトリの構成（`<保存の id>/<ファイル名>`）のままにする
4. iOS で、タブ、アカウント、保存と画像が見えることを確かめる

そのあと、ローカルは開発用の別データとして使う。AWS をやめるときに、データをローカルに戻すことはしない。

## 費用

東京リージョン、1 ドル 150 円で換算。Aurora の単価（ACU 時間 $0.15、ストレージ $0.12/GB 月、I/O $0.24/100 万件。Aurora Standard）は AWS の Price List API で確かめた（2026-12-10 更新の値）。ほかの単価は記憶にある値での概算なので、構築の前に [AWS Pricing Calculator](https://calculator.aws/) で確かめる。

| 項目 | 常設（月） | 使うときだけ（1 時間あたり） |
|---|---|---|
| Aurora（ストレージと I/O。停止中はコンピュートの課金なし） | 〜$0.5 | 〜$0.1（0.5〜1 ACU × $0.15） |
| ECR、S3（フロントと保存画像）、CloudWatch Logs、SSM | 〜$0.5 | ― |
| CloudFront と CloudFront Functions（無料枠の月 1TB に収まる） | 〜$0 | ― |
| AWS Budgets（2 つまで無料） | $0 | ― |
| ALB（時間 ＋ パブリック IPv4 2 つ） | ― | 〜$0.034 |
| Fargate（ARM、0.5 vCPU / 1GB ＋ パブリック IPv4） | ― | 〜$0.03 |
| **合計** | **約 $1** | **約 $0.16（約 25 円）** |

| 月の利用時間 | 月額 |
|---|---|
| 20 時間 | 約 $4（約 650 円） |
| 60 時間 | 約 $10.5（約 1,600 円） |
| 120 時間 | 約 $20（約 3,000 円） |

- 止め忘れると、1 日で約 $3.8、1 か月で約 $115 かかる。
- Anthropic API の費用は別（1 投稿あたり約 $0.0004）。
- GitHub Actions：リポジトリが public なので、実行時間は無料。
- AWS Budgets で、月の予算（$13 ≒ 2,000 円）を超えそうなときにメールで通知する。予算は USD で決める。クレジットで相殺されると通知が来ないので、クレジットを引く前の額で見る。

## 実装ステップ

1. **アプリ側の変更**：本番用イメージ、gunicorn、`ALLOWED_HOSTS`、保存画像の Storage API、DB の接続タイムアウト、トークンの文言。ローカルの compose で動作を確かめる
2. **Terraform の準備**：state 用の S3 バケット、GitHub Actions の OIDC と IAM ロール（手で一度だけ `apply`）。`infra/bootstrap`。手順は `infra/bootstrap/README.md`。CI に `terraform fmt -check` と `validate` を足す
3. **常設のリソース**：VPC（S3 のゲートウェイエンドポイントを含む）、S3（フロントと保存画像）、CloudFront（フロントだけ）、Basic 認証の CloudFront Functions と KeyValueStore、ECR、Aurora、SSM、AWS Budgets。`infra/app`。手順は `infra/app/README.md`。ECS のタスクのセキュリティグループ（Aurora が参照する）とロググループも、ここで常設で作る
4. **デプロイのワークフロー**（GitHub Actions。`main` に入ったら動く）
   - バックエンド：ARM のイメージをビルドして ECR に push する
   - フロント：`npm run build` の成果物を S3 に同期し、CloudFront のキャッシュを消す
   - CloudFront の URL で画面が出ることと、ECR にイメージがあることを確かめる
   - 手順は `infra/app/README.md` の「デプロイ」
5. **使うときだけのリソース**：`enabled` で ALB、ECS サービス、`/api/*` のオリジンとビヘイビアを作る・消す。PC から `apply` して、iOS で一通り使えることを確かめる。デプロイのワークフローに、起動中なら ECS のサービスを新しいイメージで更新することを足す。手順は `infra/app/README.md` の「起動と停止（PC から）」
6. **起動・停止のワークフロー**（GitHub Actions）：起動・停止（`workflow_dispatch`）、`migrate`。出力をログに出さないこと。`.github/workflows/toggle-app.yml`。手順は `infra/app/README.md` の「起動と停止（Actions から）」
7. **iOS のショートカット**：起動、停止、状態（Actions の実行の一覧を開く）。ショートカットは Mac でファイルを作って取り込む（`infra/ios/build_shortcut.py`）。手順は `infra/app/README.md` の「起動と停止（iOS から）」
8. **データの移行**：上の「データの移行」の流れで、手で移す（データが少ないので、手順書は作らない）
9. **README** に、構成、デプロイと起動・停止のしかた、トークンの更新のしかた、費用の目安を書く（ルートの `README.md` の「AWS で使う」）

## テスト方針

- アプリ側の変更：今までどおり、バックエンドとフロントのテストとチェックを通す。保存画像は、Storage API に移したあとも今のテストが通ること。
- Terraform：`terraform fmt -check` と `terraform validate` を CI に足す。`plan` の差分は手元で確かめる（public のリポジトリの PR には出さない）。
- 起動と停止を何度か繰り返し、毎回きれいに `apply` が通ること、停止したあとに ALB と ECS のサービスが残っていないことを、コンソールか CLI で確かめる。
- Actions のログに、CloudFront のドメインやアカウント ID が出ていないことを確かめる。
- Basic 認証：ID とパスワードがないと、フロントと `/api/*` のどちらも 401 になることを `curl` で確かめる。
- iOS で確かめること：モバイル回線で起動して使えること、Safari が ID とパスワードを覚えていること、動画が再生できること（動画の Range のリクエストにも認証が付くこと）、保存した画像が表示されること、ホーム画面に追加したときも使えること。

## リスク

- **長い API のタイムアウト**：CloudFront のオリジンの応答タイムアウトは 120 秒にした（申請なしの上限）。これを超えるおそれがある API が 2 つある。超えると CloudFront が 504 を返す（バックエンドの処理は最後まで続く）。超えるなら、上限の引き上げを申請するか、1 回の処理を小さくする。
  - `/api/extractions/run`：最大 10 件を同期で抽出する（1 件 30 秒までなので、最悪で約 300 秒）
  - `POST /api/saved`：画像（カルーセルは子メディアも全部）をダウンロードしてから 201 を返す
- **起動直後の待ち時間**：ALB の作成とディストリビューションの更新（数分）と、Aurora の停止からの再開（約 15 秒。24 時間を超えて止まっていると 30 秒以上）がある。
- **止め忘れ**：自動では止めないので、AWS Budgets の通知で気づく。
- **クレジットの期限**：有料プランに上げたので、クレジットを使い切るか期限が来たあとは、使った分がそのまま請求される。期限は資料によって 6 か月と 12 か月の両方の書き方があるので、コンソールの Billing の「Credits」で確かめる。止め忘れには AWS Budgets の通知で気づく。
- **トークンの扱い**：iPhone に GitHub のトークンを置く。権限を絞り、期限を付ける。
- **Basic 認証の限界**：ログアウトや試行回数の制限がない。パスワードを長くし、漏れたら KeyValueStore の値を変える。総当たりが気になるなら、WAF のレート制限を足す。
- **単価の変動**：Aurora 以外の概算は記憶にある値。構築の前に確かめる。

## 対象外

- 独自ドメイン（必要になったら「起動と停止の切り替え」の別の案と一緒に検討する）
- WAF（総当たりが気になったら、レート制限のルールで足す。CloudFront 用の WAF は us-east-1 に作る決まりがあるので、Terraform では us-east-1 の provider を `alias` で用意する）
- ALB の常設（起動を 1〜2 分にしたくなったら検討する。月 約 $23 増える）
- 自動での停止
  - その後、使っていない起動を 30 分ごとに確認して自動で止めることにした（[#54](https://github.com/KentaOsabe-Personal/insta-curator/issues/54)）
- 止めている間の「停止中」の表示
  - [#54](https://github.com/KentaOsabe-Personal/insta-curator/issues/54) で、一文だけを出すようにした
- Cognito などでのログイン（Basic 認証で足りなくなったら検討する）
- 複数タスクでの冗長化、Multi-AZ の Aurora
- 本番とは別の検証環境
- AWS からローカルへのデータの戻しと、定期的なバックアップ

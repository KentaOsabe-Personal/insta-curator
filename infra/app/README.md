# infra/app

AWS で使うときだけ動かすためのルートモジュール（[計画](../../docs/plan/aws-on-demand.md)）。state のキーは `app/terraform.tfstate`（バケットは `infra/bootstrap` で作ったもの）。

今は常設のリソース（実装ステップ 3）だけを置く。ALB、ECS サービス、CloudFront の `/api/*` は、ステップ 5 で変数 `enabled` を足して付け外しする。

| ファイル | リソース |
|---|---|
| `vpc.tf` | VPC（2 AZ）、パブリックサブネットと DB 用のプライベートサブネット、S3 のゲートウェイエンドポイント、ECS のタスクと Aurora のセキュリティグループ。NAT Gateway は使わない |
| `s3.tf` | フロントのバケット（CloudFront から OAC で読む）、保存画像のバケット（バージョニングあり、`prevent_destroy`）。どちらも非公開、HTTPS のみ |
| `cloudfront.tf` | ディストリビューション（今はフロントだけ）、Basic 認証の CloudFront Functions と KeyValueStore |
| `functions/basic_auth.js` | Basic 認証の関数。KeyValueStore のキー `basic-auth` と照らし合わせる。キーが無いときはだれも通さない |
| `ecr.tf` | バックエンドのイメージのリポジトリ、タスクのロググループ |
| `aurora.tf` | Aurora MySQL 8.4 Serverless v2（最小 0 ACU、300 秒で自動停止）。`deletion_protection` あり |
| `secrets.tf` | SSM Parameter Store の秘密情報（`/insta-curator/<環境変数の名前>`） |
| `budgets.tf` | 月の予算（既定 $13 ≒ 2,000 円）。実際の額が 80%、見込みが 100% を超えたらメールで知らせる |

## 秘密情報の扱い

コードと Terraform の state には、秘密情報を書かない。

| 値 | 入れ方 |
|---|---|
| `MYSQL_PASSWORD`（Aurora のマスターパスワード） | 最初の `apply` で Terraform がランダムに作り、Aurora と SSM に write-only の引数で渡す（state に残らない） |
| `DJANGO_SECRET_KEY` | 同上 |
| `IG_USER_ID`、`IG_ACCESS_TOKEN`、`ANTHROPIC_API_KEY` | Terraform は仮の値でパラメータだけを作る。本当の値は CLI で上書きする（下の手順） |
| Basic 認証の ID とパスワード | CloudFront KeyValueStore に CLI で入れる（下の手順） |
| 予算の通知先のメールアドレス | gitignore した `terraform.tfvars` で渡す |

## 前提

- Terraform 1.11 以降（write-only の引数のため）
- AWS CLI にサインインした認証情報（[infra/bootstrap/README.md](../bootstrap/README.md) の「前提」と同じ）
- `infra/bootstrap` の `apply` が済んでいること。Actions のロールに、このモジュールのリソースを読む権限（`read-app-resources`）があること

```bash
export AWS_PROFILE=insta-curator
```

## 最初の apply（一度だけ）

値を入れるコマンドは、zsh と bash のどちらでも動くように書いてある（zsh の `read` には `-p` が無い）。パスワードやトークンは、コマンドの行に直接書かない（シェルの履歴に残る）。

1. `backend.hcl` と `terraform.tfvars` を用意する（どちらもコミットしない）

   ```bash
   cd infra/app
   cp ../bootstrap/backend.hcl backend.hcl
   cp terraform.tfvars.example terraform.tfvars
   ```

   `terraform.tfvars` の `budget_email` に、予算の通知を受けるメールアドレスを入れる。

2. 作るものを確かめて、`apply` する。CloudFront と Aurora の作成に 10〜20 分かかる

   ```bash
   terraform init -backend-config=backend.hcl
   ```

   ```bash
   terraform plan
   ```

   ```bash
   terraform apply
   ```

3. Basic 認証の ID とパスワードを KeyValueStore に入れる。ID とパスワードは自分で決める（パスワードは長めにする）。`Password:` と出たら打つか貼り付けて Enter。最後に `curl` で認証が通ることを確かめる（フロントのバケットはまだ空なので、通ると `403` になる）

   ```bash
   BASIC_USER=<ID>
   printf 'Password: '; read -r BASIC_PASSWORD
   BASIC_PASSWORD="$(printf '%s' "$BASIC_PASSWORD" | sed $'s/\x1b\\[20[01]~//g')"
   KVS_ARN="$(terraform output -raw basic_auth_kvs_arn)"
   ETAG="$(aws cloudfront-keyvaluestore describe-key-value-store --kvs-arn "$KVS_ARN" --query ETag --output text)"
   aws cloudfront-keyvaluestore put-key --kvs-arn "$KVS_ARN" --if-match "$ETAG" --key basic-auth \
     --value "$(printf '%s:%s' "$BASIC_USER" "$BASIC_PASSWORD" | base64)" --query ItemCount
   sleep 10
   curl -s -o /dev/null -w '%{http_code}\n' -u "$BASIC_USER:$BASIC_PASSWORD" "https://$(terraform output -raw cloudfront_domain)/"
   unset BASIC_PASSWORD
   ```

   3 行目の `sed` は、貼り付けたときにターミナルが前後に付ける制御文字（bracketed paste）を取り除く。これが値に入ると認証が通らない。値を変えるときも同じ手順でよい（`put-key` は上書きする）。

4. Instagram と Anthropic の値を、ローカルの `.env` から SSM に入れる。入力はいらない（`.env` から自動で読む）。値は画面に出さず、終わると `IG_USER_ID: 入れた` のように 3 行出る（`.env` の値は引用符なしで書いてある前提）

   ```bash
   for name in IG_USER_ID IG_ACCESS_TOKEN ANTHROPIC_API_KEY; do
     value="$(grep -E "^${name}=" ../../.env | tail -n 1 | cut -d= -f2-)"
     aws ssm put-parameter --name "/insta-curator/${name}" --type SecureString --overwrite --value "$value" > /dev/null \
       && echo "${name}: 入れた"
   done
   unset value
   ```

   トークンは貼り付けて入れない（貼り付けたときの制御文字が値に入るため）。

5. 認証なしでは 401 になることを確かめる

   ```bash
   curl -s -o /dev/null -w '%{http_code}\n' "https://$(terraform output -raw cloudfront_domain)/"
   ```

   → `401`

## 2 回目以降

```bash
terraform init -backend-config=backend.hcl
terraform plan
```

- 常設のリソースを変えるのは、手元からの `apply` だけ。Actions のロールには、常設のリソースを読む権限と、デプロイで中身（イメージ、フロントのファイル、キャッシュ）を書き込む権限しかない。
- Instagram の長期トークンを更新するときは、手順 4 の `put-parameter` で `IG_ACCESS_TOKEN` だけを上書きする。次に起動したタスクから新しい値を使う。
- `MYSQL_PASSWORD` を変えたいときは、`secrets.tf` の `mysql_password_version` を上げて `apply` する（Aurora と SSM の両方に新しい値が入る）。
- 最初の `apply` が途中で失敗し、Aurora と `MYSQL_PASSWORD` のどちらかだけが作られたときも、`mysql_password_version` を上げて `apply` し直す。ランダムな値は `apply` のたびに作り直されるので、両方に同じ値を入れ直すため。
- 起動・停止のワークフロー（ステップ 6）でこのモジュールを `apply` するときは、`budget_email` を Secrets から `TF_VAR_budget_email` で渡す。

## デプロイ

`main` に入ると、`.github/workflows/deploy.yml` がバックエンドのイメージを ECR に push し（タグは `latest` とコミットの SHA）、フロントのビルドを S3 に置いて CloudFront のキャッシュを消す。ログには結果だけを出し、バケット名やアカウント ID は出さない。

### 最初の一度だけ

1. Actions のロールに、デプロイの権限（`deploy`）を足す。`infra/bootstrap` で `apply` する。作られるのは IAM のロールポリシー 1 つだけ（`Plan: 1 to add, 0 to change, 0 to destroy`）

   ```bash
   cd ../bootstrap
   terraform init -backend-config=backend.hcl
   ```

   ```bash
   terraform apply
   ```

2. ワークフローが使う値を、GitHub の Secrets に入れる。入力はいらない。`infra/app` で実行し、それぞれ `✓ Set Actions secret ...` と出れば入っている

   ```bash
   cd ../app
   gh secret set FRONTEND_BUCKET --body "$(terraform output -raw frontend_bucket)"
   ```

   ```bash
   gh secret set CLOUDFRONT_DISTRIBUTION_ID --body "$(terraform output -raw cloudfront_distribution_id)"
   ```

3. `develop` を `main` にマージする。ワークフローの結果は、Actions のタブか次のコマンドで見る（どちらのジョブも ✓ になれば成功）

   ```bash
   gh run watch "$(gh run list --workflow deploy.yml --limit 1 --json databaseId --jq '.[0].databaseId')"
   ```

4. 反映されたことを確かめる
   - ブラウザーで `https://<cloudfront_domain>/` を開き、Basic 認証のあとに画面が出ること（API はまだ無いので、データの読み込みはエラーになる）。ドメインは `terraform output -raw cloudfront_domain` で分かる
   - ECR にイメージがあること。`latest` とコミットの SHA の 2 つのタグが出る

     ```bash
     aws ecr describe-images --repository-name insta-curator-backend --query 'imageDetails[].imageTags' --output text
     ```

### やり直すとき

`main` のコードのまま、もう一度デプロイする。

```bash
gh workflow run deploy.yml --ref main
```

## 注意

- **Aurora と保存画像のバケットは消せない設定**（`deletion_protection` と `prevent_destroy`）。AWS のデータだけを正とするため。消すときは、その設定を外してから。Aurora を消すと、最後のスナップショット（`insta-curator-final`）が残る。
- **Aurora のバージョンはコードで上げる**。インスタンスの自動のマイナーバージョンアップは切ってある（自動で上がると `engine_version` とずれて、plan に差分が出るため）。
- **Basic 認証の値を入れる前は、だれも通らない**（401）。キーが無いときは通さない作りにしてある。
- **予算はクレジットを引く前の額で見る**。無料プランのクレジットで費用が相殺されても、止め忘れに気づけるようにするため。
- `terraform output` の値（CloudFront のドメイン、バケット名、アカウント ID を含む ARN）は、public のリポジトリの Issue や PR、Actions のログに貼らない。

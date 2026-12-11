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

値を入れるコマンドは、zsh と bash のどちらでも動くように書いてある（zsh の `read` には `-p` が無い）。ID やパスワードは、コマンドの行に直接書かない（シェルの履歴に残る）。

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

3. Basic 認証の ID とパスワードを KeyValueStore に入れる。パスワードは長いランダムな文字列にする（たとえば `openssl rand -hex 24`）。Safari に覚えさせるので、手で打つことはない

   ```bash
   KVS_ARN="$(terraform output -raw basic_auth_kvs_arn)"
   ETAG="$(aws cloudfront-keyvaluestore describe-key-value-store --kvs-arn "$KVS_ARN" --query ETag --output text)"
   printf 'ID: '; read -r BASIC_USER
   printf 'Password: '; stty -echo; read -r BASIC_PASSWORD; stty echo; echo
   aws cloudfront-keyvaluestore put-key --kvs-arn "$KVS_ARN" --if-match "$ETAG" --key basic-auth \
     --value "$(printf '%s:%s' "$BASIC_USER" "$BASIC_PASSWORD" | base64)" --query ItemCount
   unset BASIC_PASSWORD
   ```

   値を変えるときも同じ手順でよい（`put-key` は上書きする）。反映には数秒かかる。

4. Instagram と Anthropic の値を SSM に入れる（`.env` と同じ値）

   ```bash
   for name in IG_USER_ID IG_ACCESS_TOKEN ANTHROPIC_API_KEY; do
     printf '%s: ' "$name"; stty -echo; read -r value; stty echo; echo
     aws ssm put-parameter --name "/insta-curator/${name}" --type SecureString --overwrite --value "$value" --query Version
   done
   unset value
   ```

5. Basic 認証が効いていることを確かめる。フロントのバケットはまだ空なので、認証が通ると 403 になる（フロントはステップ 4 のデプロイで置く）

   ```bash
   curl -s -o /dev/null -w '%{http_code}\n' "https://$(terraform output -raw cloudfront_domain)/"
   ```

   → `401`

   ```bash
   curl -s -o /dev/null -w '%{http_code}\n' -u "$BASIC_USER" "https://$(terraform output -raw cloudfront_domain)/"
   ```

   → パスワードを聞かれ、`403`

## 2 回目以降

```bash
terraform init -backend-config=backend.hcl
terraform plan
```

- 常設のリソースを変えるのは、手元からの `apply` だけ。Actions のロールには、常設のリソースを読む権限しかない。
- Instagram の長期トークンを更新するときは、手順 4 の `put-parameter` で `IG_ACCESS_TOKEN` だけを上書きする。次に起動したタスクから新しい値を使う。
- `MYSQL_PASSWORD` を変えたいときは、`secrets.tf` の `mysql_password_version` を上げて `apply` する（Aurora と SSM の両方に新しい値が入る）。
- 最初の `apply` が途中で失敗し、Aurora と `MYSQL_PASSWORD` のどちらかだけが作られたときも、`mysql_password_version` を上げて `apply` し直す。ランダムな値は `apply` のたびに作り直されるので、両方に同じ値を入れ直すため。
- 起動・停止のワークフロー（ステップ 6）でこのモジュールを `apply` するときは、`budget_email` を Secrets から `TF_VAR_budget_email` で渡す。

## 注意

- **Aurora と保存画像のバケットは消せない設定**（`deletion_protection` と `prevent_destroy`）。AWS のデータだけを正とするため。消すときは、その設定を外してから。Aurora を消すと、最後のスナップショット（`insta-curator-final`）が残る。
- **Aurora のバージョンはコードで上げる**。インスタンスの自動のマイナーバージョンアップは切ってある（自動で上がると `engine_version` とずれて、plan に差分が出るため）。
- **Basic 認証の値を入れる前は、だれも通らない**（401）。キーが無いときは通さない作りにしてある。
- **予算はクレジットを引く前の額で見る**。無料プランのクレジットで費用が相殺されても、止め忘れに気づけるようにするため。
- `terraform output` の値（CloudFront のドメイン、バケット名、アカウント ID を含む ARN）は、public のリポジトリの Issue や PR、Actions のログに貼らない。

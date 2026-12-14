# infra/bootstrap

Terraform の準備のために、一度だけ手で `apply` するルートモジュール。作るものは次のとおり。

| リソース | 用途 |
|---|---|
| S3 バケット（`insta-curator-tfstate-<ランダム>`） | Terraform の state。バージョニング、暗号化、公開ブロック、HTTPS のみ。ロックは S3 のネイティブのロック（`use_lockfile`） |
| IAM の OIDC プロバイダー（`token.actions.githubusercontent.com`） | GitHub Actions からアクセスキーなしで AWS に入る |
| IAM ロール（`insta-curator-github-actions`） | `main` ブランチの Actions だけが引き受けられる。権限は state の `app/` の読み書き、`infra/app` の常設のリソースの読み取り（`read-app-resources`。自動停止で ALB のリクエストの数を読む `cloudwatch:GetMetricStatistics` も含む）、デプロイでの中身の書き込み（`deploy`：ECR へのイメージの push、フロントのバケットのオブジェクト、CloudFront のキャッシュの消去、起動中の ECS のサービスの入れ替え）、起動・停止（`toggle-app`：使うときだけのリソースを作って消す、ディストリビューションの更新、`migrate` の単発タスク）。常設のリソースの設定は、ディストリビューションの更新のほかは変えられない |

ステップ 3 以降のリソース（VPC、CloudFront、Aurora など）は、別のルートモジュール（[infra/app](../app/README.md)）に置く。state のキーは `app/terraform.tfstate` にする。このモジュールの state（`bootstrap/terraform.tfstate`）は、Actions のロールからは読めない。

## 前提

- Terraform 1.10 以降（`use_lockfile` のため）
- AWS CLI 2.32.0 以降と、AWS にサインインした認証情報。たとえば `aws login` を使う（[AWS CLI のドキュメント](https://docs.aws.amazon.com/cli/latest/userguide/cli-configure-sign-in.html)）。IAM ユーザーで入るときは、そのユーザーに `SignInLocalDevelopmentAccess` が要る
- リージョンは `ap-northeast-1`

名前付きのプロファイル（たとえば `aws login --profile insta-curator`）でサインインしたときは、Terraform にもそのプロファイルを渡す。渡さないと「No valid credential sources found」で止まる。

```bash
export AWS_PROFILE=insta-curator
```

```bash
aws sts get-caller-identity
```

## 最初の apply（一度だけ）

state のバケットはまだ無いので、最初はローカルの state で `apply` し、そのあとバケットに移す。

1. 一時的にローカルの backend を使う（`*_override.tf` は gitignore してある）

   ```bash
   cd infra/bootstrap
   printf 'terraform {\n  backend "local" {}\n}\n' > backend_override.tf
   terraform init
   ```

2. 作るものを確かめて、`apply` する

   ```bash
   terraform plan
   ```

   ```bash
   terraform apply
   ```

3. state をバケットに移す

   ```bash
   printf 'bucket = "%s"\n' "$(terraform output -raw state_bucket)" > backend.hcl
   rm backend_override.tf
   terraform init -migrate-state -backend-config=backend.hcl
   ```

   移せたら、手元の `terraform.tfstate` と `terraform.tfstate.backup` は消してよい（`terraform state list` がバケットの state を読めることを確かめてから）。

4. Actions のために、GitHub の Secrets に値を入れる（アカウント ID やバケット名を含むので、ワークフローのファイルには書かない）

   ```bash
   gh secret set AWS_ROLE_ARN --body "$(terraform output -raw github_actions_role_arn)"
   ```

   ```bash
   gh secret set TF_STATE_BUCKET --body "$(terraform output -raw state_bucket)"
   ```

## 2 回目以降

`backend.hcl` がある手元では、ふつうに使える。

```bash
terraform init -backend-config=backend.hcl
terraform plan
```

Actions のロールに権限を足すとき（ステップ 3〜6）は、`github_oidc.tf` を直して、ここで `apply` する。

`github_oidc.tf` を変える PR は、`main` にマージしたらすぐ、ここで `apply` する。たとえば自動停止（[#54](https://github.com/KentaOsabe-Personal/insta-curator/issues/54)）で足した `cloudwatch:GetMetricStatistics`（`read-app-resources`）が無いと、起動して 60 分たったあとの自動停止の確認（`.github/workflows/auto-stop.yml`）が失敗し、30 分ごとに失敗のメールが来る（止めている間と、起動して 60 分たつまでは、CloudWatch を読む前に終わるので失敗しない）。この権限を足す `apply` では、`Plan: 0 to add, 1 to change, 0 to destroy` と出る。

```bash
terraform apply
```

## 注意

- **OIDC の `sub` の形式**：このリポジトリは 2026-07-15 より後に作ったので、`sub` は owner と repo の ID を含む不変の形式（`repo:KentaOsabe-Personal@277162837/insta-curator@1459782959:ref:refs/heads/main`）になる。名前だけの形式（`repo:KentaOsabe-Personal/insta-curator:ref:...`）では合わない。今の形式は `gh api repos/KentaOsabe-Personal/insta-curator/actions/oidc/customization/sub` の `sub_claim_prefix` で確かめられる。
- **ワークフローで `environment:` を使わない**：使うと `sub` が `repo:...:environment:<name>` に変わり、信頼ポリシーに合わなくなる。
- **アカウントに GitHub の OIDC プロバイダーがすでにあるとき**：1 つのアカウントに同じ URL のプロバイダーは 1 つしか作れないので、`apply` が失敗する。そのときは `import` ブロックで取り込む。
- **state のバケットは消せない設定**（`prevent_destroy`）。消したいときは、その行を外してから。

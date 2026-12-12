# infra/app

AWS で使うときだけ動かすためのルートモジュール（[計画](../../docs/plan/aws-on-demand.md)）。state のキーは `app/terraform.tfstate`（バケットは `infra/bootstrap` で作ったもの）。

常設のリソースと、使うときだけのリソース（ALB、ECS サービス、CloudFront の `/api/*`）を 1 つのルートモジュールに置き、変数 `enabled` で使うときだけのリソースを作る・消す。

- 起動：`terraform apply -var enabled=true`
- 停止：`terraform apply -var enabled=false`（常設のリソースは残る。`destroy` は使わない）

`enabled` には既定の値が無い。常設のリソースを変えるだけの `plan` と `apply` でも、毎回 `-var enabled=true` か `-var enabled=false` を付ける（付けないと聞かれる）。起動中に `false` で `apply` すると止まる。

| ファイル | リソース |
|---|---|
| `vpc.tf` | VPC（2 AZ）、パブリックサブネットと DB 用のプライベートサブネット、S3 のゲートウェイエンドポイント、ECS のタスクと Aurora のセキュリティグループ。NAT Gateway は使わない |
| `s3.tf` | フロントのバケット（CloudFront から OAC で読む）、保存画像のバケット（バージョニングあり、`prevent_destroy`）。どちらも非公開、HTTPS のみ |
| `cloudfront.tf` | ディストリビューション（フロントは常に、`/api/*` は使うときだけ）、Basic 認証の CloudFront Functions と KeyValueStore |
| `functions/basic_auth.js` | Basic 認証の関数。KeyValueStore のキー `basic-auth` と照らし合わせる。キーが無いときはだれも通さない。通したリクエストからは `Authorization` ヘッダーを消す（ALB へは HTTP で送るため） |
| `ecr.tf` | バックエンドのイメージのリポジトリ、タスクのロググループ |
| `aurora.tf` | Aurora MySQL 8.4 Serverless v2（最小 0 ACU、300 秒で自動停止）。`deletion_protection` あり |
| `secrets.tf` | SSM Parameter Store の秘密情報（`/insta-curator/<環境変数の名前>`） |
| `budgets.tf` | 月の予算（既定 $13 ≒ 2,000 円）。実際の額が 80%、見込みが 100% を超えたらメールで知らせる |
| `ecs.tf` | ECS のクラスター、タスク定義（ARM、0.5 vCPU / 1GB、イメージは `latest`）、タスクの実行ロールとタスクロール、ALB のセキュリティグループ。どれも常設（置いておくだけなら無料） |
| `on_demand.tf` | 使うときだけ：ALB（HTTP、CloudFront の秘密のヘッダーが無ければ 403）、ターゲットグループ、ECS サービス（タスク 1 つ） |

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
   terraform plan -var enabled=false
   ```

   ```bash
   terraform apply -var enabled=false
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
```

```bash
terraform plan -var enabled=false
```

起動中なら `-var enabled=true` にする（`false` のまま `apply` すると止まる）。

- 常設のリソースを変えるのは、手元からの `apply` だけ。Actions のロールには、常設のリソースを読む権限と、デプロイで中身（イメージ、フロントのファイル、キャッシュ）を書き込む権限しかない。
- **手元から `apply` するのは、`main` に入ったコードだけにする**。起動・停止のワークフローは `main` のコードで `plan` し、常設のリソースに差分があると止まる（下の「起動と停止（Actions から）」）。`main` を変えたのに手元で `apply` していないときも、同じく止まる。
- Instagram の長期トークンを更新するときは、手順 4 の `put-parameter` で `IG_ACCESS_TOKEN` だけを上書きする。次に起動したタスクから新しい値を使う。
- `MYSQL_PASSWORD` を変えたいときは、`secrets.tf` の `mysql_password_version` を上げて `apply` する（Aurora と SSM の両方に新しい値が入る）。
- 最初の `apply` が途中で失敗し、Aurora と `MYSQL_PASSWORD` のどちらかだけが作られたときも、`mysql_password_version` を上げて `apply` し直す。ランダムな値は `apply` のたびに作り直されるので、両方に同じ値を入れ直すため。

## 起動と停止（Actions から）

`.github/workflows/toggle-app.yml` を `workflow_dispatch` で動かす。入力は `enabled`（`true` で起動、`false` で停止）。iOS のショートカットも、このワークフローを GitHub の API で呼ぶ（下の「起動と停止（iOS から）」）。

ワークフローがすること：

1. `terraform plan` を実行し、変わるものを確かめる。変わってよいのは、使うときだけのリソース（ALB、ターゲットグループ、リスナー、リスナールール、ECS サービス、秘密のヘッダーの値）と、ディストリビューションの更新（`/api/*` の付け外し）だけ。ほかに差分があれば、`apply` せずに止まり、差分のあるリソースのアドレスを出す
2. 起動のときだけ、ECS の単発タスクで `migrate` を実行する。失敗したら起動しない
3. 1 の `plan` をそのまま `apply` する

ログには結果の 1 行だけを出す（`plan` と `apply` の出力は捨てる）。失敗したときは、失敗したリソースのアドレスと、足りない権限の名前（`not authorized to perform` の部分）だけを出す（`.github/scripts/terraform-failure-hint.sh`）。

### 最初の一度だけ

1. Actions のロールに、`migrate` の単発タスクを動かす権限（`toggle-app` の `ecs:RunTask`）を足す。`infra/bootstrap` で `apply` する。確かめを求められたら `yes` を打つ。`Plan: 0 to add, 1 to change, 0 to destroy` と出る

   ```bash
   cd ../bootstrap
   terraform init -backend-config=backend.hcl
   ```

   ```bash
   terraform apply
   ```

   ```bash
   cd ../app
   ```

2. 予算の通知先のメールアドレスを、GitHub の Secrets に入れる。`terraform.tfvars` から読むので、入力はいらない。`✓ Set Actions secret BUDGET_EMAIL ...` と出れば入っている（`terraform.tfvars` の値は `budget_email = "..."` の形で書いてある前提）

   ```bash
   gh secret set BUDGET_EMAIL --body "$(sed -n 's/^budget_email *= *"\(.*\)"/\1/p' terraform.tfvars)"
   ```

3. 手元の `plan` に、常設のリソースの差分が無いことを確かめる。止めているなら `No changes.` と出る

   ```bash
   terraform plan -var enabled=false
   ```

   PR を `main` にマージすると、ワークフローを動かせるようになる（ワークフローは `main` にあるものしか動かせず、ロールも `main` からしか引き受けられない）。

### 起動

入力はいらない。何も出なければ始まっている。

```bash
gh workflow run toggle-app.yml --ref main -f enabled=true
```

数秒おいてから、終わるのを待つ（15〜20 分）。最後に `✓ Run 起動 (...) completed with 'success'` と出れば使える

```bash
gh run watch "$(gh run list --workflow toggle-app.yml --limit 1 --json databaseId --jq '.[0].databaseId')" --exit-status
```

使えることは、下の「起動と停止（PC から）」の「確かめる」と同じやり方で確かめる。

### 停止

```bash
gh workflow run toggle-app.yml --ref main -f enabled=false
```

待ち方は起動と同じ（5〜10 分）。止まったことは、下の「停止」のコマンドで確かめる。

### 失敗したとき

- **`常設のリソースに差分がある`**：出たアドレスのリソースを、`main` のコードで手元から `apply` する（`-var enabled` は今の状態に合わせる）。そのあと、ワークフローをやり直す。**停止もこれで止まる**ので、外出先からは止められず、Mac に戻るまで 1 日 約 $3.8 かかり続ける。`infra/` を変える PR を `main` にマージしたら、すぐ手元で `apply` する。
- **`足りない権限`**：出た権限を `infra/bootstrap/github_oidc.tf` に足して、`infra/bootstrap` で `apply` する。
- **`state がロックされている`**：手元やほかの実行の `apply` が終わるのを待つ。終わっているのに残っているとき（実行を途中で止めたときなど）は、手元で `terraform plan -var enabled=false` を実行すると、エラーにロックの ID（`ID:` の行）が出る。その ID で外す

  ```bash
  terraform force-unlock <ロックの ID>
  ```

- **`migrate が失敗した`**：ログを見る

  ```bash
  aws logs tail /ecs/insta-curator-backend --since 30m
  ```

- **`terraform apply が失敗した`**：作りかけのリソースが残っていることがある。もう一度同じ `enabled` で動かすか、手元で `apply` する。

## 起動と停止（iOS から）

iPhone の「ショートカット」アプリから、GitHub の API で `toggle-app.yml` を動かす。ショートカットは 1 つだけにして、メニューで「起動」「停止」「状態」を選ぶ。GitHub のトークンを 1 か所に置くだけで済み、更新するときに書き換えるのも 1 か所になる。

| メニュー | 呼ぶ API | すること |
|---|---|---|
| 起動 | `POST /repos/KentaOsabe-Personal/insta-curator/actions/workflows/toggle-app.yml/dispatches` | `{"ref": "main", "inputs": {"enabled": "true"}}` を送る |
| 停止 | 同上 | `{"ref": "main", "inputs": {"enabled": "false"}}` を送る |
| 状態 | `GET /repos/KentaOsabe-Personal/insta-curator/actions/workflows/toggle-app.yml/runs?per_page=1` | 最後の実行の名前（起動か停止）と、進み具合を表示する |

`enabled` は、PC からの `gh workflow run -f enabled=true` と同じく文字列で送る。

### 前提

**先に PC から、起動と停止を 1 回ずつ通しておく**（上の「起動と停止（Actions から）」）。ワークフローがまだ一度も動いていないと、ショートカットで失敗したときに、ショートカットとワークフローのどちらが悪いのか分からない。

### トークンを作る（最初の一度だけ）

このリポジトリの Actions だけを動かせる fine-grained token を作る。PC のブラウザで行う。

1. GitHub の右上のアイコン →「Settings」→ 左の下の「Developer settings」→「Personal access tokens」→「Fine-grained tokens」→「Generate new token」
2. 次のように入れて、「Generate token」を押す

   | 項目 | 値 |
   |---|---|
   | Token name | `insta-curator-ios` |
   | Expiration | 90 days |
   | Resource owner | `KentaOsabe-Personal` |
   | Repository access | Only select repositories →「`insta-curator`」だけ |
   | Permissions | Repository permissions の「Actions」を「Read and write」（「Metadata」の Read-only は自動で付く）。ほかは付けない |

3. 出たトークン（`github_pat_` で始まる）をコピーする。この画面を離れると二度と見られないので、次の「ショートカットを作る」で使うまで閉じない

「Actions」の「Read and write」で、ワークフローを動かす（`dispatches`）ことと、実行の一覧を読む（`runs`）ことができる。同じトークンで `deploy.yml` も動かせるが、`main` をデプロイし直すだけなので害は無い。

### ショートカットを作る（最初の一度だけ）

iPhone の「ショートカット」アプリで、右上の「＋」から新しいショートカットを作り、名前を `insta-curator` にする。アクションを上から順に足す（括弧の中は英語の表示）。

1. **テキスト**（Text）：トークンを貼る
2. **変数を設定**（Set Variable）：変数名を `トークン`、入力を 1 の「テキスト」にする
3. **メニューから選択**（Choose from Menu）：項目を「起動」「停止」「状態」の 3 つにする
4. 「起動」の中に、**URL の内容を取得**（Get Contents of URL）を足す
   - URL：`https://api.github.com/repos/KentaOsabe-Personal/insta-curator/actions/workflows/toggle-app.yml/dispatches`
   - 「表示を増やす」を押して、方法（Method）を `POST` にする
   - ヘッダ（Headers）を 3 つ足す

     | キー | 値 |
     |---|---|
     | `Accept` | `application/vnd.github+json` |
     | `Authorization` | `Bearer ` のあとに変数 `トークン`（`Bearer` と変数の間に半角スペースを 1 つ） |
     | `X-GitHub-Api-Version` | `2022-11-28` |

   - 本文を要求（Request Body）を JSON にし、フィールドを 2 つ足す
     - `ref`：テキスト、`main`
     - `inputs`：辞書。中に `enabled`：テキスト、`true`
5. 「起動」の中の 4 の下に、**結果を表示**（Show Result）を足す。中身は `起動を頼んだ。` のあとに 4 の「URL の内容」
6. 「停止」の中に、4 と 5 と同じものを作る。違うのは `enabled` を `false` にすることと、5 の文を `停止を頼んだ。` にすることだけ（4 と 5 を長押しして「複製」し、「停止」の中へドラッグすると早い）
7. 「状態」の中に、**URL の内容を取得** を足す
   - URL：`https://api.github.com/repos/KentaOsabe-Personal/insta-curator/actions/workflows/toggle-app.yml/runs?per_page=1`
   - 方法は `GET` のまま。ヘッダは 4 と同じ 3 つ
8. 7 の下に、**辞書の値を取得**（Get Dictionary Value）：キー `workflow_runs`
9. **リストから項目を取得**（Get Item from List）：「最初の項目」
10. **変数を設定**：変数名を `実行`、入力を 9 の「項目」にする
11. **辞書の値を取得** を 3 つ足す。どれも入力（「辞書」の部分）を変数 `実行` にし、キーを `display_title`、`status`、`conclusion` にする
12. **結果を表示**：中身を `[display_title] [status] [conclusion]`（11 の 3 つの「辞書の値」を半角スペースで並べる）

保存したら、ホーム画面に置くと 1 タップで開ける（ショートカットを長押し →「共有」→「ホーム画面に追加」）。Siri に「insta-curator」と言っても動く。

**このショートカットは人に共有しない**。トークンがショートカットの中に入っているので、一緒に渡ってしまう（iCloud でほかの自分の端末には同期される）。

### 使う

起動：ショートカットを開いて「起動」を選ぶ。`起動を頼んだ。` のあとに何も無いか、`workflow_run_id` などが出れば受け付けられた。`message` が出たら失敗（下の「失敗したとき」）。

起動には 15〜20 分かかる。ときどき「状態」を選んで、進み具合を見る。

| 「状態」の表示 | 意味 |
|---|---|
| `起動 queued` か `起動 in_progress` | 起動の途中 |
| `起動 completed success` | 使える。Safari で開く |
| `起動 completed failure` | 失敗した。GitHub のアプリか Safari で Actions の実行を開き、ログの 1 行を見る（上の「起動と停止（Actions から）」の「失敗したとき」） |
| `停止 completed success` | 止まっている |

停止：使い終わったら「停止」を選ぶ。5〜10 分で `停止 completed success` になる。止め忘れると 1 日 約 $3.8 かかる。

**最初の一度は、次も確かめる**

- 「停止」のあとの「状態」が、`停止 ...` と出ること。`起動 ...` と出たら、文字列の `false` がワークフローで真になっている。停止はされるが、名前が「起動」になり、`migrate` も実行されてしまうので直す
- Wi-Fi を切って、モバイル回線からでも起動・停止できること

### 失敗したとき（ショートカット）

`URL の内容を取得` の結果に出る `message` で見分ける。

| `message` | 直し方 |
|---|---|
| `Bad credentials` | トークンの貼り間違いか、期限切れ。1 のテキストを確かめる |
| `Not Found` | URL の打ち間違いか、トークンにこのリポジトリが入っていない |
| `Resource not accessible by personal access token` | トークンの「Actions」が「Read and write」になっていない |
| `Unexpected inputs provided` や `Required input 'enabled' not provided` | 本文の `inputs` の形が違う。`inputs` が辞書で、その中に `enabled` があるかを見る |

「状態」が `Get Item from List` などで止まるときは、まだ一度もワークフローが動いていない（実行の一覧が空）。

### トークンを更新する

期限が近づくと、GitHub からメールが来る。PC のブラウザで「Fine-grained tokens」→ `insta-curator-ios` →「Regenerate token」を押し、新しいトークンをショートカットの 1 のテキストに貼り直す。権限とリポジトリはそのまま引き継がれる。

漏れたかもしれないときは、同じ画面で「Delete」してから作り直す。

## 起動と停止（PC から）

Actions が使えないときは、PC から `apply` する。`infra/app` で実行する。

### 最初の一度だけ

1. Actions のロールに、ステップ 5 の権限を足す。`infra/bootstrap` で `apply` する。確かめを求められたら `yes` を打つ。`Plan: 1 to add, 2 to change, 0 to destroy` と出る（`toggle-app` を足し、`read-app-resources` と `deploy` に足す）

   ```bash
   cd ../bootstrap
   terraform init -backend-config=backend.hcl
   ```

   ```bash
   terraform apply
   ```

   ```bash
   cd ../app
   ```

   ここで足す権限のうち、起動・停止の権限（`toggle-app`）を Actions が使うのはステップ 6 から。デプロイの権限（`deploy` の ECS のサービスの入れ替え）は、次に `main` に入ったときから使う。

2. 起動する（下の「起動」）。最初だけ、常設のもの（ECS のクラスター、タスク定義、IAM のロール、ALB のセキュリティグループ）も一緒に作るので、`Plan: 17 to add, 2 to change, 0 to destroy` になる（2 つの変更は、ディストリビューションと Basic 認証の関数）

3. DB にテーブルを作る（`migrate`）。Aurora はまだ空なので、これをしないと API がエラーになる。どのコマンドも入力はいらない。同じターミナルで順に実行する

   単発のタスクを動かす。何も出なければ始まっている（タスクの ID を `TASK_ARN` に入れる）

   ```bash
   TASK_ARN="$(aws ecs run-task --cluster insta-curator --task-definition insta-curator-backend --launch-type FARGATE --network-configuration "$(terraform output -raw run_task_network_configuration)" --overrides '{"containerOverrides":[{"name":"backend","command":["python","manage.py","migrate","--noinput"]}]}' --query 'tasks[0].taskArn' --output text)"
   ```

   終わるのを待つ（1〜2 分）。終われば何も出ずにプロンプトに戻る

   ```bash
   aws ecs wait tasks-stopped --cluster insta-curator --tasks "$TASK_ARN"
   ```

   結果を見る。`0` が出れば成功

   ```bash
   aws ecs describe-tasks --cluster insta-curator --tasks "$TASK_ARN" --query 'tasks[0].containers[0].exitCode'
   ```

   `0` 以外なら、ログを見る（`aws logs tail /ecs/insta-curator-backend --since 15m`）。Aurora が止まっていると、再開に 15〜30 秒かかる。ステップ 6 からは、起動のワークフローが毎回 `migrate` を実行する。

   ここで作ったデータ（タブ、アカウント、保存）は、データの移行（ステップ 8）でローカルの DB に丸ごと置き換わる。保存画像のバケットに置いた画像は残るので、移行の前に消してよい。

### 起動

確かめを求められたら `yes` を打つ。2 回目からは `Plan: 6 to add, 1 to change, 0 to destroy`（ALB、ターゲットグループ、リスナー、リスナールール、ECS サービス、秘密のヘッダーの値を作り、ディストリビューションに `/api/*` を足す）。

```bash
terraform apply -var enabled=true
```

`Apply complete!` と出れば使える。ECS のタスクが ALB のヘルスチェックに通り、ディストリビューションの更新が行き渡るまで待つので、10〜15 分かかる。

### 確かめる

1. Basic 認証を付けて API を呼ぶ。`Enter host password` と出たら Basic 認証のパスワードを打つ。`200` が出れば成功

   ```bash
   curl -s -o /dev/null -w '%{http_code}\n' -u <ID> "https://$(terraform output -raw cloudfront_domain)/api/status"
   ```

2. 認証なしでは `401` になる

   ```bash
   curl -s -o /dev/null -w '%{http_code}\n' "https://$(terraform output -raw cloudfront_domain)/api/status"
   ```

3. ALB に直接はつながらない。ALB のセキュリティグループは CloudFront からしか受けないので、10 秒待って `000` が出る（入力はいらない）

   ```bash
   ALB_DNS="$(aws elbv2 describe-load-balancers --names insta-curator --query 'LoadBalancers[0].DNSName' --output text)"
   ```

   ```bash
   curl -s -o /dev/null -w '%{http_code}\n' --max-time 10 "http://$ALB_DNS/api/health"
   ```

   CloudFront を通っても、秘密のヘッダーが無ければ ALB が `403` を返す（ほかの人の CloudFront のディストリビューションからの通信を弾くため）。これは手元からは確かめられない。

4. iOS の Safari で `https://<cloudfront_domain>/` を開き、一通り使えることを確かめる
   - モバイル回線で開ける。Safari が ID とパスワードを覚えている
   - アカウントを足して投稿を取得できる。場所の抽出が動く
   - 動画が再生できる（動画の Range のリクエストも認証が通る）
   - 投稿を保存でき、保存した画像が表示される
   - ホーム画面に追加しても使える

### 停止

確かめを求められたら `yes` を打つ。`Plan: 0 to add, 1 to change, 6 to destroy` と出る（常設のものは残る）。ディストリビューションの更新を待つので、5〜10 分かかる。

```bash
terraform apply -var enabled=false
```

止まったことを確かめる。どちらも、何も残っていなければエラー（`LoadBalancerNotFound`）か `INACTIVE` が出る

```bash
aws elbv2 describe-load-balancers --names insta-curator --query 'LoadBalancers[0].State.Code'
```

```bash
aws ecs describe-services --cluster insta-curator --services insta-curator-backend --query 'services[0].status'
```

止め忘れると、1 日で約 $3.8 かかる。気づけるように、AWS Budgets の通知がある（`budgets.tf`）。

## デプロイ

`main` に入ると、`.github/workflows/deploy.yml` がバックエンドのイメージを ECR に push し（タグは `latest` とコミットの SHA）、フロントのビルドを S3 に置いて CloudFront のキャッシュを消す。起動中なら、ECS のサービスのタスクを入れ替えて新しいイメージを使わせる（止めているときは、次に起動したタスクが使う）。ログには結果だけを出し、バケット名やアカウント ID は出さない。

デプロイは ECS のクラスター（`insta-curator`）があることを前提にする。無いと、サービスを探すところで失敗する。クラスターは、上の「起動と停止」の最初の起動で作る。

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

3. PR を `main` にマージする。ワークフローの結果は、Actions のタブか次のコマンドで見る（どちらのジョブも ✓ になれば成功）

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
- **Aurora は TLS の接続しか受けない**（`require_secure_transport` が ON）。バックエンドの本番用イメージは、RDS の CA の証明書で Aurora の証明書を確かめてつなぐ（`backend/Dockerfile` の `MYSQL_SSL_CA`）。ログに `Connections using insecure transport are prohibited` と出たら、ECR のイメージが古い。
- **Aurora のバージョンはコードで上げる**。インスタンスの自動のマイナーバージョンアップは切ってある（自動で上がると `engine_version` とずれて、plan に差分が出るため）。
- **Basic 認証の値を入れる前は、だれも通らない**（401）。キーが無いときは通さない作りにしてある。
- **予算はクレジットを引く前の額で見る**。無料プランのクレジットで費用が相殺されても、止め忘れに気づけるようにするため。
- `terraform output` の値（CloudFront のドメイン、バケット名、アカウント ID を含む ARN）は、public のリポジトリの Issue や PR、Actions のログに貼らない。

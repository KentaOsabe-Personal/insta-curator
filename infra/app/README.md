# infra/app

AWS で使うときだけ動かすためのルートモジュール（理由は [ADR 0003](../../docs/adr/0003-create-alb-and-ecs-only-while-in-use.md)）。state のキーは `app/terraform.tfstate`（バケットは `infra/bootstrap` で作ったもの）。

常設のリソースと、使うときだけのリソース（ALB、ECS サービス、CloudFront の `/api/*`）を 1 つのルートモジュールに置き、変数 `enabled` で使うときだけのリソースを作る・消す。

- 起動：`terraform apply -var enabled=true`
- 停止：`terraform apply -var enabled=false`（常設のリソースは残る。`destroy` は使わない）

`enabled` には既定の値が無い。常設のリソースを変えるだけの `plan` と `apply` でも、毎回 `-var enabled=true` か `-var enabled=false` を付ける（付けないと聞かれる）。起動中に `false` で `apply` すると止まる。

| ファイル | リソース |
|---|---|
| `vpc.tf` | VPC（2 AZ）、パブリックサブネットと DB 用のプライベートサブネット、S3 のゲートウェイエンドポイント、ECS のタスクと Aurora のセキュリティグループ。NAT Gateway は使わない |
| `s3.tf` | フロントのバケット（CloudFront から OAC で読む）、保存画像のバケット（バージョニングあり、`prevent_destroy`）。どちらも非公開、HTTPS のみ |
| `cloudfront.tf` | ディストリビューション（フロントは常に、`/api/*` は使うときだけ）、Basic 認証の CloudFront Functions と KeyValueStore |
| `functions/basic_auth.js` | Basic 認証の関数。KeyValueStore のキー `basic-auth` と照らし合わせる。キーが無いときはだれも通さない。認証に通って `/` を開くと、1 年有効な署名付きの Cookie（`insta_curator_auth`）を渡し、次からは Cookie だけでも通す。通したリクエストからは `Authorization` ヘッダーとこの Cookie を消す（ALB へは HTTP で送るため）。サイトのアイコン（`/favicon.ico` と `/apple-touch-icon*.png`）には認証を求めず 404 を返す（Safari が認証なしで取りに来るため） |
| `ecr.tf` | バックエンドのイメージのリポジトリ、タスクのロググループ |
| `aurora.tf` | Aurora MySQL 8.4 Serverless v2（最小 0 ACU、900 秒で自動停止）。`deletion_protection` あり |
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

- AWS アカウントが有料プランであること。無料プランでは Aurora MySQL を作れない（`FreeTierRestrictionError`。2026-12-11 に確認）。無料プランの Aurora は、express configuration で作る Aurora PostgreSQL だけ（[Amazon Aurora on the AWS Free Tier](https://docs.aws.amazon.com/AmazonRDS/latest/AuroraUserGuide/aurora-free-tier.html)）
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

3. Basic 認証の ID とパスワードを KeyValueStore に入れる。ID とパスワードは自分で決める（パスワードは長めにする）。`Password:` と出たら打つか貼り付けて Enter。最後に `curl` で認証が通ることを確かめる（通ると、Cookie を渡して開き直させるので `302` になる。通らなければ `401`）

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

   3 行目の `sed` は、貼り付けたときにターミナルが前後に付ける制御文字（bracketed paste）を取り除く。これが値に入ると認証が通らない。値を変えるときも同じ手順でよい（`put-key` は上書きする）。値を変えると、渡したログインの Cookie もすべて無効になるので、iPhone では下の「iPhone のホーム画面にアプリとして置く」をやり直す。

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

`.github/workflows/toggle-app.yml` を `workflow_dispatch` で動かす。入力は `enabled`（`true` で起動、`false` で停止）と `auto_stop`（既定は `false`。自動停止の確認が `true` で呼ぶ。下の「自動停止」）。iOS のショートカットも、このワークフローを GitHub の API で呼ぶ（下の「起動と停止（iOS から）」）。

ワークフローがすること：

1. `terraform plan` を実行し、変わるものを確かめる。変わってよいのは、使うときだけのリソース（ALB、ターゲットグループ、リスナー、リスナールール、ECS サービス、秘密のヘッダーの値）と、ディストリビューションの更新（`/api/*` の付け外し）だけ。ほかに差分があれば、`apply` せずに止まり、差分のあるリソースのアドレスを出す
2. 起動のときだけ、ECS の単発タスクで `migrate` を実行する。失敗したら起動しない
3. 1 の `plan` をそのまま `apply` する

自動停止（`auto_stop=true`）のときは、1 の前に、順番が来てからもう一度「使っていないか」を判断する。使っていれば、`plan` をせず、止めずに終わる（下の「自動停止」）。`auto_stop=true` で `enabled=true` を渡すと断る。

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

### 自動停止

起動しているのに 60 分使っていないときは、自動で止まる（[#54](https://github.com/KentaOsabe-Personal/insta-curator/issues/54)）。止め忘れへの最低限の守りで、ふだんは今までどおり自分で止める。

- `.github/workflows/auto-stop.yml` が、毎時 10 分と 40 分に「使っていないか」を判断する（`.github/scripts/auto-stop-check.sh`）。使っていないときだけ、`toggle-app.yml` を `enabled=false`、`auto_stop=true` で呼ぶ。止める手順は手動の停止と同じ
- 「使っていない」は、ALB の `RequestCount`（ヘルスチェックは含まない）の直近 60 分の合計が 0 のとき。ECS サービスを作ってから 60 分たっていなければ、0 でも止めない
- ALB か ECS サービスが無ければ「止めている」として、CloudWatch も読まずにすぐ終わる
- `toggle-app.yml` の実行の名前は「自動停止」になる。順番が来てからもう一度判断するので、確認のあとに手動で起動していても止めない。そのときの「自動停止」は、止めていなくても緑のチェックが付く（実行を開いて、ログの 1 行を見る）
- 「自動停止」の実行が失敗したとき（`常設のリソースに差分がある` など）は、次の確認が `前の自動停止で止まらなかった` で失敗し、GitHub から失敗のメールが来る。上の「失敗したとき」で直す
- 確認の実行は `auto-stop.yml` の一覧に出る。`toggle-app.yml` の一覧（ショートカットの「状態」）には、止めるときの「自動停止」だけが出る
- ログには判断の結果の 1 行（`止めている（ALB が無い）`、`起動して 60 分たっていない（N 分）ので止めない`、`直近 60 分に N 件のリクエストがあるので止めない`、`60 分使っていないので止める`）だけを出す
- Actions のロールに CloudWatch のメトリクスを読む権限（`cloudwatch:GetMetricStatistics`）が要る。無いと、起動して 60 分たったあとの確認が失敗する（[infra/bootstrap/README.md](../bootstrap/README.md) の「2 回目以降」）

手で試すときは、確認のワークフローを動かす。判断の条件は 30 分ごとのときと同じ。入力はいらない。何も出なければ始まっている

```bash
gh workflow run auto-stop.yml --ref main
```

1 分ほどおいてから（終わる前だとログを読めない）、判断の結果の 1 行を見る。`Check usage` のステップの最後の行に、上の 1 行が出る

```bash
gh run view "$(gh run list --workflow auto-stop.yml --limit 1 --json databaseId --jq '.[0].databaseId')" --log | grep 'Check usage'
```

`60 分使っていないので止める` と出たら、`toggle-app.yml` の一覧の一番上に「自動停止」が出る。待ち方は「停止」と同じ。

長い時間ずっと動かしておきたい日は、確認のワークフローを無効にする（GitHub の Actions の画面からでもよい）。終わったら有効に戻す。何も出なければ変わっている

```bash
gh workflow disable auto-stop.yml
```

```bash
gh workflow enable auto-stop.yml
```

GitHub は、リポジトリに 60 日間動きがないと、`schedule` のワークフローを自動で無効にする。無効になると自動では止まらないので、Actions の画面か `gh workflow enable auto-stop.yml` で有効に戻す。

## 起動と停止（iOS から）

iPhone の「ショートカット」アプリから、GitHub の API で `toggle-app.yml` を動かす。ショートカットは `insta-curator` の 1 つだけにして、メニューで「起動」「停止」「状態」を選ぶ。GitHub のトークンはショートカットの 1 か所にだけ置くので、更新するときも 1 か所を書き換えれば済む。

| メニュー | すること |
|---|---|
| 起動 | `POST /repos/KentaOsabe-Personal/insta-curator/actions/workflows/toggle-app.yml/dispatches` に `{"ref": "main", "inputs": {"enabled": "true"}}` を送る |
| 停止 | 同じ API に `{"ref": "main", "inputs": {"enabled": "false"}}` を送る |
| 状態 | Safari で Actions の `toggle-app.yml` の実行の一覧を開く（public のリポジトリなので、サインインしなくても見られる） |

`enabled` は、PC からの `gh workflow run -f enabled=true` と同じく文字列で送る。

ショートカットは、Mac で作ったファイル（`infra/ios/build_shortcut.py`）を取り込んで入れる。アプリで一から組まなくてよい。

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

3. 出たトークン（`github_pat_` で始まる）をコピーする。この画面を離れると二度と見られないので、次の「ショートカットを入れる」で貼るまで閉じない

「Actions」の「Read and write」で、ワークフローを動かせる（`dispatches`）。同じトークンで `deploy.yml` も動かせるが、`main` をデプロイし直すだけなので害は無い。

### ショートカットを入れる（最初の一度だけ）

1. Mac で、ショートカットのファイルを作る。入力はいらない。`作った：.../infra/ios/insta-curator.shortcut` と出れば成功（ファイルは gitignore してある。トークンは入っていない）

   ```bash
   python3 infra/ios/build_shortcut.py
   ```

2. ファイルを iPhone に送る。Finder でファイルを右クリック →「共有」→「AirDrop」→ 自分の iPhone
3. iPhone でショートカットのアプリが開き、「ショートカットを追加」の画面が出る。「ショートカットを設定」→ トークンを貼る欄に、上でコピーしたトークンを貼る →「ショートカットを追加」
4. ショートカットのアプリの一覧に `insta-curator` が出ていれば入っている

AirDrop が使えないときは、Mac で 1 のファイルをダブルクリックして Mac のショートカットのアプリに取り込み、iCloud で iPhone に同期させる（Mac と iPhone の両方で、ショートカットの「iCloud 同期」を有効にしておく）。

ホーム画面に置くと 1 タップで開ける（`insta-curator` を長押し →「共有」→「ホーム画面に追加」）。Siri に「insta-curator」と言っても動く。

**このショートカットは人に共有しない**。トークンがショートカットの中に入っているので、一緒に渡ってしまう（iCloud でほかの自分の端末には同期される）。

### 使う

起動：ショートカットを開いて「起動」を選ぶ。`起動を頼んだ。` のあとに何も無いか、`workflow_run_id` などが出れば受け付けられた。`message` が出たら失敗（下の「失敗したとき（ショートカット）」）。

起動には 15〜20 分かかる。ときどき「状態」を選んで、Safari で進み具合を見る。一番上の実行が「起動」で、緑のチェックが付いていれば使える。黄色の丸は途中、赤のバツは失敗（実行を開いてログの 1 行を見る。上の「起動と停止（Actions から）」の「失敗したとき」）。

停止：使い終わったら「停止」を選ぶ。5〜10 分で、一番上の「停止」に緑のチェックが付く。止め忘れると 1 日 約 $3.8 かかる。

**最初の一度は、次も確かめる**

- 「停止」を選んだあと、実行の一覧の一番上の名前が「停止」になること。「起動」になったら、文字列の `false` がワークフローで真になっている。停止はされるが、`migrate` も実行されてしまうので直す
- Wi-Fi を切って、モバイル回線からでも起動・停止できること

### 失敗したとき（ショートカット）

`起動を頼んだ。` のあとに出る `message` で見分ける。

| `message` | 直し方 |
|---|---|
| `Bad credentials` | トークンの貼り間違いか、期限切れ。下の「トークンを更新する」の手順で貼り直す |
| `Not Found` | トークンにこのリポジトリが入っていない |
| `Resource not accessible by personal access token` | トークンの「Actions」が「Read and write」になっていない |
| `Unexpected inputs provided` や `Required input 'enabled' not provided` | 本文の `inputs` の形が違う。ショートカットを編集して、「URL の内容を取得」の本文の `inputs` が辞書で、その中に `enabled` があるかを見る |

取り込んだショートカットの中身が壊れて見えるとき（アクションが空になっているなど）は、`infra/ios/build_shortcut.py` を直す。

### トークンを更新する

期限が近づくと、GitHub からメールが来る。

1. PC のブラウザで「Fine-grained tokens」→ `insta-curator-ios` →「Regenerate token」を押し、新しいトークンをコピーする。権限とリポジトリはそのまま引き継がれる
2. iPhone のショートカットのアプリで、`insta-curator` の「…」を押して編集を開く。一番上の「テキスト」の中身を消し、新しいトークンを貼る →「完了」

漏れたかもしれないときは、同じ画面で「Delete」してから作り直す。

## 起動と停止（PC から）

Actions が使えないときは、PC から `apply` する。`infra/app` で実行する。

### 最初の一度だけ

1. Actions のロールに、起動・停止に要る権限を足す。`infra/bootstrap` で `apply` する。確かめを求められたら `yes` を打つ。`Plan: 1 to add, 2 to change, 0 to destroy` と出る（`toggle-app` を足し、`read-app-resources` と `deploy` に足す）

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

   ここで足す権限のうち、起動・停止の権限（`toggle-app`）は、Actions からの起動・停止で使う。デプロイの権限（`deploy` の ECS のサービスの入れ替え）は、次に `main` に入ったときから使う。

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

   `0` 以外なら、ログを見る（`aws logs tail /ecs/insta-curator-backend --since 15m`）。Aurora が止まっていると、再開に 15〜30 秒かかる。Actions から起動するときは、ワークフローが毎回 `migrate` を実行する。

   ここで作ったデータ（タブ、アカウント、保存）は、ローカルの DB を移すなら丸ごと置き換わる。保存画像のバケットに置いた画像は残るので、移行の前に消してよい。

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
   - ホーム画面に追加しても使える（下の「iPhone のホーム画面にアプリとして置く」）

### iPhone のホーム画面にアプリとして置く

アプリとして開くと、パスワードマネージャーで Basic 認証に入力できない。iOS 17.2 以降は、追加するときに Safari の Cookie をアプリへコピーするので、先に Safari でログインしておく。

最初の一度と、`functions/basic_auth.js` を変えて `apply` したあとは、先に Mac で Cookie が渡ることを確かめる。`Enter host password` と出たら Basic 認証のパスワードを打つ。`HTTP/2 302` と `set-cookie: insta_curator_auth=…` の 2 行が出れば成功（Cookie の値は表示しない）。`302` だけで `set-cookie` が無いと、ブラウザーでは開き直しを繰り返して画面が出ない

   ```bash
   curl -s -D - -o /dev/null -u <ID> "https://$(terraform output -raw cloudfront_domain)/" | grep -iE '^(HTTP|set-cookie)' | sed 's/auth=.*/auth=…/'
   ```

1. 前に置いたアイコンがあれば、ホーム画面から消す
2. Safari で `https://<cloudfront_domain>/` を開き、ID とパスワードを入れてログインする
3. 「共有」→「ホーム画面に追加」→「Webアプリとして開く」を有効にして追加する
4. 置いたアイコンから開く。ID とパスワードを聞かれずに画面が出れば成功

コピーされるのは追加したときの 1 回だけ。1 年たって Cookie の期限が切れたときと、Basic 認証の値を変えたときは、1 からやり直す。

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

デプロイするのは、最後に成功したデプロイから変わった側だけ（`backend/` か `frontend/`）。どちらも変わったときは、バックエンド → フロントエンドの順にする。そのため、コミットの SHA のタグが付いたイメージは、バックエンドをデプロイしたコミットの分だけある。`deploy.yml` を変えたときは、どちらもデプロイする。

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

3. PR を `main` にマージする。ワークフローの結果は、Actions のタブか次のコマンドで見る（`backend` と `frontend` のジョブが ✓ になれば成功。最初はどちらもデプロイする）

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

`main` のコードのまま、もう一度デプロイする。変更の有無によらず、どちらもデプロイする。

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

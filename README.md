# insta-curator

Instagram で自分が選んだアカウントの投稿だけを集めて、一覧で見るための個人用ツールです。ご飯・ファッションなど、ジャンルを問わず使えます。

| Service  | Stack                                     | Port（ホスト）   |
| -------- | ----------------------------------------- | ---------------- |
| frontend | React 19 + TypeScript + Vite + Tailwind 4 | 127.0.0.1:5180   |
| backend  | Python 3.15 / Django 6.1 + DRF            | 127.0.0.1:8080   |
| db       | MySQL 8.4                                 | 127.0.0.1:3308   |

使い方は 2 つあります。

- **AWS**（ふだん使うもの）：使うときだけ起動し、iPhone からも PC からも開けます。CloudFront の Basic 認証を付けて、インターネットに公開しています（[ADR 0002](docs/adr/0002-publish-on-aws-with-basic-auth.md)）。**データは AWS のものだけを正とします**。下の「[AWS で使う](#aws-で使う)」
- **ローカルの compose**（開発用）：データは AWS とは別の、開発用のものです。認証がないので、ポートは `127.0.0.1` にだけ公開しています。外部に公開しないでください。

## できること（スモールスタート版）

- ジャンル別のタブ（初期状態は「ご飯」）の作成・名前変更・削除・並べ替え
  - アカウントが登録されているタブと、最後の1つのタブは削除できません
  - タブはドラッグで並べ替えられます（PC はそのままドラッグ、スマホは長押ししてから動かす。長押しして動かさずに離すと、名前変更・削除のメニューが開きます）
- タブごとの取得対象アカウントの登録・メモ編集・停止／再開・削除
  - 登録の前に「確認」で Instagram のプロフィール（アイコン、表示名、フォロワー数、投稿数）と最新投稿 3 件を確認し、ダイアログでメモを付けて登録します
    - 見つからないアカウントや、個人アカウント（Business Discovery では区別できません）、トークン切れなどで確認できないときは登録できません
    - 登録済みで取得に成功したことのあるアカウントは Instagram API を呼ばず、保存済みの情報で確認します（一度も取得に成功していないアカウントは API で確認します）
    - 別のタブに登録済みのアカウントは、メモ欄の代わりに「メモはすべてのタブで共有される」案内を表示します
  - 同じアカウントを複数のタブに登録できます（投稿は共有。メモと停止／再開はすべてのタブに反映されます）
  - 「削除」は表示中のタブから外します。どのタブにも属さなくなったアカウントは、取得済みの投稿とストーリーごと削除します
  - `@name`、`name`、プロフィール URL のどれで入力しても登録できます
- 投稿の取得
  - **アプリ起動時に自動取得**します。前回取得から `IG_MIN_FETCH_INTERVAL_MINUTES` 分以内のアカウントはスキップします
  - **ヘッダーの更新ボタン**（表示中のタブのみ）か、アカウントごとの「取得」で手動取得します。手動取得は間隔に関係なく実行します
- 表示中のタブの投稿を新しい順に一覧表示し、アカウントで絞り込めます
  - キャプションをキーワードで検索できます。キャプション中の `#ハッシュタグ` をクリックすると、そのタグで検索します
  - 60件ずつ表示し、「もっと見る」で続きを読み込みます
  - 動画（カルーセルの中の動画も）は ▶ をタップすると、カードの中で再生します。同時に鳴るのは 1 本だけで、カルーセルで別の画像に移ると止まります
    - 動画はバックエンドが Instagram の CDN から中継します（ブラウザから CDN を直接読むと、CDN のリダイレクトで iOS Safari などが読み込みを止めるため）。ngrok 経由で見るときは、動画の通信もトンネルを通ります
    - Instagram が動画の URL を返さなかった投稿（ダウンロード設定や著作権チェック）や、URL の期限（取得からおよそ 4.4 日）が切れた動画は再生できません。「Instagram で見る」から開いてください
  - 前回そのタブを開いたあとに投稿されたものに「NEW」を付けます（既読の記録はブラウザごとで、端末間では共有しません）
- 公開中の **ストーリー** の表示
  - 表示中のタブに公開中のストーリーがあるアカウントのアイコンを、投稿の一覧の上に並べます（1 件も無いとき、検索中、保存一覧では出しません）。未読があるアカウントは輪に色が付き、先に並びます
  - アイコンを押すと、まだ見ていない最初のストーリーから古い順に 1 件ずつ見られます。画面の左右のタップか矢印キーで前後に送り、最後まで見ると次のアカウントへ進みます。動画は音を消して自動で再生し、右上のボタンで音を出せます
  - 公開から 24 時間を過ぎたものと、投稿者が消したもの（次の取得で反映）は出ません。保存はできません
  - 既読の記録はブラウザごとで、端末間では共有しません
  - 投稿の取得が終わったあとに、同じ範囲のストーリーを裏で取得します。前回の取得から `IG_MIN_FETCH_INTERVAL_MINUTES` 分（既定は 30 分）以内のアカウントは、**手動の取得でも取り直しません**。API の呼び出しは、投稿とは別に 1 アカウントにつき 1 回増えます
  - 取得に失敗しても画面には出さず、前に取得した公開中のものを表示します（失敗はバックエンドのログに残ります）。投稿の取得と表示には影響しません
- キャプションからの **場所** の **抽出**
  - 取得のあとに、画面が未抽出の投稿を新しい順に少しずつ抽出します。投稿一覧と保存一覧のカードに「📍 店名（エリア）・ジャンル」を出します。キャプションの本文に書かれた店や施設だけを出し、ハッシュタグやユーザー名からの推測はしません
  - 店名のある場所は「店名（エリア）」の部分がリンクになり、押すと店名とエリアで検索した Google マップを別タブ（スマホでは Google マップのアプリ）で開きます。検索語からは読み仮名の括弧書き（例：「炎縁（ひのえん）」の「（ひのえん）」）を外します。店名とエリアが Google に送られるのは、リンクを押したときだけです
  - 抽出が済むまでは「場所を読み取り中…」、場所がない投稿には何も出さず、モデルが応答を拒否した投稿には「場所を読み取れませんでした」と出します
  - 抽出は投稿ごとに一度だけです。アカウントを削除して登録し直しても、キャプションが編集されても抽出し直しません。通信エラーなどの一時的な失敗だけ、次の機会にやり直します
  - 抽出には Anthropic API（Claude Haiku 5.5）を使います。送るのは **キャプションとアカウントのユーザー名だけ**です（メモやタブ名は送りません。[ADR 0001](docs/adr/0001-send-captions-to-external-llm.md)）
  - `ANTHROPIC_API_KEY` が空のときは **デモモード**で、外部に何も送らず、ユーザー名から作ったダミーの場所を 1 件返します
- 気になった投稿の **保存**
  - 投稿一覧のカードの ☆ で保存し、★ で解除します（メモを書いた保存を解除するときだけ確認します）。同じ投稿は、どのタブで見ても 1 つの保存です
  - 保存すると、画像（カルーセルは子メディアも全部、動画はサムネイル）をサーバーにダウンロードしておきます。画像 URL の期限（取得からおよそ 4.4 日）が切れても見返せます。保存した時点で期限が切れていた画像は、プレースホルダーになります
  - 動画の本体はダウンロードしません。保存一覧でも再生はできますが、元の投稿の動画を中継するため、URL の期限が切れたり取得対象から外れたりすると再生できなくなります
  - タブバーの右端の「★ 保存済み」から **保存一覧** を開きます。保存した順（新しい順）に並び、保存したときのタブと状態（**気になる** / **済み** / すべて。最初は「気になる」）で絞り込めます
  - 保存一覧では、メモ（200 文字まで）の編集、状態の切り替え、解除（いつも確認します）ができます
  - アカウントを削除したり、どのタブからも外したりしても、保存は残ります（「取得対象から外れた投稿」と表示します）。登録し直して同じ投稿を取得すると、保存がその投稿に結び付き直ります
- 表示テーマ（ライト／ダーク）の切り替え
  - ヘッダーの選択欄で「自動」「ライト」「ダーク」を選びます。最初は「自動」で、端末の設定に合わせます（開いている間に端末の設定が変わっても追従します）
  - 選択はブラウザごとに記憶し、端末間では共有しません

## ローカルで起動（開発用）

```bash
cp .env.example .env
docker compose up --build
```

- 画面: http://localhost:5180
- API: http://localhost:8080/api/health

### スマホから使う（ngrok）

ngrok の開発用ドメイン経由で、スマホから HTTPS でアクセスできます。見えるのはローカルの開発用のデータです（ふだんスマホから使うのは AWS のほうです）。

1. `.env` に `NGROK_AUTHTOKEN` と `NGROK_DOMAIN`（スキームなしのホスト名）を設定する
2. `docker compose --profile mobile up -d` で起動し、スマホで `https://${NGROK_DOMAIN}` を開く

**認証なしで公開されます。** URL を知っている人は誰でも操作できるため、URL を共有せず、使い終わったら `docker compose stop ngrok` でトンネルを止めてください。`--profile mobile` を付けないときは、ngrok は起動しません。同じドメインは同時に1つのトンネルでしか使えないため、ほかのアプリで同じドメインを使うときは、先にこちらを止めてください。

`IG_USER_ID` と `IG_ACCESS_TOKEN` が空のときは **デモモード**（ダミー投稿）で動きます。`missing` で始まるユーザー名を確認すると、「見つからない」エラーの表示を確認できます。

## AWS で使う

外出先の iPhone から、Mac がスリープしていても使えるように、AWS で **使うときだけ** 動かします。使い終わったら自分で止めます。家でも AWS を使います。使うときだけ動かす理由は [ADR 0003](docs/adr/0003-create-alb-and-ecs-only-while-in-use.md)、作り方と細かい手順は [infra/app/README.md](infra/app/README.md) にあります。

### 構成

```text
iPhone / PC（ブラウザ）
  └→ CloudFront（xxxx.cloudfront.net）＋ CloudFront Functions（Basic 認証）
       ├→ S3（ビルドしたフロント）                       … 常設
       └→ /api/* → ALB → ECS Fargate（バックエンド 1 タスク） … 使うときだけ
                            ├→ Aurora Serverless v2（使わないと 0 ACU で止まる） … 常設
                            ├→ S3（保存画像）                                     … 常設
                            └→ インターネット（Graph API、Anthropic、Instagram CDN）
```

- インフラは Terraform で作ります。`infra/bootstrap`（state のバケットと GitHub Actions のロール。一度だけ手で `apply`）と `infra/app`（それ以外）の 2 つです。
- 起動すると ALB、ECS のサービス、CloudFront の `/api/*` を作り、停止すると消します（`infra/app` の変数 `enabled`）。DB、保存画像、フロントは止めても残ります。
- 止めている間（または起動の途中）に開くと、タブや投稿の代わりに「バックエンドサービスが起動していないため利用できません」とだけ出ます。開いたまま止めたあとに保存や更新を押したときも、同じ一文が出ます。
- 秘密情報（Instagram のトークン、Anthropic の API キー、DB のパスワード、`DJANGO_SECRET_KEY`）は SSM Parameter Store に、Basic 認証の ID とパスワードは CloudFront KeyValueStore に置きます。コードと Terraform の state には書きません。
- 独自ドメインは取らず、CloudFront のドメイン（`xxxx.cloudfront.net`）で開きます。ドメインは `infra/app` で `terraform output -raw cloudfront_domain` を実行すると分かります。リポジトリが public なので、Issue や PR には貼りません。

最初に AWS に作る手順は、[infra/bootstrap/README.md](infra/bootstrap/README.md) → [infra/app/README.md](infra/app/README.md) の「最初の apply」の順です。

### 起動と停止

ふだんは **iPhone の「ショートカット」アプリ**の `insta-curator` から、「起動」「停止」「状態」を選びます。ショートカットは GitHub Actions のワークフロー（`.github/workflows/toggle-app.yml`）を動かし、ワークフローが `terraform apply` します。起動のときは、その前に DB の `migrate` も実行します。

| 操作 | かかる時間 | 終わったことの見分け方 |
|---|---|---|
| 起動 | 15〜20 分 | 「状態」で開く Actions の一覧の一番上が「起動」で、緑のチェックが付く |
| 停止 | 5〜10 分 | 一覧の一番上が「停止」で、緑のチェックが付く |

使い始める少し前に起動しておきます。**止め忘れると 1 日 約 $3.8 かかります**。起動して 60 分たち、直近 60 分 API を使っていなければ、30 分ごと（毎時 10 分と 40 分）の確認で自動で止まり、一覧に「自動停止」と出ます（`.github/workflows/auto-stop.yml`。詳しくは [infra/app/README.md](infra/app/README.md) の「自動停止」）。
長い時間ずっと動かしておきたい日は、GitHub の Actions の画面か `gh workflow disable auto-stop.yml` で確認のワークフローを無効にし、終わったら `gh workflow enable auto-stop.yml` で戻します。リポジトリに 60 日間動きがないと、GitHub がこのワークフローを自動で無効にするので、そのときも自動では止まりません（下の「費用の目安」の通知で気づけます）。

PC からは `gh` で同じワークフローを動かせます。どちらも入力はいらず、何も出なければ始まっています。

```bash
gh workflow run toggle-app.yml --ref main -f enabled=true
```

```bash
gh workflow run toggle-app.yml --ref main -f enabled=false
```

終わるのを待つときは、数秒おいてから次を実行します。最後に `completed with 'success'` と出れば終わっています。

```bash
gh run watch "$(gh run list --workflow toggle-app.yml --limit 1 --json databaseId --jq '.[0].databaseId')" --exit-status
```

- ショートカットの入れ方は [infra/app/README.md](infra/app/README.md) の「起動と停止（iOS から）」、失敗したときの直し方は「起動と停止（Actions から）」の「失敗したとき」にあります。
- Actions のログは誰でも読めるので、ワークフローは `terraform` の出力を捨て、結果の 1 行だけを出します。
- Actions が使えないときは、PC から `terraform apply -var enabled=true`（停止は `false`）でも起動・停止できます（「起動と停止（PC から）」）。

### デプロイ

**`main` にマージすると、自動で AWS にデプロイされます**（`.github/workflows/deploy.yml`）。

- `backend/` が変わったらバックエンドのイメージを ECR に push し、`frontend/` が変わったらフロントのビルドを S3 に置いて CloudFront のキャッシュを消します。
- どちらも変わったときは、バックエンド → フロントエンドの順です。バックエンドが失敗したら、フロントエンドはデプロイしません。文書や `infra/` だけの変更では、どちらもデプロイしません。
- 変更は、最後に成功したデプロイと比べます。失敗したデプロイの分は、次のマージのときに一緒にデプロイします。
- 起動中なら、ECS のタスクを新しいイメージのものに入れ替えます。止めているときは、次に起動したときに新しいイメージを使います。
- DB の `migrate` は、デプロイでは実行しません。次の起動のときに実行します。起動中にモデルを変える PR をマージしたら、一度止めて起動し直します。

`main` のまま、もう一度デプロイするとき（変更の有無によらず、どちらもデプロイする。入力はいらず、何も出なければ始まっている）：

```bash
gh workflow run deploy.yml --ref main
```

`infra/` を変える PR は、マージしたらすぐ手元で `apply` します。Actions のロールは常設のリソースを変えられないので、`main` と AWS がずれていると、起動・停止のワークフローが差分を見つけて止まります（停止もできなくなります）。

### トークンとキーの更新

| 値 | 期限 | 更新のしかた |
|---|---|---|
| Instagram の長期トークン（`IG_ACCESS_TOKEN`） | 約 60 日。期限まで 7 日以内になると、画面の上に警告が出る | 下の手順で SSM に入れる |
| Anthropic の API キー（`ANTHROPIC_API_KEY`） | キーを作ったときに決めたもの | 下の手順で SSM に入れる |
| iPhone のショートカットの GitHub のトークン | 90 日。近づくと GitHub からメールが来る | GitHub で「Regenerate token」を押して、ショートカットに貼り直す（[infra/app/README.md](infra/app/README.md) の「トークンを更新する」） |
| Basic 認証の ID とパスワード | なし | 漏れたかもしれないときや iPhone をなくしたときに、KeyValueStore の値を入れ直す。渡したログインの Cookie も無効になる（[infra/app/README.md](infra/app/README.md) の「最初の apply」の手順 3） |

Instagram のトークンと Anthropic のキーは、ローカルの `.env` と同じ値を使います。新しい値を `.env` に書いてから、次のコマンドで SSM に入れます。リポジトリのルートで実行し、入力はいらず、値は画面に出しません。`IG_ACCESS_TOKEN: 入れた` と出れば成功です（Anthropic のキーのときは、1 行目を `name=ANTHROPIC_API_KEY` にします）。

```bash
name=IG_ACCESS_TOKEN
value="$(grep -E "^${name}=" .env | tail -n 1 | cut -d= -f2-)"
aws ssm put-parameter --name "/insta-curator/${name}" --type SecureString --overwrite --value "$value" > /dev/null && echo "${name}: 入れた"
unset value
```

新しい値は、次に起動したときから使います。起動中にすぐ使わせたいときは、タスクを入れ替えます。入力はいらず、`ACTIVE` と出れば入れ替えが始まっています（数分で新しいタスクに替わります）。

```bash
aws ecs update-service --cluster insta-curator --service insta-curator-backend --force-new-deployment --query service.status --output text
```

`aws` のコマンドは、AWS CLI にサインインしたプロファイルで実行します（[infra/bootstrap/README.md](infra/bootstrap/README.md) の「前提」。たとえば `export AWS_PROFILE=insta-curator`）。

### 費用の目安

東京リージョン、1 ドル 150 円での概算です。Aurora 以外の単価は確かめていない概算なので、実際の額は AWS の Billing で見てください。

| | 費用 |
|---|---|
| 止めている間（Aurora のストレージ、S3、ECR、ログなど） | 月 約 $1 |
| 起動している間（ALB、Fargate、Aurora のコンピュート） | 1 時間 約 $0.16（約 25 円） |

| 月の利用時間 | 月額 |
|---|---|
| 20 時間 | 約 $4（約 650 円） |
| 60 時間 | 約 $10.5（約 1,600 円） |
| 120 時間 | 約 $20（約 3,000 円） |

- Aurora は、使わなくなってから 15 分たつと止まります。停止の操作をしたあとも、止まるまではコンピュートの費用がかかります。実際の月額には、この分（1 回 約 $0.02〜0.04）が上の表に加わります。
- 止め忘れると、1 日 約 $3.8、1 か月 約 $115 かかります。
- AWS Budgets で、月 $13（約 2,000 円）を超えそうになるとメールで知らせます（実際の額が 80%、見込みが 100% を超えたとき）。クレジットを引く前の額で見るので、クレジットで相殺されていても通知が来ます。
- Anthropic API の費用は別です（1 投稿あたり 約 $0.0004）。GitHub Actions は、リポジトリが public なので無料です。

## Instagram API の準備（実データを取る場合）

[Business Discovery API](https://developers.facebook.com/docs/instagram-platform/instagram-graph-api/reference/ig-user/business_discovery) を使います。取得できるのは **ビジネス／クリエイターアカウントの公開投稿だけ**です。個人アカウントは取得できません。

1. 自分の Instagram アカウント（サブアカウントでも可）を **プロアカウント（クリエイター）** に切り替える
2. Facebook ページを作成し、その Instagram アカウントとリンクする
3. [Meta for Developers](https://developers.facebook.com/) でアプリを作成し、「Facebook ログインによる Instagram API」を追加する
4. Graph API エクスプローラーなどで、以下の権限を持つ **ユーザーアクセストークン** を発行し、長期トークンに交換する
   - `instagram_basic`
   - `instagram_manage_insights`
   - `pages_show_list`
   - `pages_read_engagement`
   - `business_management`（ページをビジネスポートフォリオ経由で管理している場合）
5. `GET /me/accounts?fields=instagram_business_account` で、自分の **Instagram ビジネスアカウント ID** を確認する
6. `.env` に設定して再起動する

```dotenv
IG_USER_ID=1784xxxxxxxxxxxxx
IG_ACCESS_TOKEN=EAAG...
```

注意点:

- API には呼び出し上限があります。起動時の自動取得は間隔制限でスキップされます。
- 2026年9月以降、ダウンロード設定や著作権チェックの影響で `media_url`（画像）が返らない投稿があります。その場合はプレースホルダーを表示し、「Instagram で見る」リンクから元の投稿を開けます。
- 長期トークンの有効期限は約60日です。期限まで7日以内になるか、期限が切れると、画面上部にトークンの更新を促す警告が出ます（起動時に `debug_token` で確認します）。
- AWS では、`.env` ではなく SSM Parameter Store の値を使います。`.env` を書き換えたあと、「[トークンとキーの更新](#トークンとキーの更新)」の手順で SSM にも入れてください。

## Anthropic API の準備（場所を抽出する場合）

1. [Claude Console](https://platform.claude.com/) で API キーを作る。費用の上限は、ワークスペースの利用上限（spend limit）で設定する
2. `.env` に設定して再起動する（キーはバックエンドのコンテナにだけ渡ります）

```dotenv
ANTHROPIC_API_KEY=sk-ant-...
```

注意点:

- 呼び出しごとに、使ったトークン数をバックエンドのログに出します（`docker compose logs backend` で「場所を抽出しました」の行）。1 投稿あたりの費用の目安は約 $0.0004 です。
- 費用の上限はアプリでは設けません。Claude Console のワークスペースの利用上限（spend limit）を、必ず設定してください。特に、下の `--all` でのやり直しは、抽出したすべての投稿の分の費用がかかります。
- 抽出は投稿ごとに一度だけなので、キーを設定する前にデモモードで抽出した投稿は、ダミーの場所のまま残ります。下の「抽出のやり直し」で、本物の抽出にやり直せます。
- API のエラーやタイムアウトで抽出できなかった投稿は未抽出に戻り、次の取得のあとにやり直します。
- AWS では、`.env` ではなく SSM Parameter Store の値を使います。「[トークンとキーの更新](#トークンとキーの更新)」の手順で入れてください。

### 抽出のやり直し

抽出の項目やプロンプトを変えたとき、またはデモモードのあとでキーを設定したときは、management command で抽出をやり直します（画面には再抽出のボタンはありません）。対象の抽出結果を消してから、同期で抽出し直し、作り直した件数と失敗した件数を表示します。

ここに書いたコマンドは、ローカルの compose のデータに対して実行するものです（AWS のデータには効きません）。

キーを設定したあと、デモモードのダミーの結果をやり直す手順:

1. `.env` に `ANTHROPIC_API_KEY` を設定し、バックエンドを起動し直してキーを読み込ませる

```bash
docker compose up -d backend
```

2. ダミーの結果（モデル名 `fake`）だけをやり直す。終わったら、最初の行が `抽出に使うモデル: claude-haiku-5-5` になっていることを確かめる（`fake` と出たら、キーが読み込まれておらず、ダミーのまま作り直されています。`.env` を直して 1 からやり直してください）

```bash
docker compose run --rm backend python manage.py reextract_captions --model fake
```

対象は、次の 3 つから 1 つを選びます。

| 指定                               | やり直す対象                                                 |
| ---------------------------------- | ------------------------------------------------------------ |
| `--model <モデル名>`               | 指定したモデルの結果（ダミーの結果は `fake`）                |
| `--prompt-version-below <バージョン>` | 指定したプロンプトのバージョンより古い結果（プロンプトを変えたあと） |
| `--all`                            | すべての結果（費用が最もかかります）                         |

- 抽出中（画面からの抽出が処理中）の投稿は対象にしません。
- やり直しで一時的な失敗が起きた投稿は未抽出に戻り、画面からの抽出で再び対象になります。
- アカウントを削除していて元の投稿も保存もない投稿は、結果を消すだけです。アカウントを登録し直して取得すると、画面からの抽出で対象になります。

## API

| Method | Path                       | 説明                                                       |
| ------ | -------------------------- | ---------------------------------------------------------- |
| GET    | `/api/status`              | 動作モード（`graph` / `fake`）、取得設定、`token`（`{ isValid, expiresAt }`。デモモードや確認できないときは `null`） |
| GET    | `/api/tabs`                | タブ一覧                                                   |
| POST   | `/api/tabs`                | タブ作成 `{ name }`                                        |
| PATCH  | `/api/tabs/{id}`           | タブ名変更 `{ name }`                                      |
| PUT    | `/api/tabs/order`          | タブの並べ替え `{ tabIds }`（全タブの id を並べたい順に）  |
| DELETE | `/api/tabs/{id}`           | タブ削除（アカウントがあるタブ・最後のタブは 400）         |
| DELETE | `/api/tabs/{id}/accounts/{accountId}` | タブから外す（最後のタブなら投稿ごと削除）      |
| GET    | `/api/accounts?tab=`       | アカウント一覧（tab 指定でそのタブのみ）                   |
| GET    | `/api/accounts/lookup?username=&tabId=` | 登録前の確認（DB に書き込まない）。プロフィール、最新投稿3件、`registration`（`this_tab` / `other_tab` / `none`）を返す。見つからない・個人アカウントは 404 `kind: not_found`、API エラーは 502 `kind: api_error` |
| POST   | `/api/accounts`            | タブに登録 `{ username, memo?, tabId }`（既存なら追加）    |
| PATCH  | `/api/accounts/{id}`       | 更新 `{ memo?, isActive? }`                                |
| DELETE | `/api/accounts/{id}`       | 削除（取得済み投稿も削除）                                 |
| POST   | `/api/accounts/{id}/fetch` | 1アカウントを取得                                          |
| POST   | `/api/fetch`               | 有効な全アカウントを取得 `{ force, tabId? }`（false は間隔制限あり） |
| POST   | `/api/extractions/run`     | 未抽出の投稿を新しい順に最大 10 件抽出し、`{ extracted, remaining }` を返す。`extracted` は今回抽出を終えた（成功か refusal になった）件数、`remaining` は残りの未抽出の件数。一度抽出を終えた投稿は二度と対象にしない。画面は `remaining` が 0 か `extracted` が 0 になるまで繰り返し呼ぶ |
| GET    | `/api/posts?tab=&account=&q=&before=&limit=` | 投稿一覧（新しい順、1回最大200件）。`q` はキャプション、または抽出した場所の名前・エリア・ジャンルの部分一致（複数の場所が当たっても重複しない）。`{ posts, nextCursor }` を返し、続きは `before=<nextCursor>` で取得（最後のページは `nextCursor: null`）。各投稿の `saved` は未保存なら `null`、保存済みなら `{ id, hasMemo }`。投稿と子メディアの `videoUrl` は動画を中継する API のパス（動画でない・動画の URL がないときは空文字）。各投稿の `extraction` は `{ status, places }`（`status` は `pending`（未抽出・抽出中）/ `ok` / `refused`、`places` は `{ name, area, category }` をキャプションに出てくる順に。分からない項目は `null`） |
| GET    | `/api/posts/{id}/videos/{mediaId}` | 投稿（または子メディア）の動画を CDN から中継する。`Range` をそのまま渡し、206 を返す。動画がないときは 404、CDN から取れないとき（期限切れなど）は 502 |
| GET    | `/api/stories?tab=&account=` | 公開中（24 時間以内）のストーリーの一覧。`{ accountId, username, profilePictureUrl, stories }` をアカウントごとに返し、`stories` は古い順。0 件のアカウントと、取得を止めたアカウントは含めない。`videoUrl` は投稿と同じく中継する API のパス |
| POST   | `/api/stories/fetch`       | ストーリーを取得 `{ tabId?, accountId? }`（指定が無ければ、取得を止めていない全アカウント）。前回の取得から `IG_MIN_FETCH_INTERVAL_MINUTES` 分以内のアカウントは常に飛ばす。`results` の `status` は `ok` / `skipped` / `error`。呼び出し回数の上限に達したら残りを取らずにやめ、残りのアカウントは `results` に含めない |
| GET    | `/api/stories/{id}/video`  | 動画のストーリーを CDN から中継する（投稿の動画と同じ動き） |
| GET    | `/api/saved?tab=&status=&q=` | 保存一覧（保存した順、ページ分けなし）。`tab` は保存したときのタブ、`status` は `want`（気になる）/ `done`（済み）。`q` は投稿一覧と同じ検索語で、キャプションは元の投稿が残っていればその投稿の、消えていればスナップショットのものに当たる。`post.extraction` は投稿一覧と同じ形 |
| POST   | `/api/saved`               | 保存 `{ postId, tabId }`。画像をダウンロードしてから 201 を返す。投稿・タブが見つからない、保存済みのときは 400 |
| PATCH  | `/api/saved/{id}`          | 更新 `{ memo?, status? }`（メモは 200 文字まで）                 |
| DELETE | `/api/saved/{id}`          | 保存の解除（ダウンロードした画像も消す）                   |
| GET    | `/api/saved/{id}/images/{name}` | 保存したときにダウンロードした画像。ないときは 404     |

## テスト・チェック

```bash
docker compose run --rm backend sh -c "DJANGO_SETTINGS_MODULE=config.test_settings python manage.py test --noinput && ruff check . && ruff format --check ."
```

```bash
docker compose run --rm --no-deps frontend sh -c "npm test && npm run check"
```

- backend: テストは本番と同じ MySQL（`db` のコンテナ）で動きます。コマンドが `db` を起動し、開発用 DB（`insta_curator`）とは別のテスト用 DB（`test_insta_curator`）を作って、終わったら消します
  - テスト用 DB を作る権限は、MySQL のボリュームを初めて作るときに `db/init/grant-test-databases.sh` が付けます。それより前に作ったボリュームでは、一度だけ次を実行してください
    ```bash
    docker compose up -d db && docker compose exec db /docker-entrypoint-initdb.d/grant-test-databases.sh
    ```
- backend: ruff の検出ルールは `backend/pyproject.toml` で設定しています
- frontend: `npm run check` で ESLint（typescript-eslint の `strictTypeChecked` / `stylisticTypeChecked`）、Prettier、`tsc` の型チェックを実行します
- `main` 宛ての PR では、GitHub Actions（`.github/workflows/ci-backend.yml` / `ci-frontend.yml` / `ci-terraform.yml`）が同じチェックを実行します。変わったフォルダの分だけ動きます。ドラフトの PR では動かさず、ready にしたときと、そのあとの push で動きます。マージ後の `main` では動きません
- Docker イメージは SHA-256 で固定しています。更新は、Dependabot が毎週土曜に PR を出します（`.github/dependabot.yml`）。Python と MySQL のマイナー以上、Node.js と ngrok のメジャーの更新と、`.github/workflows/ci-security.yml` の中のイメージは対象外なので、手で上げます

### 機密情報と脆弱性のチェック

`main` 宛ての PR では、`.github/workflows/ci-security.yml` も動きます。どのフォルダの変更でも動きます。

| ジョブ | 見るもの | ドラフトの PR |
|---|---|---|
| `secrets`（Betterleaks） | git の履歴に混ざった API キーやパスワード | 動く（push した時点で公開されるため） |
| `iac`（Semgrep） | Terraform と Dockerfile の危険な設定 | 動かない |
| `dependencies`（dependency-review） | PR で足したライブラリの、重大度 high 以上の脆弱性 | 動かない |

`secrets` が見つけたときには、その値はもう公開されています。値を無効にして作り直してください。push の前に止めるには、コミット前のフックを入れます（クローンごとに 1 回）。

```bash
brew install betterleaks
```

```bash
git config core.hooksPath .githooks
```

- テスト用のダミーの値が見つかったときは、`.betterleaks.toml` の除外に足します
- Semgrep の指摘が意図した設計のときは、その行の上に理由と `nosemgrep: ルールの ID` を書きます
- ツールを選んだ理由は [Gitleaks と Semgrep の調査](docs/research/gitleaks-semgrep.md) にあります

## 構成メモ

- `backend/instagram/gateway.py`: Graph API との境界。アクセストークンや httpx の例外を外に出しません。トークン未設定時は `FakeGateway` を使います。
- `backend/instagram/services.py`: 取得のユースケース（`media_id` で upsert、間隔制限によるスキップ、保存の結び付け直し）
- `backend/instagram/stories.py`: ストーリーの取得（間隔制限によるスキップ、応答の内容での入れ替え、24 時間を過ぎたものの削除）と読み出し。投稿の取得とは独立しています
- `backend/instagram/saved_posts.py` / `image_downloader.py`: 保存のユースケースと、保存した投稿の画像のダウンロード（Django の Storage API で読み書きします。ローカルの Docker では名前付きボリューム `saved_images`、AWS では S3 のバケットに置きます）
- `backend/instagram/extraction.py`: LLM との境界。キャプションとユーザー名だけを受け取り、場所の一覧か refusal を返します。`ClaudeExtractor` は structured outputs で応答を JSON に縛り、API キーや SDK の例外を外に出しません。キーがないときは `FakeExtractor`（デモモード）を使います
- `backend/instagram/caption_extractions.py`: 抽出のユースケース（`media_id` ごとの確保による二重実行の防止、10 分を過ぎた抽出中の拾い直し、一時的な失敗を未抽出に戻す、やり直し）
- `backend/instagram/management/commands/reextract_captions.py`: 抽出をやり直す management command
- `backend/instagram/video_streamer.py`: 動画の中継。中継する URL は DB に取得済みの値だけを使い、クライアントから受け取りません
- `frontend/src/*Api.ts` / `*Dto.ts` / `fetchState.ts`: HTTP 通信、レスポンスの実行時検証、取得状態の純粋な状態遷移
- `frontend/src/stories.ts`: ストーリーの既読の記録、アイコンの並び順、見始める位置、前後の移動（画面の部品から切り離した部分）

# カルーセルの全画像表示

規模：中（2日）／前提：なし。最初に API で子メディアが取れるかを確かめる

## 目的

複数枚の投稿（`CAROUSEL_ALBUM`）は、今は 1 枚目の画像しか表示していない。メニュー表や商品の別アングルは 2 枚目以降にあることが多いので、Instagram を開かずに全部見られるようにする。

## 現状

- `GraphApiGateway.fetch_profile` は Business Discovery の `media.limit(N){id,caption,permalink,media_type,media_url,thumbnail_url,timestamp}` で投稿を取っている。子メディア（`children`）は取っていない。
- 画面では、カルーセルは画像の右上に「複数枚」と出るだけ。
- `FakeGateway` のダミーデータにも `CAROUSEL_ALBUM` があるが、子メディアは持っていない。

## 最初に確かめること（スパイク）

実装の前に、実トークンで次を確かめる。結果しだいで設計が変わるので、ここを最初の作業にする。

1. Business Discovery の `media{...}` の中で `children{id,media_type,media_url,thumbnail_url}` をネストして取れるか。
2. 取れる場合、子メディアの件数（最大 20 枚程度）とレスポンスの大きさ、呼び出し上限（rate limit）の消費が増えるか。
3. 子メディアでも `media_url` が返らないことがあるか（2026 年 9 月以降、ダウンロード設定や著作権チェックで返らない投稿がある）。

ネストで取れない場合は、子メディアを 1 投稿ずつ取得する方法になる。その場合は呼び出し回数が大きく増えるので、「カードを開いたときだけ取る」に方針を変え、この計画を見直す。

## 決めること

| 論点 | おすすめ |
|---|---|
| 子メディアの保存先 | **`Post` の JSON カラム（`children`）**。表示にしか使わず、検索や集計はしないので、別テーブルにしなくてよい。MySQL 8.4 の JSON 型で持てる |
| 子メディアの動画 | サムネイルを表示し、「動画」ラベルを付ける。再生は Instagram に任せる |
| 確認ダイアログ（lookup）の最新 3 件 | 子メディアは取らない（確認には 1 枚目で十分で、API の消費も増やさない） |
| 一覧での表示 | カードの中で横にスワイプする。ページ全体で画像の数が増えるので、`loading="lazy"` で表示されたものだけ読み込む |

## 設計案

### バックエンド

- `FetchedMedia` に `children: tuple[FetchedChildMedia, ...]` を足し、gateway でパースする。`id` のない子は捨てる（親と同じ扱い）。
- `Post.children` を `JSONField(default=list)` で追加する。要素は `{ mediaId, mediaType, mediaUrl, thumbnailUrl }`。
- `fetch_account` の upsert で `children` も更新する。
- `PostSerializer` に `children` を足す。
- `FakeGateway` のカルーセルには、ダミーの子メディアを 3 件ほど付ける。

### フロント

- `postsDto` で `children` を検証する（配列で、各要素の型が正しいか）。
- カルーセル用のコンポーネントを作る。
  - CSS の `scroll-snap` で横スクロールし、スマホではスワイプで、PC では左右のボタンで切り替える。
  - 「2 / 5」のような位置の表示を出す。
  - 画像を読み込めない子は、今と同じプレースホルダーにする。
- `children` が空のとき（カルーセル以外と、子メディアが取れなかったとき）は今の表示のまま。

## 実装ステップ

1. **スパイク**：実トークンで上の 3 点を確かめ、結果を PR か Issue に残す。
2. **取得と保存**：gateway・`Post.children`・マイグレーション・シリアライザ・`FakeGateway`。
3. **表示**：DTO の検証とカルーセルのコンポーネント。

## テスト方針

- gateway のテスト（`httpx.MockTransport`）：`children` 付きの応答をパースできる、`children` がない・壊れている応答でも親の投稿は取れる。
- API テスト：取得したカルーセルの `children` が `/api/posts` に出る。
- フロント：DTO の検証。
- 画面での確認：スマホ幅でのスワイプ、PC でのボタン操作、子メディアの画像が読み込めないとき。

## 対象外

- 動画の再生
- 画像の拡大表示（ライトボックス）

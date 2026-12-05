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

### スパイクの結果（2026-12-05）

**結論：ネストで取れる。** 同期のときに親と一緒に取る、この計画の設計のまま進める。

試した条件：Graph API `v27.0`。登録済みでカルーセルの多い 8 アカウント（`beams_official`・`freaksstore_official`・`gatachira_`・`uniqlo_jp`・`gu_for_all_`・`journalstandard.jp`・`ni_gatako`・`moscotnyc`）に、`media.limit(12)` で呼んだ。`beams_official` だけは件数を 50・100 にしても呼び、計 12 回。すべて 200 で、エラーはなかった。

1. **ネストで取れるか**：`media.limit(N){...,children{id,media_type,media_url,thumbnail_url}}` で、1 回の呼び出しで子メディアまで返る。子の一覧に `paging` は付かず、全件が 1 回で返る（1 投稿で最大 18 枚を確認）。
2. **件数・大きさ・呼び出し上限**：

   | 条件 | 子なし | 子あり |
   |---|---|---|
   | `beams_official` 12 件 | 31 KB | 60 KB |
   | `uniqlo_jp` 12 件 | — | 102 KB |
   | `beams_official` 50 件 | 119 KB | 264 KB |
   | `beams_official` 100 件 | — | 570 KB |

   - レスポンスは 2〜3 倍になるが、応答時間は 0.6〜0.8 秒で子なしと変わらない（100 件でも 1.3 秒）。
   - `x-app-usage` の `call_count` は呼び出しごとに少しずつ増えるだけで、子を付けても増え方は変わらない。`x-business-use-case-usage` は返らなかった。
   - 100 件に子を付けても、「データが多すぎる」エラーは出なかった。
3. **子の `media_url` が返らないことがあるか**：子は約 600 件のうち、`media_url` が欠けたものは 0 件。動画の子には必ず `thumbnail_url` があり、画像の子には `thumbnail_url` のキー自体がない。`media_url` が欠けていたのは親の投稿だけで、件数はどの回も動画の数以下だった（動画の親と思われるが、個別には確かめていない）。

計画に反映すること：

- **子が 1 枚だけのカルーセルがある**（`beams_official` で確認）。1 枚のときは、スライダーや「1 / 1」の表示を出さない。
- **子の `thumbnailUrl` は動画のときだけ入る**。DTO の検証では任意（null 可）にする。
- **子が返らないときの upsert**（前回保存した `children` を空で上書きするか残すか）は、今回は起きなかったので優先度は低い。ただし方針は決めておく。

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

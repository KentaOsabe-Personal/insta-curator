# Oxlint・Oxfmt・tsgo への移行の調査

調査日: 2026-12-31。フロントエンドの ESLint・Prettier・`tsc` を置き換えて、チェックを速くできるかを調べた。公式の資料を読み、作業ツリーの外に置いたコピーで実際に移行して確かめた。「判断」と書いたところは、資料や実測ではなくこちらの考え。

## 結論

| 今 | 移行先 | 判断 | 一番の注意点 |
|---|---|---|---|
| Prettier 3.9.9 | Oxfmt 0.85.0 | 移行してよい | まだ 0.x。CSS が 1 か所だけ変わる |
| ESLint 10 + typescript-eslint | Oxlint 1.100.0 + `oxlint-tsgolint` 7.1.2000 | 条件付きで移行してよい | 自動変換のままだと、検査が 4 つ抜ける |
| TypeScript 6.0.3 の `tsc` | TypeScript 7.1.2 の `tsc`（tsgo の正式版） | Oxlint と一緒に移行してよい | typescript-eslint が残っていると、単純には上げられない |

判断:

- 3 つとも移行できる。`npm run check` は、手元の Mac で約 6 秒から約 0.8 秒、コンテナで約 11 秒から約 1 秒になった。
- ただし、減るのは 1 回あたり 5〜10 秒ほど。CI は全体で 19〜28 秒、そのうち `check` は 7〜11 秒なので、CI で縮むのもこの範囲に収まる。
- PR は 2 つに分ける。先に Oxfmt、次に Oxlint と TypeScript 7 を一緒に入れる。

## tsgo の今

- tsgo は TypeScript 7 として 2026-07-08 に正式版になり、いつもの `typescript` パッケージの `tsc` として配られている。[TypeScript 7.0][ts70]
- 開発版の `@typescript/native-preview`（`tsgo` コマンド）は、npm では 2026-07-07 の版が最後。今から入れるものではない。
- つまり「tsgo への移行」は、`typescript` を 7.x に上げること。コマンドは `tsc -b` のままでよい。

## 実測

### 時間

中央値（秒）。下の「抜けた 4 件」に対処したあとの設定で、Mac と Alpine のコンテナを別々に、`npm run` 経由で各 3 回測った。

| | Mac（M1）今 | Mac 移行後 | コンテナ 今 | コンテナ 移行後 |
|---|---|---|---|---|
| lint | 3.44 | 0.30 | 6.54 | 0.37 |
| format:check | 0.68 | 0.15 | 1.10 | 0.12 |
| typecheck（キャッシュなし） | 1.38 | 0.24 | 2.46 | 0.21 |
| typecheck（キャッシュあり） | 1.16 | 0.21 | 1.97 | 0.19 |
| check 全体（キャッシュなし） | 5.93 | 0.76 | 10.84 | 0.97 |
| check 全体（キャッシュあり） | 5.16 | 0.77 | 8.92 | 0.76 |

- 減る時間の大半は lint。
- 移行後の CI の時間は測っていない。`check` 以外（準備、`npm ci`、テスト）は変わらない見込み。

### 動作

移行後の構成で、Mac と `node:26-alpine`（arm64）の両方で、lint、整形、型チェック、テスト 121 件、ビルドが通った。CI と同じ x64 の Linux では動かしていない（x64 用のパッケージは 4 つとも配られている）。

`node_modules` の直下は 158 個から 89 個に減る。容量はほぼ同じ（161 MB と 165 MB）。

### 検出力

違反をわざと入れたファイルで、ESLint と Oxlint の結果を比べた。

- ESLint の指摘 30 件のうち、26 件は Oxlint も見つけた。`any` の伝播、待っていない Promise、hooks の 2 ルール、`type` の強制、`_` で始まる変数の除外は、今の設定どおりに働く。
- 型エラーは、TypeScript 6 と 7 で同じ 3 件が出て、終了コードも同じだった。
- 今のコードへの指摘は、自動変換の設定では 0 件。

抜けた 4 件は次のとおり。

| ルール | 抜ける理由 | 対処 |
|---|---|---|
| `no-unnecessary-condition` | Oxlint では試験中（nursery）なので、自動変換が飛ばす | 手で足せば、同じ違反を見つけた |
| `prefer-optional-chain` | 同上 | 同上。今のコードで 1 件増える（後述） |
| `no-useless-assignment` | 同上 | 手で足せば、同じ違反を見つけた |
| `vitest/unbound-method`（テストだけ） | 型情報が要るので Oxlint では作れない、と移行ツールが表示する | テストでも `typescript/unbound-method` を有効にする。今のテストへの指摘は 0 件 |

移行ツールは、ほかに 3 つのルールも飛ばしたと表示する。どれも影響はない。`no-dupe-args` と `no-octal` は strict mode では不要。`no-undef` が今効いているのは `.mjs` だけで、その唯一のファイル `eslint.config.mjs` は消える。

- `prefer-optional-chain` は `src/useStories.ts:61` の `loaded !== null && loaded.tabId === tabId` を指摘する。ESLint は指摘しない。`loaded?.tabId === tabId` に書き換えても、動きは変わらない。
- `typescript/unbound-method` は、`expect(a.m).toBeDefined()` のような書き方も指摘する。`vitest/unbound-method` はこれを許すので、テストの書き方によっては邪魔になる。
- tsgolint にない型情報つきのルールは `naming-convention` と `prefer-destructuring` の 2 つ（[tsgolint][tsgolint]）。今の設定では使っていない。

### 整形の差分

今と同じ対象に Oxfmt をかけると、変わるのは `src/index.css` の `font-family` 1 か所だけだった（複数行が 1 行になる）。TypeScript、JSON、HTML は変わらない。

## 懸念点

### `node_modules` まで lint する

Oxlint は `node_modules` を既定では除外せず、`.gitignore` を見て除外する（[Ignore files][ignore]）。このリポジトリの `.gitignore` はルートにあり、コンテナには `frontend/` だけが見えている。自動変換の設定のまま `.gitignore` のない場所で実行すると、`node_modules` への指摘が 6 MB 分出た。

`ignorePatterns` に `node_modules/**` を足すと直る。

### 安定性

- Oxlint は、型情報を使うルール、nursery のルール、JS プラグインを semver の対象外にしている。マイナーやパッチの更新でも動きが変わりうる。[Versioning][versioning]
- 型情報つきの lint は 2026-07-22 に安定版になった。[発表][ta-stable]
- Oxfmt は 0.x。実際のコードの約 96% で Prettier と完全に一致し、残りは意図した違いとして記録している。[Beyond Prettier][beyond]

判断: 今と同じくバージョンを固定しておけば、勝手には変わらない。npm のパッケージは Dependabot の対象外なので、上げるときは手で上げ、チェックの結果と整形の差分を見る。

### TypeScript 7 と typescript-eslint

- typescript-eslint が対応するのは TypeScript 6.1 未満で、`typescript` として 6 以前を入れておく必要がある。[Dependency Versions][tses]
- ESLint を残したまま TypeScript 7 を使う方法もある。型チェック用に並べて入れる方法（[TypeScript 7.0][ts70]）と、lint でも 7.1 を使う実験的な設定（[typescript-eslint のブログ][tses-ts7]）。
- ただし後者は、今のところ速くならないと公式が書いている。lint を速くするには Oxlint への移行が要る。

### エディター

TypeScript 7 は、エディター側の対応も要る。VS Code には専用の拡張があり、本体への組み込みも予告されていた（[TypeScript 7.0][ts70]）。今の VS Code に入っているかは確かめていない。Oxlint と Oxfmt の拡張も入れ替えになる。リポジトリにエディターの設定はないので、影響するのは各自の環境だけ。

### 移行しても変わらないこと

- `vite build` とテストの時間
- `tsconfig*.json`。TypeScript 7 で消えた設定（`baseUrl` など）は使っていないので、書き換えなしで通った

## 必要な作業

### PR 1: Oxfmt

1. `oxfmt` を固定バージョンで入れ、`npx oxfmt --migrate=prettier` で `.oxfmtrc.json` を作る
2. `format` と `format:check` を `oxfmt` と `oxfmt --check` に変える。対象の指定は今のまま残す（引数なしだと対象が広がる）
3. `npm run format` を実行する（`src/index.css` が変わる）
4. `prettier` と `.prettierrc.json` を消す。`eslint-config-prettier` は PR 2 まで残す
5. README の「テスト・チェック」を直す

### PR 2: Oxlint と TypeScript 7

1. `oxlint` と `oxlint-tsgolint` を固定バージョンで入れ、`npx @oxlint/migrate --type-aware` で設定を作る
2. 設定を手で直す
   - `ignorePatterns` に `node_modules/**` を足す
   - 抜けた 3 ルールを足し、テストで `typescript/unbound-method` を有効にする
   - `eslint.config.mjs` にある理由のコメントを移す（自動変換で消える）。`.oxlintrc.json` に `//` のコメントを書いても、Oxlint と Oxfmt の両方が通った
   - 重複した `overrides` をまとめる
3. `src/useStories.ts:61` を直す
4. `lint` を `oxlint . --max-warnings 0` に変える
5. ESLint 関係の 6 パッケージと `eslint.config.mjs` を消す
6. `typescript` を 7.1.2 に上げる。`typecheck` と `build` の `tsc -b` は変えない。5 より先に上げると、typescript-eslint の対応範囲から外れて npm が警告を出す
7. `npm run format` を実行する（作った `.oxlintrc.json` は、そのままだと `format:check` で落ちる）
8. わざと違反を入れて、検出されることを確かめる
9. README の「テスト・チェック」を直す

ワークフローと Dockerfile の変更は要らない。どちらの PR も `frontend/` を変えるので、マージすると AWS へのデプロイが走る。PR 2 では、デプロイのビルドで使う `tsc` も変わる。

どちらの PR でも、取り込んだあとに `frontend` のコンテナを起動し直す（起動時に `npm install` が走る）か、`docker compose run --rm --no-deps frontend npm install` を実行する。コンテナの `node_modules` は名前付きボリュームにあり、前の中身が残るため。

## 見送ったもの

- **`oxlint --type-check` で `tsc` を兼ねる**：1 回にまとめられるが、lint しないファイルの型エラーは出ず、公式も `tsc` の別実行を案内している（[Type-Aware Linting][typeaware]）。`tsc` は 0.2 秒ほどなので、分けたままでよい。
- **tsrs**：TypeScript 7 の Rust 版で、tsgolint の代わりに使える（[発表][tsrs]）。7.1.0 が出たのは 2026-12-18 で、まだ新しい。今の規模では tsgolint でも lint が 0.4 秒かからないので、急ぐ理由がない。

[ts70]: https://devblogs.microsoft.com/typescript/announcing-typescript-7-0/
[tsgolint]: https://github.com/oxc-project/tsgolint/blob/main/README.md
[ignore]: https://oxc.rs/docs/guide/usage/linter/ignore-files
[versioning]: https://oxc.rs/docs/guide/usage/linter/versioning
[ta-stable]: https://oxc.rs/blog/2026-07-22-type-aware-linting-stable
[typeaware]: https://oxc.rs/docs/guide/usage/linter/type-aware
[beyond]: https://oxc.rs/docs/guide/usage/formatter/beyond-prettier
[tses]: https://typescript-eslint.io/users/dependency-versions/
[tses-ts7]: https://typescript-eslint.io/blog/native-typescript-backends
[tsrs]: https://oxc.rs/blog/2026-11-17-faster-type-aware-linting-with-tsrs

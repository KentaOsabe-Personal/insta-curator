# insta-curator

Instagram で自分が選んだアカウントの投稿だけを集めて見る、個人用のツール。ふだんは AWS で使うときだけ動かし（データは AWS のものが正）、ローカルの compose は開発用の別データ。構成・起動方法・API は `README.md` を参照。

## 作業ルール

- ユーザーへの回答・質問・進捗報告はすべて日本語で書く（コード、コマンド、識別子はそのまま）
- ブランチは `main` から切り、PR も `main` 宛てに出す。`main` へ直接コミットしない
- `main` へのマージは、そのまま AWS へのデプロイになる（`.github/workflows/deploy.yml`）
- 仕様、チケット、ADR、用語集、コミットメッセージ、PR 本文は日本語で書く
- `.env` はコミットしない。秘密情報は `.env.example` にダミー値だけを書く
- ローカルの compose には認証がないので、ポートは `127.0.0.1` にだけ公開する設定を変えない（AWS の上での公開は `docs/adr/0002-publish-on-aws-with-basic-auth.md` を参照）

## テスト・チェック

変更後は、触った側のチェックを実行する。

```bash
docker compose run --rm backend sh -c "DJANGO_SETTINGS_MODULE=config.test_settings python manage.py test --noinput && ruff check . && ruff format --check ."
```

```bash
docker compose run --rm --no-deps frontend sh -c "npm test && npm run check"
```

バックエンドのテストは MySQL（`db` のコンテナ）の上で動く。テスト用 DB を作れないと言われたら、README の「テスト・チェック」にある権限の付け方を見る。

PR では GitHub Actions（`.github/workflows/ci-*.yml`）が同じチェックを、変わったフォルダの分だけ実行する。ドラフトの PR では動かず、ready にしたときに動く。ドラフトのあいだは手元でチェックを実行する。

## Agent skills

### Issue tracker

issue は GitHub Issues（`KentaOsabe-Personal/insta-curator`）で管理し、`gh` CLI で操作する。See `docs/agents/issue-tracker.md`.

### Triage labels

デフォルトの 5 ラベル（`needs-triage` / `needs-info` / `ready-for-agent` / `ready-for-human` / `wontfix`）を、スキルに出てくる名前のまま使う。

### Domain docs

コードを調べる前に、`GLOSSARY.md` と、`docs/adr/` のうち触る範囲に関わるものを読む。Issue、PR、テスト名の用語は `GLOSSARY.md` に合わせる。ADR と食い違う案を出すときは、どの ADR と食い違うかを書く。

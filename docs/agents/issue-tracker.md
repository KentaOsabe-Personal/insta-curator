# 課題管理: GitHub Issues

仕様とチケットは GitHub Issues に置き、`gh` で操作する。リポジトリは public なので、本文とコメントは誰でも読める。トークンや AWS のアカウント ID は伏せて書く。

## 読む・作る

- **読む**: `gh issue view <番号> --json number,title,body,labels,comments`
- **作る**: 本文を一時ファイルに書き、`gh issue create --title "..." --label <ラベル> --body-file <ファイル>`
- **親子**: 作るときに `--parent <親>`。あとからなら `gh issue edit <親> --add-sub-issue <子>`
- **依存**: 作るときに `--blocked-by <番号>,<番号>`。あとからなら `gh issue edit <子> --add-blocked-by <番号>`
- **着手できるか**: `gh api repos/{owner}/{repo}/issues/<番号> --jq .issue_dependencies_summary.blocked_by` が 0 なら着手できる（`gh issue view --json blockedBy` は、閉じた Issue も返す）

## 閉じる

- **PR で終わるもの**: PR の本文に `Closes #<番号>` を Issue ごとに書き、`main` へのマージで閉じる。仕様の Issue は、最後のチケットを終える PR で一緒に閉じる
- **PR にならないもの**: 結果を `gh issue comment` で残してから `gh issue close` する

## PRs as a request surface: no

`/triage` の対象は Issue だけ。

## Wayfinding operations

`/wayfinder` が使う。地図は `wayfinder:map` ラベルの Issue、チケットはそのサブ Issue にする。

- **ラベル**: `wayfinder:map` と `wayfinder:<research|prototype|grilling|task>` は、まだリポジトリにない。初めて使うときに `gh label create` で作る
- **frontier**: 地図のサブ Issue（`gh api repos/{owner}/{repo}/issues/<地図>/sub_issues`）のうち、開いていて、着手できて担当者がいないもの。地図に並んだ順に取る
- **claim**: 作業の前に `gh issue edit <番号> --add-assignee @me`
- **resolve**: 答えをコメントして閉じ、地図の「Decisions so far」に要点とリンクを足す

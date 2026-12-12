#!/bin/sh
# terraform の失敗のログから、public の Actions のログに出してよいことだけを出す（.github/workflows/toggle-app.yml）。
# - 失敗したリソースのアドレス（コードの名前。例：aws_lb.main[0]）
# - 足りない権限の名前（例：ecs:RunTask）
# - state のロック
# エラーの本文には、バケット名、CloudFront のドメイン、ARN が入るので出さない。
# 使い方：terraform-failure-hint.sh <ログのファイル>
set -u
log="$1"

addresses="$(sed -n 's/^  with \([^ ]*\),$/\1/p' "$log" | sort -u)"
if [ -n "$addresses" ]; then
  echo "失敗したリソース："
  printf '%s\n' "$addresses" | sed 's/^/  /'
fi

# terraform はエラーの本文を 78 桁で折り返すので、行をつないでから探す（「perform:」と権限の名前が別の行になることがある）
actions="$(tr '\n' ' ' < "$log" | grep -o 'not authorized to perform:[[:space:]]*[A-Za-z0-9:*-]*' \
  | sed 's/^not authorized to perform:[[:space:]]*//' | sort -u)"
if [ -n "$actions" ]; then
  echo "足りない権限（infra/bootstrap/github_oidc.tf に足して、手元で apply する）："
  printf '%s\n' "$actions" | sed 's/^/  /'
fi

if grep -q 'Error acquiring the state lock' "$log"; then
  echo "state がロックされている。ほかの apply が終わるのを待つ。終わっているのに残っていたら、手元で terraform force-unlock する（infra/app/README.md）"
fi

echo "詳しくは、手元で同じ enabled の値で terraform plan を実行して確かめる"

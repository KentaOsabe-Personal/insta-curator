#!/bin/bash
# 起動しているアプリを「使っていない」ので止めるかを判断する（自動停止。.github/workflows/auto-stop.yml と toggle-app.yml）。
# 判断はこの 1 か所にだけ書き、確認のワークフローと、起動・停止のワークフローの自動停止の両方で使う。
#
# 1. ALB が無い、または ECS サービスが無い → stopped（止めている。CloudWatch は読まない）
# 2. ECS サービスを作ってから 60 分たっていない → grace（止めない）
# 3. ALB の RequestCount（ヘルスチェックは含まない）の直近 60 分の合計が 1 以上 → in_use（止めない）
# 4. 0（データポイントが無いときも 0）→ idle（止める）
#
# 出力：判断の結果の 1 行を標準出力に出し、GITHUB_OUTPUT があれば decision=<上の値> を書く。
# AWS の呼び出しが失敗したら、エラーのコードだけを出して 1 で終わる。
#
# このリポジトリは public なので、Actions のログは誰でも読める。ALB の ARN（アカウント ID を含む）、
# メトリクスのディメンション、AWS のエラーの本文（引き受けたロールの ARN を含む）は出さない。set -x も使わない。
# 日時の計算は GNU date（ubuntu のランナー）に合わせてある。
set -u

# infra/app の var.name（ALB とクラスターの名前）と、ECS サービスの名前（ecs.tf の backend_service_name）。
# クラスターの名前は、呼び出し側のジョブの env に ECS_CLUSTER があればそれを使い（toggle-app.yml）、無ければ var.name にする（auto-stop.yml）
APP_NAME="insta-curator"
ECS_CLUSTER="${ECS_CLUSTER:-$APP_NAME}"
ECS_SERVICE="${APP_NAME}-backend"
WINDOW_MINUTES=60

err="$(mktemp)"
trap 'rm -f "$err"' EXIT

# 失敗したときは、エラーのコード（例：AccessDenied）だけを出す
fail() {
  code="$(sed -n 's/.*An error occurred (\([A-Za-z0-9.]*\)).*/\1/p' "$err" | head -n 1)"
  echo "::error::$1（${code:-不明なエラー}）"
  exit 1
}

decide() {
  echo "$2"
  if [ -n "${GITHUB_OUTPUT:-}" ]; then
    echo "decision=$1" >> "$GITHUB_OUTPUT"
  fi
  exit 0
}

# ALB は起動のたびに作り直されて ID が変わるので、名前で探す。--names は無いときにエラーになるので使わない
alb_arn="$(aws elbv2 describe-load-balancers \
  --query "LoadBalancers[?LoadBalancerName=='${APP_NAME}'].LoadBalancerArn | [0]" \
  --output text 2> "$err")" || fail "ALB を探せなかった"
if [ -z "$alb_arn" ] || [ "$alb_arn" = "None" ]; then
  decide stopped "止めている（ALB が無い）"
fi

# 消した直後のサービスは INACTIVE や DRAINING で残るので、ACTIVE のものだけを見る
created_at="$(aws ecs describe-services --cluster "$ECS_CLUSTER" --services "$ECS_SERVICE" \
  --query "services[?status=='ACTIVE'] | [0].createdAt" \
  --output text 2> "$err")" || fail "ECS サービスを探せなかった"
if [ -z "$created_at" ] || [ "$created_at" = "None" ]; then
  decide stopped "止めている（ECS サービスが無い）"
fi

created_epoch="$(date -d "$created_at" +%s)" || {
  echo "::error::ECS サービスを作った時刻を読めなかった"
  exit 1
}
age_minutes=$((($(date +%s) - created_epoch) / 60))
if [ "$age_minutes" -lt "$WINDOW_MINUTES" ]; then
  decide grace "起動して ${WINDOW_MINUTES} 分たっていない（${age_minutes} 分）ので止めない"
fi

# ディメンションは ARN の loadbalancer/ より後ろ（app/<名前>/<ID>）
dimension="${alb_arn#*:loadbalancer/}"
count="$(aws cloudwatch get-metric-statistics \
  --namespace AWS/ApplicationELB --metric-name RequestCount \
  --dimensions "Name=LoadBalancer,Value=${dimension}" \
  --start-time "$(date -u -d "-${WINDOW_MINUTES} minutes" +%Y-%m-%dT%H:%M:%SZ)" \
  --end-time "$(date -u +%Y-%m-%dT%H:%M:%SZ)" \
  --period 60 --statistics Sum \
  --query 'sum(Datapoints[].Sum)' \
  --output text 2> "$err")" || fail "ALB のリクエストの数を読めなかった"
# 合計は 12.0 のような小数で返る。データポイントが無いときは 0（sum([]) は 0）。
# 数でないものが返ったら、止めてよいか分からないので失敗にする
count="${count%.*}"
case "$count" in
  '' | *[!0-9]*)
    echo "::error::ALB のリクエストの数が数で返らなかった"
    exit 1
    ;;
esac

if [ "$count" -gt 0 ]; then
  decide in_use "直近 ${WINDOW_MINUTES} 分に ${count} 件のリクエストがあるので止めない"
fi
decide idle "${WINDOW_MINUTES} 分使っていないので止める"

# 秘密情報は SSM Parameter Store に置き、ECS のタスク定義から環境変数として渡す（ステップ 5）。
# パラメータの名前の末尾は、バックエンドが読む環境変数の名前に合わせる。
#
# どの値も value_wo（write-only）で書くので、Terraform の state には残らない。
# - MYSQL_PASSWORD と DJANGO_SECRET_KEY：最初の apply で Terraform がランダムに作る
# - IG_USER_ID、IG_ACCESS_TOKEN、ANTHROPIC_API_KEY：仮の値で作り、本当の値は CLI で上書きする（README.md）
#   上書きしても value_wo_version が変わらない限り、Terraform は値を書き戻さない。

locals {
  ssm_prefix = "/${var.name}"

  # MYSQL_PASSWORD を変えるときは、この数字を上げる（Aurora と SSM の両方に新しい値が入る）
  mysql_password_version = 1

  manual_secret_names = toset(["IG_USER_ID", "IG_ACCESS_TOKEN", "ANTHROPIC_API_KEY"])
}

# ephemeral の値は state にも plan にも残らない。同じ apply の中では、同じ値が Aurora と SSM に渡る。
# Aurora のマスターパスワードに使えない文字（/、"、@、空白）を避けるため、記号は使わない。
ephemeral "random_password" "mysql" {
  length  = 40
  special = false
}

ephemeral "random_password" "django_secret_key" {
  length  = 64
  special = false
}

resource "aws_ssm_parameter" "mysql_password" {
  name             = "${local.ssm_prefix}/MYSQL_PASSWORD"
  type             = "SecureString"
  value_wo         = ephemeral.random_password.mysql.result
  value_wo_version = local.mysql_password_version

  # Aurora を作れてから書く。先に SSM だけが書かれて Aurora の作成が失敗すると、やり直しの apply では
  # 別のランダムな値で Aurora が作られ、SSM の値と食い違う。
  depends_on = [aws_rds_cluster.main]
}

resource "aws_ssm_parameter" "django_secret_key" {
  name             = "${local.ssm_prefix}/DJANGO_SECRET_KEY"
  type             = "SecureString"
  value_wo         = ephemeral.random_password.django_secret_key.result
  value_wo_version = 1
}

resource "aws_ssm_parameter" "manual" {
  for_each = local.manual_secret_names

  name             = "${local.ssm_prefix}/${each.key}"
  type             = "SecureString"
  value_wo         = "set-with-aws-ssm-put-parameter"
  value_wo_version = 1
}

# バックエンドを ECS Fargate で動かすための常設の部分。どれも置いておくだけなら費用はかからない。
# - クラスター：止めている間も名前が変わらないので、デプロイと migrate の単発タスクが同じ名前で指せる
# - タスク定義と IAM のロール：Actions のロールに IAM のロールを作る権限を持たせないため、手元の apply で作る
# - ALB のセキュリティグループ：ALB を消した直後は ENI が残っていて SG を消せないことがあり、停止が失敗するため
# 使うときだけ作るもの（ALB、ECS サービス）は on_demand.tf。

locals {
  backend_container_name = "backend"
  backend_port           = 8000
  # デプロイのワークフロー（.github/workflows/deploy.yml）も、この名前でサービスを探す
  backend_service_name = "${var.name}-backend"
}

resource "aws_ecs_cluster" "main" {
  name = var.name
}

# ---- IAM ----

data "aws_iam_policy_document" "ecs_tasks_assume" {
  statement {
    actions = ["sts:AssumeRole"]

    principals {
      type        = "Service"
      identifiers = ["ecs-tasks.amazonaws.com"]
    }
  }
}

# タスクの実行ロール：ECS がイメージを取り、ログを書き、SSM の秘密情報を読むときに使う。
# SSM の値は既定の AWS マネージドキー（aws/ssm）で暗号化しているので、kms:Decrypt はいらない。
resource "aws_iam_role" "ecs_execution" {
  name               = "${var.name}-ecs-execution"
  description        = "ECS pulls the backend image, writes logs and reads SSM parameters"
  assume_role_policy = data.aws_iam_policy_document.ecs_tasks_assume.json
}

resource "aws_iam_role_policy_attachment" "ecs_execution" {
  role       = aws_iam_role.ecs_execution.name
  policy_arn = "arn:aws:iam::aws:policy/service-role/AmazonECSTaskExecutionRolePolicy"
}

data "aws_iam_policy_document" "ecs_execution_ssm" {
  statement {
    sid     = "ReadSecrets"
    actions = ["ssm:GetParameters"]
    resources = concat(
      [aws_ssm_parameter.mysql_password.arn, aws_ssm_parameter.django_secret_key.arn],
      [for p in aws_ssm_parameter.manual : p.arn],
    )
  }
}

resource "aws_iam_role_policy" "ecs_execution_ssm" {
  name   = "read-secrets"
  role   = aws_iam_role.ecs_execution.id
  policy = data.aws_iam_policy_document.ecs_execution_ssm.json
}

# タスクロール：アプリ（boto3）が保存画像のバケットを読み書きするときに使う。
# ListBucket がないと、無い画像の読み出しが 404 ではなく 403 になり、API が 500 を返す。
resource "aws_iam_role" "ecs_task" {
  name               = "${var.name}-ecs-task"
  description        = "The backend reads and writes the saved images bucket"
  assume_role_policy = data.aws_iam_policy_document.ecs_tasks_assume.json
}

data "aws_iam_policy_document" "ecs_task" {
  statement {
    sid       = "ListSavedImages"
    actions   = ["s3:ListBucket"]
    resources = [aws_s3_bucket.saved_images.arn]
  }

  statement {
    sid = "ReadWriteSavedImages"
    actions = [
      "s3:GetObject",
      "s3:PutObject",
      "s3:DeleteObject",
    ]
    resources = ["${aws_s3_bucket.saved_images.arn}/*"]
  }
}

resource "aws_iam_role_policy" "ecs_task" {
  name   = "saved-images"
  role   = aws_iam_role.ecs_task.id
  policy = data.aws_iam_policy_document.ecs_task.json
}

# ---- タスク定義 ----

# イメージは latest。デプロイ（.github/workflows/deploy.yml）が latest を上書きし、
# 次に起動したタスク（起動中ならデプロイがサービスを更新する）がそれを使う。
resource "aws_ecs_task_definition" "backend" {
  family                   = "${var.name}-backend"
  requires_compatibilities = ["FARGATE"]
  network_mode             = "awsvpc"
  cpu                      = "512"
  memory                   = "1024"
  execution_role_arn       = aws_iam_role.ecs_execution.arn
  task_role_arn            = aws_iam_role.ecs_task.arn

  runtime_platform {
    operating_system_family = "LINUX"
    cpu_architecture        = "ARM64"
  }

  container_definitions = jsonencode([
    {
      name      = local.backend_container_name
      image     = "${aws_ecr_repository.backend.repository_url}:latest"
      essential = true

      portMappings = [
        { containerPort = local.backend_port, protocol = "tcp" },
      ]

      # CloudFront は閲覧者の Host（xxxx.cloudfront.net）をそのまま渡す（AllViewer のオリジンリクエストポリシー）。
      # ALB のヘルスチェックは Host がタスクの IP になるが、Host を確かめる前にミドルウェアが答える。
      environment = [
        { name = "DJANGO_ALLOWED_HOSTS", value = aws_cloudfront_distribution.main.domain_name },
        { name = "MYSQL_HOST", value = aws_rds_cluster.main.endpoint },
        { name = "MYSQL_PORT", value = tostring(aws_rds_cluster.main.port) },
        { name = "MYSQL_DATABASE", value = aws_rds_cluster.main.database_name },
        { name = "MYSQL_USER", value = aws_rds_cluster.main.master_username },
        { name = "SAVED_IMAGES_BUCKET", value = aws_s3_bucket.saved_images.bucket },
        { name = "AWS_REGION", value = var.region },
      ]

      # 環境変数の名前は、パラメータの名前の末尾と同じ（secrets.tf）
      secrets = [
        for p in concat(
          [aws_ssm_parameter.mysql_password, aws_ssm_parameter.django_secret_key],
          values(aws_ssm_parameter.manual),
        ) : { name = basename(p.name), valueFrom = p.arn }
      ]

      logConfiguration = {
        logDriver = "awslogs"
        options = {
          awslogs-group         = aws_cloudwatch_log_group.backend.name
          awslogs-region        = var.region
          awslogs-stream-prefix = "backend"
        }
      }
    },
  ])
}

# ---- セキュリティグループ ----

# CloudFront のオリジン向けの IP（マネージドプレフィックスリスト）からだけ受ける。
# このリストは SG のルールの数を多く使う（既定の上限は 1 つの SG あたり 60）ので、ルールはこの 1 つだけにする。
data "aws_ec2_managed_prefix_list" "cloudfront_origin_facing" {
  name = "com.amazonaws.global.cloudfront.origin-facing"
}

resource "aws_security_group" "alb" {
  name        = "${var.name}-alb"
  description = "ALB, reachable only from CloudFront"
  vpc_id      = aws_vpc.main.id

  tags = { Name = "${var.name}-alb" }
}

# ドメインを取らないので ALB に合う証明書がなく、CloudFront から ALB へは HTTP で送る
resource "aws_vpc_security_group_ingress_rule" "alb_from_cloudfront" {
  security_group_id = aws_security_group.alb.id
  description       = "HTTP from CloudFront origin-facing servers"
  ip_protocol       = "tcp"
  from_port         = 80
  to_port           = 80
  prefix_list_id    = data.aws_ec2_managed_prefix_list.cloudfront_origin_facing.id
}

resource "aws_vpc_security_group_egress_rule" "alb_to_task" {
  security_group_id            = aws_security_group.alb.id
  description                  = "Requests and health checks to the ECS tasks"
  ip_protocol                  = "tcp"
  from_port                    = local.backend_port
  to_port                      = local.backend_port
  referenced_security_group_id = aws_security_group.task.id
}

resource "aws_vpc_security_group_ingress_rule" "task_from_alb" {
  security_group_id            = aws_security_group.task.id
  description                  = "Backend from the ALB"
  ip_protocol                  = "tcp"
  from_port                    = local.backend_port
  to_port                      = local.backend_port
  referenced_security_group_id = aws_security_group.alb.id
}

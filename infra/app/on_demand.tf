# 使うときだけ作るもの。変数 enabled で作る・消す（起動：enabled=true、停止：enabled=false）。
# - ALB（ターゲットグループ、リスナー、リスナールール）
# - ECS サービス（タスク 1 つ）
# - CloudFront の /api/* のオリジンとビヘイビア（cloudfront.tf の dynamic ブロック）
# - CloudFront が ALB に付ける秘密のヘッダーの値（起動のたびに作り直す）
# どれも消したあとに何も残らない。データ（Aurora、保存画像のバケット）は常設の側にある。

locals {
  on = var.enabled ? 1 : 0

  # CloudFront がオリジンに付けるヘッダー。ALB のリスナールールで確かめ、ほかの CloudFront の
  # ディストリビューションから ALB に届いた通信を弾く（SG のプレフィックスリストは CloudFront 全体のもの）
  origin_verify_header = "X-Origin-Verify"
}

# 値は state に残る（CloudFront のオリジンの設定とリスナールールに書くため、write-only にできない）。
# CloudFront から ALB への HTTP にも平文で流れる。SG で CloudFront からしか受けないうえでの、2 つ目の守りなので、
# 起動のたびに作り直すことで足りるとする。
resource "random_password" "origin_verify" {
  count = local.on

  length  = 40
  special = false
}

# ---- ALB ----

resource "aws_lb" "main" {
  count = local.on

  name               = var.name
  load_balancer_type = "application"
  internal           = false
  subnets            = aws_subnet.public[*].id
  security_groups    = [aws_security_group.alb.id]

  # CloudFront のオリジンの応答タイムアウト（cloudfront.tf の 120 秒）より長くする。短いと ALB が先に切る。
  # gunicorn の keep-alive（backend/Dockerfile）は、これより長くしてある
  idle_timeout               = 180
  drop_invalid_header_fields = true
}

resource "aws_lb_target_group" "backend" {
  count = local.on

  name        = "${var.name}-backend"
  vpc_id      = aws_vpc.main.id
  target_type = "ip"
  protocol    = "HTTP"
  port        = local.backend_port

  # 停止のときに待たない（停止では ALB ごと消す）
  deregistration_delay = 5

  # /api/health は DB に触らず、Host を確かめる前に答える（backend/health/middleware.py）
  health_check {
    path                = "/api/health"
    matcher             = "200"
    interval            = 15
    timeout             = 5
    healthy_threshold   = 2
    unhealthy_threshold = 3
  }
}

# 秘密のヘッダーが無いリクエストは 403 を返す
resource "aws_lb_listener" "http" {
  count = local.on

  load_balancer_arn = aws_lb.main[0].arn
  port              = 80
  # ドメインを取らず、ALB に合う証明書がないので HTTP で受ける（cloudfront.tf の custom_origin_config を参照）
  # nosemgrep: terraform.aws.security.insecure-load-balancer-tls-version.insecure-load-balancer-tls-version
  protocol = "HTTP"

  default_action {
    type = "fixed-response"

    fixed_response {
      content_type = "text/plain"
      message_body = "Forbidden"
      status_code  = "403"
    }
  }
}

resource "aws_lb_listener_rule" "from_cloudfront" {
  count = local.on

  listener_arn = aws_lb_listener.http[0].arn
  priority     = 1

  condition {
    http_header {
      http_header_name = local.origin_verify_header
      values           = [random_password.origin_verify[0].result]
    }
  }

  action {
    type             = "forward"
    target_group_arn = aws_lb_target_group.backend[0].arn
  }
}

# ---- ECS サービス ----

resource "aws_ecs_service" "backend" {
  count = local.on

  name            = local.backend_service_name
  cluster         = aws_ecs_cluster.main.id
  task_definition = aws_ecs_task_definition.backend.arn
  desired_count   = 1
  launch_type     = "FARGATE"

  # NAT Gateway を使わないので、パブリックサブネットに置いてパブリック IP を付ける。
  # 受けるのは ALB からだけ（vpc.tf と ecs.tf のセキュリティグループ）
  network_configuration {
    subnets          = aws_subnet.public[*].id
    security_groups  = [aws_security_group.task.id]
    assign_public_ip = true
  }

  load_balancer {
    target_group_arn = aws_lb_target_group.backend[0].arn
    container_name   = local.backend_container_name
    container_port   = local.backend_port
  }

  health_check_grace_period_seconds = 60

  # 起動できないイメージのときに、タスクを作り直し続けずに失敗させる
  deployment_circuit_breaker {
    enable   = true
    rollback = true
  }

  # タスクがヘルスチェックに通るまで apply を終えない（apply が終われば API が使える）
  wait_for_steady_state = true
  # 停止のとき、タスクを 0 にしてから消すのを待たない（ALB ごと消すので）
  force_delete = true

  # ターゲットグループが ALB に付いてからでないと作れない
  depends_on = [aws_lb_listener_rule.from_cloudfront]
}

# NAT Gateway は使わない（月 約 $45）。Fargate のタスクはパブリックサブネットに置いてパブリック IP を付け、
# 外への通信（Graph API、Anthropic、Instagram の CDN、ECR、SSM）はそこから出す。
# Aurora は DB 用のプライベートサブネットに置く（インターネットへの経路は無い）。

data "aws_availability_zones" "available" {
  state = "available"
}

locals {
  azs = slice(data.aws_availability_zones.available.names, 0, 2)
}

resource "aws_vpc" "main" {
  cidr_block           = "10.20.0.0/16"
  enable_dns_support   = true
  enable_dns_hostnames = true

  tags = { Name = var.name }
}

resource "aws_internet_gateway" "main" {
  vpc_id = aws_vpc.main.id

  tags = { Name = var.name }
}

resource "aws_subnet" "public" {
  count = length(local.azs)

  vpc_id            = aws_vpc.main.id
  availability_zone = local.azs[count.index]
  cidr_block        = cidrsubnet(aws_vpc.main.cidr_block, 8, count.index)

  tags = { Name = "${var.name}-public-${local.azs[count.index]}" }
}

resource "aws_subnet" "db" {
  count = length(local.azs)

  vpc_id            = aws_vpc.main.id
  availability_zone = local.azs[count.index]
  cidr_block        = cidrsubnet(aws_vpc.main.cidr_block, 8, 10 + count.index)

  tags = { Name = "${var.name}-db-${local.azs[count.index]}" }
}

resource "aws_route_table" "public" {
  vpc_id = aws_vpc.main.id

  route {
    cidr_block = "0.0.0.0/0"
    gateway_id = aws_internet_gateway.main.id
  }

  tags = { Name = "${var.name}-public" }
}

resource "aws_route_table_association" "public" {
  count = length(aws_subnet.public)

  subnet_id      = aws_subnet.public[count.index].id
  route_table_id = aws_route_table.public.id
}

# DB 用のサブネットは VPC の中だけ（local の経路だけ）
resource "aws_route_table" "db" {
  vpc_id = aws_vpc.main.id

  tags = { Name = "${var.name}-db" }
}

resource "aws_route_table_association" "db" {
  count = length(aws_subnet.db)

  subnet_id      = aws_subnet.db[count.index].id
  route_table_id = aws_route_table.db.id
}

# タスクから保存画像の S3 への通信を、インターネットに出さない（ゲートウェイエンドポイントは無料）。
# タスクはパブリックサブネットに置くので、パブリックのルートテーブルに付ける。
resource "aws_vpc_endpoint" "s3" {
  vpc_id            = aws_vpc.main.id
  service_name      = "com.amazonaws.${var.region}.s3"
  vpc_endpoint_type = "Gateway"
  route_table_ids   = [aws_route_table.public.id]

  tags = { Name = "${var.name}-s3" }
}

# ECS のタスクのセキュリティグループ。Aurora が参照するので常設にする。
# ALB からの受信のルールは ecs.tf（ALB のセキュリティグループと一緒に常設）。
resource "aws_security_group" "task" {
  name        = "${var.name}-task"
  description = "ECS tasks of the backend"
  vpc_id      = aws_vpc.main.id

  tags = { Name = "${var.name}-task" }
}

resource "aws_vpc_security_group_egress_rule" "task_all" {
  security_group_id = aws_security_group.task.id
  description       = "Graph API, Anthropic, Instagram CDN, ECR, SSM, S3, Aurora"
  ip_protocol       = "-1"
  cidr_ipv4         = "0.0.0.0/0"
}

resource "aws_security_group" "aurora" {
  name        = "${var.name}-aurora"
  description = "Aurora, reachable only from the ECS tasks"
  vpc_id      = aws_vpc.main.id

  tags = { Name = "${var.name}-aurora" }
}

resource "aws_vpc_security_group_ingress_rule" "aurora_from_task" {
  security_group_id            = aws_security_group.aurora.id
  description                  = "MySQL from the ECS tasks"
  ip_protocol                  = "tcp"
  from_port                    = 3306
  to_port                      = 3306
  referenced_security_group_id = aws_security_group.task.id
}

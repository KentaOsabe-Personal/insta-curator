# Aurora MySQL Serverless v2。最小 0 ACU で、接続が無くなって 300 秒たつと止まる（コンピュートの課金が止まる）。
# 0 ACU の自動停止は Aurora MySQL 8.4.10 以上で使える。
# AWS のデータだけを正とするので、消せない設定（deletion_protection）にし、消すときは最後のスナップショットを残す。

resource "aws_db_subnet_group" "aurora" {
  name       = var.name
  subnet_ids = aws_subnet.db[*].id
}

resource "aws_rds_cluster" "main" {
  cluster_identifier = var.name
  engine             = "aurora-mysql"
  engine_mode        = "provisioned"
  # バージョンはコードで上げる（インスタンスの auto_minor_version_upgrade は切ってある）
  engine_version = "8.4.mysql_aurora.8.4.12"

  database_name   = "insta_curator"
  master_username = "insta_curator"
  # パスワードは state に残さない（secrets.tf）
  master_password_wo         = ephemeral.random_password.mysql.result
  master_password_wo_version = local.mysql_password_version

  db_subnet_group_name   = aws_db_subnet_group.aurora.name
  vpc_security_group_ids = [aws_security_group.aurora.id]
  storage_encrypted      = true

  backup_retention_period = 1
  # バックアップは 03:00〜04:00、メンテナンスは日曜の 04:30〜05:30（日本時間）。2 つは重ねられない
  preferred_backup_window      = "18:00-19:00"
  preferred_maintenance_window = "sun:19:30-sun:20:30"
  copy_tags_to_snapshot        = true

  deletion_protection       = true
  skip_final_snapshot       = false
  final_snapshot_identifier = "${var.name}-final"

  serverlessv2_scaling_configuration {
    min_capacity             = 0
    max_capacity             = 2
    seconds_until_auto_pause = 300
  }
}

resource "aws_rds_cluster_instance" "main" {
  identifier          = "${var.name}-1"
  cluster_identifier  = aws_rds_cluster.main.id
  instance_class      = "db.serverless"
  engine              = aws_rds_cluster.main.engine
  engine_version      = aws_rds_cluster.main.engine_version
  publicly_accessible = false

  # 自動で上がると engine_version とずれて plan に差分が出るので、コードで上げる
  auto_minor_version_upgrade = false
}

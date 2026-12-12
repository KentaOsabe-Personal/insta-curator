# どれもアカウント ID やランダムな名前を含む。Actions のログには出さない（public のリポジトリなので）。

output "cloudfront_domain" {
  description = "アプリの URL のドメイン（xxxx.cloudfront.net）"
  value       = aws_cloudfront_distribution.main.domain_name
}

output "cloudfront_distribution_id" {
  description = "デプロイでキャッシュを消すときに使う"
  value       = aws_cloudfront_distribution.main.id
}

output "basic_auth_kvs_arn" {
  description = "Basic 認証の KeyValueStore。値を入れるときに使う"
  value       = aws_cloudfront_key_value_store.basic_auth.arn
}

output "frontend_bucket" {
  description = "フロントのビルドを置くバケット"
  value       = aws_s3_bucket.frontend.bucket
}

output "saved_images_bucket" {
  description = "保存画像のバケット。タスクの SAVED_IMAGES_BUCKET に渡す"
  value       = aws_s3_bucket.saved_images.bucket
}

output "ecr_repository_url" {
  description = "バックエンドのイメージの push 先"
  value       = aws_ecr_repository.backend.repository_url
}

output "aurora_endpoint" {
  description = "タスクの MYSQL_HOST に渡す"
  value       = aws_rds_cluster.main.endpoint
}

output "ssm_parameter_names" {
  description = "タスク定義で環境変数に渡す秘密情報のパラメータ名"
  value = sort(concat(
    [aws_ssm_parameter.mysql_password.name, aws_ssm_parameter.django_secret_key.name],
    [for p in aws_ssm_parameter.manual : p.name],
  ))
}

output "run_task_network_configuration" {
  description = "migrate の単発タスクを動かすときの aws ecs run-task --network-configuration の値"
  value = jsonencode({
    awsvpcConfiguration = {
      subnets        = aws_subnet.public[*].id
      securityGroups = [aws_security_group.task.id]
      assignPublicIp = "ENABLED"
    }
  })
}

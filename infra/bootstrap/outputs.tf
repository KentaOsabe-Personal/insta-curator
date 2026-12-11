# どちらもアカウント ID やバケット名を含むので、GitHub の Secrets に入れる（ワークフローのファイルには書かない）
output "state_bucket" {
  description = "state 用のバケット名。backend.hcl と Secrets の TF_STATE_BUCKET に使う"
  value       = aws_s3_bucket.tfstate.bucket
}

output "github_actions_role_arn" {
  description = "GitHub Actions が引き受けるロールの ARN。Secrets の AWS_ROLE_ARN に使う"
  value       = aws_iam_role.github_actions.arn
}

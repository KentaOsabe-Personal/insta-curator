variable "region" {
  description = "リソースを作るリージョン"
  type        = string
  default     = "ap-northeast-1"
}

variable "name" {
  description = "リソースの名前の接頭辞"
  type        = string
  default     = "insta-curator"
}

variable "budget_limit_usd" {
  description = "月の予算（USD）。超えそうなときにメールで知らせる。13 ドルは約 2,000 円"
  type        = number
  default     = 13
}

# 個人のメールアドレスなので、コードには書かない。gitignore した terraform.tfvars か TF_VAR_budget_email で渡す。
variable "budget_email" {
  description = "予算の通知を受けるメールアドレス"
  type        = string
  sensitive   = true
}

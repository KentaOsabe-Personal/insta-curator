variable "region" {
  description = "リソースを作るリージョン"
  type        = string
  default     = "ap-northeast-1"
}

variable "github_repository" {
  description = "GitHub Actions を動かすリポジトリ（owner/name）"
  type        = string
  default     = "KentaOsabe-Personal/insta-curator"
}

variable "github_owner_id" {
  description = "リポジトリの owner の ID（数値）。gh api repos/<owner>/<name> --jq .owner.id で確かめる"
  type        = string
  default     = "277162837"
}

variable "github_repository_id" {
  description = "リポジトリの ID（数値）。gh api repos/<owner>/<name> --jq .id で確かめる"
  type        = string
  default     = "1459782959"
}

variable "github_branch" {
  description = "AWS に入ることを許すブランチ"
  type        = string
  default     = "main"
}

variable "app_state_key_prefix" {
  description = "Actions のロールが読み書きしてよい state のキーの接頭辞（ステップ 3 以降のルートモジュール用）"
  type        = string
  default     = "app/"
}

variable "app_name" {
  description = "infra/app のリソースの名前の接頭辞（infra/app の var.name と合わせる）"
  type        = string
  default     = "insta-curator"
}

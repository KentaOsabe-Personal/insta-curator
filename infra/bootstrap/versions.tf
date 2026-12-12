terraform {
  # S3 のネイティブのロック（use_lockfile）は 1.10 から
  required_version = ">= 1.10"

  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 6.75"
    }
  }

  # 最初の apply は state 用のバケットがまだ無いので、ローカルの state で行い、
  # そのあとこのバケットに移す（README.md の手順）。
  # バケット名は公開しないので、gitignore した backend.hcl で渡す。
  backend "s3" {
    key          = "bootstrap/terraform.tfstate"
    region       = "ap-northeast-1"
    encrypt      = true
    use_lockfile = true
  }
}

provider "aws" {
  region = var.region

  default_tags {
    tags = {
      Project   = "insta-curator"
      ManagedBy = "terraform"
      Stack     = "bootstrap"
    }
  }
}

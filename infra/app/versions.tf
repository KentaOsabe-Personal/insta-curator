terraform {
  # write-only の引数（master_password_wo、value_wo）は 1.11 から
  required_version = ">= 1.11"

  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 6.75"
    }
    # ephemeral の random_password は 3.7 から
    random = {
      source  = "hashicorp/random"
      version = "~> 3.7"
    }
  }

  # バケット名は公開しないので、gitignore した backend.hcl で渡す（infra/bootstrap と同じバケット）。
  # Actions のロールが読み書きできるのは app/ の下だけ。
  backend "s3" {
    key          = "app/terraform.tfstate"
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
      Stack     = "app"
    }
  }
}

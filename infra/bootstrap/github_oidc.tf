# GitHub Actions が OIDC で AWS のロールを引き受けるための設定。アクセスキーは置かない。
#
# GitHub は信頼できるルート CA で検証される IdP なので、thumbprint_list は付けない
# （付けても検証に使われない。AWS provider の aws_iam_openid_connect_provider の説明）。
resource "aws_iam_openid_connect_provider" "github" {
  url            = "https://token.actions.githubusercontent.com"
  client_id_list = ["sts.amazonaws.com"]
}

locals {
  # 2026-07-15 より後に作ったリポジトリの sub は、owner と repo の ID を含む不変の形式になる。
  # 例：repo:OWNER@OWNER_ID/REPO@REPO_ID:ref:refs/heads/main
  # 確かめ方：gh api repos/<owner>/<name>/actions/oidc/customization/sub（sub_claim_prefix）
  github_owner = split("/", var.github_repository)[0]
  github_repo  = split("/", var.github_repository)[1]
  github_sub   = "repo:${local.github_owner}@${var.github_owner_id}/${local.github_repo}@${var.github_repository_id}:ref:refs/heads/${var.github_branch}"
}

data "aws_iam_policy_document" "github_actions_trust" {
  statement {
    effect  = "Allow"
    actions = ["sts:AssumeRoleWithWebIdentity"]

    principals {
      type        = "Federated"
      identifiers = [aws_iam_openid_connect_provider.github.arn]
    }

    condition {
      test     = "StringEquals"
      variable = "token.actions.githubusercontent.com:aud"
      values   = ["sts.amazonaws.com"]
    }

    # main ブランチからの実行だけ。fork からの PR や、ほかのブランチでは AWS に入れない。
    # ジョブに environment: を付けると sub が repo:...:environment:<name> に変わって合わなくなるので、
    # ワークフローでは environment を使わない。
    condition {
      test     = "StringEquals"
      variable = "token.actions.githubusercontent.com:sub"
      values   = [local.github_sub]
    }
  }
}

# IAM の description には日本語を使えない（ASCII と Latin-1 だけ）
resource "aws_iam_role" "github_actions" {
  name                 = "insta-curator-github-actions"
  description          = "Used by GitHub Actions on main for terraform apply and deploys"
  assume_role_policy   = data.aws_iam_policy_document.github_actions_trust.json
  max_session_duration = 3600
}

# 今は state の読み書きだけ。ステップ 3〜6 でリソースが増えるたびに、必要な権限をここに足す。
# bootstrap の state（このロール自身の定義）には触らせない。
data "aws_iam_policy_document" "github_actions_tfstate" {
  # 一覧で見えるのはキーの名前だけ。init がワークスペースを探すときの接頭辞に左右されないよう、条件は付けない
  statement {
    sid       = "ListStateBucket"
    actions   = ["s3:ListBucket"]
    resources = [aws_s3_bucket.tfstate.arn]
  }

  # DeleteObject は use_lockfile のロックファイル（<key>.tflock）を消すのに要る
  statement {
    sid = "ReadWriteAppState"
    actions = [
      "s3:GetObject",
      "s3:PutObject",
      "s3:DeleteObject",
    ]
    resources = ["${aws_s3_bucket.tfstate.arn}/${var.app_state_key_prefix}*"]
  }
}

resource "aws_iam_role_policy" "github_actions_tfstate" {
  name   = "terraform-state"
  role   = aws_iam_role.github_actions.id
  policy = data.aws_iam_policy_document.github_actions_tfstate.json
}

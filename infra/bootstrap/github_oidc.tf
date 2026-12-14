# GitHub Actions が OIDC で AWS のロールを引き受けるための設定。アクセスキーは置かない。
#
# GitHub は信頼できるルート CA で検証される IdP なので、thumbprint_list は付けない
# （付けても検証に使われない。AWS provider の aws_iam_openid_connect_provider の説明）。
resource "aws_iam_openid_connect_provider" "github" {
  url            = "https://token.actions.githubusercontent.com"
  client_id_list = ["sts.amazonaws.com"]
}

locals {
  # infra/app の ECS のサービス（クラスター名もサービス名も var.app_name から決まる）
  app_ecs_service_arn = "arn:aws:ecs:${var.region}:*:service/${var.app_name}/${var.app_name}-backend"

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

# state の読み書き。ステップ 3〜6 でリソースが増えるたびに、必要な権限をこのファイルに足す。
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

# infra/app の常設のリソース（ステップ 3）を読む権限。起動・停止の apply は state にあるリソースを
# すべて読み直すので要る。常設のリソースの設定を変えるのは手元からの apply だけなので、設定の書き込みは付けない。
# Describe と List の多くはリソースを絞れないので "*" にする。
data "aws_iam_policy_document" "github_actions_read_app" {
  statement {
    sid = "ReadAppResources"
    actions = [
      "ec2:Describe*",
      "rds:Describe*",
      "rds:ListTagsForResource",
      "cloudfront:Describe*",
      "cloudfront:Get*",
      "cloudfront:List*",
      "ecr:DescribeRepositories",
      "ecr:GetLifecyclePolicy",
      "ecr:GetRepositoryPolicy",
      "ecr:ListTagsForResource",
      "logs:DescribeLogGroups",
      "logs:ListTagsForResource",
      "logs:ListTagsLogGroup",
      "ssm:DescribeParameters",
      "budgets:ViewBudget",
      "budgets:ListTagsForResource",
      # ステップ 5 の ECS（クラスター、タスク定義、サービス）と ALB
      "ecs:Describe*",
      "ecs:List*",
      "elasticloadbalancing:Describe*",
      # CloudFront のプレフィックスリスト（ALB のセキュリティグループ）の data ソース
      "ec2:GetManagedPrefixListEntries",
    ]
    resources = ["*"]
  }

  # 自動停止（.github/scripts/auto-stop-check.sh）で、ALB の RequestCount を読む。
  # ALB と ECS のサービスを探すのは、上の elasticloadbalancing:Describe* と ecs:Describe* で足りる。
  # CloudWatch のメトリクスの読み取りは、リソースを絞れない
  statement {
    sid       = "ReadAlbMetrics"
    actions   = ["cloudwatch:GetMetricStatistics"]
    resources = ["*"]
  }

  # ECS のタスクの 2 つのロール（ステップ 5）の設定を読む
  statement {
    sid = "ReadAppEcsRoles"
    actions = [
      "iam:GetRole",
      "iam:GetRolePolicy",
      "iam:ListRolePolicies",
      "iam:ListAttachedRolePolicies",
    ]
    resources = ["arn:aws:iam::*:role/${var.app_name}-ecs-*"]
  }

  # バケットの設定だけを読む（オブジェクトは読まない）。state のバケットは名前が違うので含まれない
  statement {
    sid = "ReadAppBuckets"
    # ListBucket は、provider がバケットを読み直すときの HeadBucket に要る
    actions = [
      "s3:ListBucket",
      "s3:GetBucket*",
      "s3:GetAccelerateConfiguration",
      "s3:GetEncryptionConfiguration",
      "s3:GetLifecycleConfiguration",
      "s3:GetReplicationConfiguration",
    ]
    resources = [
      "arn:aws:s3:::${var.app_name}-frontend-*",
      "arn:aws:s3:::${var.app_name}-saved-images-*",
    ]
  }

  # SSM のパラメータの設定を読む。値は write-only で書くので Terraform は使わないが、
  # 読み直しで GetParameter を呼ぶ
  statement {
    sid = "ReadAppParameters"
    actions = [
      "ssm:GetParameter",
      "ssm:GetParameters",
      "ssm:ListTagsForResource",
    ]
    resources = ["arn:aws:ssm:${var.region}:*:parameter/${var.app_name}/*"]
  }
}

resource "aws_iam_role_policy" "github_actions_read_app" {
  name   = "read-app-resources"
  role   = aws_iam_role.github_actions.id
  policy = data.aws_iam_policy_document.github_actions_read_app.json
}

# デプロイ（ステップ 4）で中身を書き込む権限。イメージの push、フロントのビルドの同期、
# CloudFront のキャッシュの消去、起動中の ECS のサービスの入れ替えだけで、リソースの設定は変えられない
# （設定を変えるのは手元からの apply だけ）。
data "aws_iam_policy_document" "github_actions_deploy" {
  # ECR へのログイン。リソースを絞れない
  statement {
    sid       = "EcrLogin"
    actions   = ["ecr:GetAuthorizationToken"]
    resources = ["*"]
  }

  statement {
    sid = "PushBackendImage"
    actions = [
      "ecr:BatchCheckLayerAvailability",
      "ecr:BatchGetImage",
      "ecr:GetDownloadUrlForLayer",
      "ecr:InitiateLayerUpload",
      "ecr:UploadLayerPart",
      "ecr:CompleteLayerUpload",
      "ecr:PutImage",
    ]
    resources = ["arn:aws:ecr:${var.region}:*:repository/${var.app_name}-backend"]
  }

  # フロントのバケットのオブジェクトだけ。保存画像のバケット（-saved-images-）には触れない。
  # 一覧（ListBucket）は read-app-resources にある
  statement {
    sid = "SyncFrontend"
    actions = [
      "s3:PutObject",
      "s3:DeleteObject",
    ]
    resources = ["arn:aws:s3:::${var.app_name}-frontend-*/*"]
  }

  # ディストリビューションの ID はランダムで、bootstrap からは分からないので、ID は絞らない
  statement {
    sid       = "InvalidateCloudFront"
    actions   = ["cloudfront:CreateInvalidation"]
    resources = ["arn:aws:cloudfront::*:distribution/*"]
  }

  # 起動中なら、同じタスク定義のままタスクを入れ替えて、latest のイメージを取り直させる（ステップ 5）
  statement {
    sid = "RedeployBackendService"
    actions = [
      "ecs:DescribeServices",
      "ecs:UpdateService",
    ]
    resources = [local.app_ecs_service_arn]
  }
}

resource "aws_iam_role_policy" "github_actions_deploy" {
  name   = "deploy"
  role   = aws_iam_role.github_actions.id
  policy = data.aws_iam_policy_document.github_actions_deploy.json
}

# 起動・停止（ステップ 6 のワークフローの terraform apply -var enabled=...）で、使うときだけのリソースを
# 作って消す権限（ステップ 5）。対象は infra/app の on_demand.tf のリソースだけ。
# - ALB、ターゲットグループ、リスナー、リスナールール（名前で絞る）
# - ECS のサービス（タスク定義とクラスターは常設で、手元の apply でだけ変える）
# - CloudFront のディストリビューションの更新：常設のリソースの設定を書き換える唯一の例外。
#   /api/* のオリジンとビヘイビアを付け外しするのに要る。ID はランダムで bootstrap から分からないので絞らない
# - migrate の単発タスクを動かす（ステップ 6）
# IAM のロールは作れない。PassRole で、常設の 2 つのロールを ECS のタスクに渡すことだけができる。
data "aws_iam_policy_document" "github_actions_toggle" {
  statement {
    sid = "ManageAlb"
    actions = [
      "elasticloadbalancing:CreateLoadBalancer",
      "elasticloadbalancing:DeleteLoadBalancer",
      "elasticloadbalancing:ModifyLoadBalancerAttributes",
      "elasticloadbalancing:CreateTargetGroup",
      "elasticloadbalancing:DeleteTargetGroup",
      "elasticloadbalancing:ModifyTargetGroup",
      "elasticloadbalancing:ModifyTargetGroupAttributes",
      "elasticloadbalancing:CreateListener",
      "elasticloadbalancing:DeleteListener",
      "elasticloadbalancing:ModifyListener",
      "elasticloadbalancing:ModifyListenerAttributes",
      "elasticloadbalancing:CreateRule",
      "elasticloadbalancing:DeleteRule",
      "elasticloadbalancing:ModifyRule",
      # 作るときに default_tags のタグを付ける
      "elasticloadbalancing:AddTags",
    ]
    resources = [
      "arn:aws:elasticloadbalancing:${var.region}:*:loadbalancer/app/${var.app_name}/*",
      "arn:aws:elasticloadbalancing:${var.region}:*:targetgroup/${var.app_name}-backend/*",
      "arn:aws:elasticloadbalancing:${var.region}:*:listener/app/${var.app_name}/*",
      "arn:aws:elasticloadbalancing:${var.region}:*:listener-rule/app/${var.app_name}/*",
    ]
  }

  statement {
    sid = "ManageBackendService"
    actions = [
      "ecs:CreateService",
      "ecs:DeleteService",
      "ecs:UpdateService",
      "ecs:TagResource",
    ]
    resources = [local.app_ecs_service_arn]
  }

  # 起動のたびに、ECS の単発タスクで migrate を実行する（ステップ 6）。常設のタスク定義を、常設のクラスターでだけ動かせる。
  # 終わるのを待つ DescribeTasks は read-app-resources の ecs:Describe* にある。
  # run-task にタグ（--tags、--propagate-tags）は付けない（付けると ecs:TagResource が要る）
  statement {
    sid       = "RunMigrateTask"
    actions   = ["ecs:RunTask"]
    resources = ["arn:aws:ecs:${var.region}:*:task-definition/${var.app_name}-backend:*"]

    condition {
      test     = "ArnLike"
      variable = "ecs:cluster"
      values   = ["arn:aws:ecs:${var.region}:*:cluster/${var.app_name}"]
    }
  }

  statement {
    sid       = "PassEcsTaskRoles"
    actions   = ["iam:PassRole"]
    resources = ["arn:aws:iam::*:role/${var.app_name}-ecs-*"]

    condition {
      test     = "StringEquals"
      variable = "iam:PassedToService"
      values   = ["ecs-tasks.amazonaws.com"]
    }
  }

  statement {
    sid       = "ToggleApiOnCloudFront"
    actions   = ["cloudfront:UpdateDistribution"]
    resources = ["arn:aws:cloudfront::*:distribution/*"]
  }
}

resource "aws_iam_role_policy" "github_actions_toggle" {
  name   = "toggle-app"
  role   = aws_iam_role.github_actions.id
  policy = data.aws_iam_policy_document.github_actions_toggle.json
}

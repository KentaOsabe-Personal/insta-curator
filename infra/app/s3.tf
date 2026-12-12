# バケットは 2 つ。どちらも非公開で、名前にアカウント ID を入れない（末尾はランダム）。
# - frontend：npm run build の成果物。CloudFront から OAC で読む
# - saved_images：保存した投稿の画像。ECS のタスクだけが読み書きする（キーは <保存の id>/<ファイル名>）

locals {
  buckets = {
    frontend     = aws_s3_bucket.frontend
    saved_images = aws_s3_bucket.saved_images
  }
}

resource "aws_s3_bucket" "frontend" {
  bucket_prefix = "${var.name}-frontend-"
}

# AWS のデータだけを正とするので、誤って消さないようにする
resource "aws_s3_bucket" "saved_images" {
  bucket_prefix = "${var.name}-saved-images-"

  lifecycle {
    prevent_destroy = true
  }
}

resource "aws_s3_bucket_ownership_controls" "this" {
  for_each = local.buckets

  bucket = each.value.id

  rule {
    object_ownership = "BucketOwnerEnforced"
  }
}

resource "aws_s3_bucket_public_access_block" "this" {
  for_each = local.buckets

  bucket = each.value.id

  block_public_acls       = true
  block_public_policy     = true
  ignore_public_acls      = true
  restrict_public_buckets = true
}

resource "aws_s3_bucket_server_side_encryption_configuration" "this" {
  for_each = local.buckets

  bucket = each.value.id

  rule {
    apply_server_side_encryption_by_default {
      sse_algorithm = "AES256"
    }
  }
}

# 保存を消したときに消える画像も、30 日は前の版から戻せるようにする
resource "aws_s3_bucket_versioning" "saved_images" {
  bucket = aws_s3_bucket.saved_images.id

  versioning_configuration {
    status = "Enabled"
  }
}

resource "aws_s3_bucket_lifecycle_configuration" "saved_images" {
  bucket = aws_s3_bucket.saved_images.id

  rule {
    id     = "expire-old-versions"
    status = "Enabled"

    filter {}

    noncurrent_version_expiration {
      noncurrent_days = 30
    }

    abort_incomplete_multipart_upload {
      days_after_initiation = 1
    }
  }

  depends_on = [aws_s3_bucket_versioning.saved_images]
}

# HTTPS 以外での読み書きを断る（両方のバケット）
data "aws_iam_policy_document" "deny_insecure_transport" {
  for_each = local.buckets

  statement {
    sid     = "DenyInsecureTransport"
    effect  = "Deny"
    actions = ["s3:*"]
    resources = [
      each.value.arn,
      "${each.value.arn}/*",
    ]

    principals {
      type        = "*"
      identifiers = ["*"]
    }

    condition {
      test     = "Bool"
      variable = "aws:SecureTransport"
      values   = ["false"]
    }
  }
}

# フロントのバケットは、このディストリビューションからだけ読める。
# data の aws_iam_policy_document でなく jsonencode で書く。data にすると、ディストリビューションに変更がある
# apply（起動と停止のたび）で読み込みが apply まで後回しになり、ポリシーの書き換えが plan に出るため。
resource "aws_s3_bucket_policy" "frontend" {
  bucket = aws_s3_bucket.frontend.id
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = concat(
      jsondecode(data.aws_iam_policy_document.deny_insecure_transport["frontend"].json).Statement,
      [
        {
          Sid       = "AllowCloudFrontRead"
          Effect    = "Allow"
          Principal = { Service = "cloudfront.amazonaws.com" }
          Action    = "s3:GetObject"
          Resource  = "${aws_s3_bucket.frontend.arn}/*"
          Condition = {
            StringEquals = { "AWS:SourceArn" = aws_cloudfront_distribution.main.arn }
          }
        },
      ],
    )
  })

  depends_on = [aws_s3_bucket_public_access_block.this]
}

resource "aws_s3_bucket_policy" "saved_images" {
  bucket = aws_s3_bucket.saved_images.id
  policy = data.aws_iam_policy_document.deny_insecure_transport["saved_images"].json

  depends_on = [aws_s3_bucket_public_access_block.this]
}

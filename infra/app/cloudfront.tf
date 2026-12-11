# CloudFront のディストリビューションは常設にする。今はフロント（S3）だけ。
# /api/* のオリジン（ALB）とビヘイビアは、使うときだけ dynamic ブロックで付け外しする（ステップ 5）。
# ドメインは取らず、xxxx.cloudfront.net とそのデフォルトの証明書を使う。

resource "aws_cloudfront_origin_access_control" "frontend" {
  name                              = "${var.name}-frontend"
  description                       = "Frontend bucket"
  origin_access_control_origin_type = "s3"
  signing_behavior                  = "always"
  signing_protocol                  = "sigv4"
}

data "aws_cloudfront_cache_policy" "caching_optimized" {
  name = "Managed-CachingOptimized"
}

# Basic 認証の ID とパスワード。値は CLI で入れる（README.md）
resource "aws_cloudfront_key_value_store" "basic_auth" {
  name    = "${var.name}-basic-auth"
  comment = "Basic auth credentials (set with the CLI, not Terraform)"
}

resource "aws_cloudfront_function" "basic_auth" {
  name                         = "${var.name}-basic-auth"
  comment                      = "Basic auth for the frontend and /api/*"
  runtime                      = "cloudfront-js-2.0"
  code                         = file("${path.module}/functions/basic_auth.js")
  key_value_store_associations = [aws_cloudfront_key_value_store.basic_auth.arn]
  publish                      = true
}

locals {
  frontend_origin_id = "frontend"
}

resource "aws_cloudfront_distribution" "main" {
  enabled             = true
  comment             = var.name
  default_root_object = "index.html"
  is_ipv6_enabled     = true
  http_version        = "http2and3"
  # 日本のエッジを含む価格クラス（PriceClass_100 は北米と欧州だけ）
  price_class = "PriceClass_200"

  origin {
    origin_id                = local.frontend_origin_id
    domain_name              = aws_s3_bucket.frontend.bucket_regional_domain_name
    origin_access_control_id = aws_cloudfront_origin_access_control.frontend.id
  }

  default_cache_behavior {
    target_origin_id       = local.frontend_origin_id
    viewer_protocol_policy = "redirect-to-https"
    allowed_methods        = ["GET", "HEAD"]
    cached_methods         = ["GET", "HEAD"]
    cache_policy_id        = data.aws_cloudfront_cache_policy.caching_optimized.id
    compress               = true

    function_association {
      event_type   = "viewer-request"
      function_arn = aws_cloudfront_function.basic_auth.arn
    }
  }

  restrictions {
    geo_restriction {
      restriction_type = "none"
    }
  }

  viewer_certificate {
    cloudfront_default_certificate = true
  }
}

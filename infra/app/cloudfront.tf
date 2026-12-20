# CloudFront のディストリビューションは常設にする。フロント（S3）は常に、
# /api/* のオリジン（ALB）とビヘイビアは、使うときだけ dynamic ブロックで付け外しする（on_demand.tf）。
# ドメインは取らず、xxxx.cloudfront.net とそのデフォルトの証明書を使う。
# 止めている間は /api/* のビヘイビアが無いので、API へのリクエストはフロントの S3 に流れてエラーになる。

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

# /api/* はキャッシュしない
data "aws_cloudfront_cache_policy" "caching_disabled" {
  name = "Managed-CachingDisabled"
}

# 閲覧者のヘッダー（Host、動画の中継に要る Range を含む）、Cookie、クエリ文字列をすべてオリジンに渡す。
# Host は xxxx.cloudfront.net のまま届くので、DJANGO_ALLOWED_HOSTS はそれだけでよい（ecs.tf）
data "aws_cloudfront_origin_request_policy" "all_viewer" {
  name = "Managed-AllViewer"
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
  api_origin_id      = "api"
}

# デフォルトの証明書では、TLS の最低バージョンを選べない（選ぶには独自のドメインが要る）
# nosemgrep: terraform.aws.security.aws-cloudfront-insecure-tls.aws-insecure-cloudfront-distribution-tls-version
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

  dynamic "origin" {
    for_each = aws_lb.main

    content {
      origin_id   = local.api_origin_id
      domain_name = origin.value.dns_name

      # ドメインを取らないので ALB に合う証明書がなく、HTTP で送る。Basic 認証の Authorization ヘッダーと
      # ログインの Cookie は、関数で消してから送る（functions/basic_auth.js）
      custom_origin_config {
        http_port              = 80
        https_port             = 443
        origin_protocol_policy = "http-only"
        origin_ssl_protocols   = ["TLSv1.2"]
        # 上限（申請なしで 120 秒）にする。これでも足りないおそれのある API が 2 つある。
        # - /api/extractions/run：最大 10 件を同期で抽出する（1 件 30 秒までなので、最悪で約 300 秒）
        # - POST /api/saved：画像（カルーセルは子メディアも全部）をダウンロードしてから返す
        # 超えると CloudFront が 504 を返すが、バックエンドの処理は最後まで続く。
        # 困るようになったら、上限の引き上げを申請するか、1 回の処理を小さくする
        origin_read_timeout = 120
      }

      custom_header {
        name  = local.origin_verify_header
        value = random_password.origin_verify[0].result
      }
    }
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

  dynamic "ordered_cache_behavior" {
    for_each = aws_lb.main

    content {
      path_pattern     = "/api/*"
      target_origin_id = local.api_origin_id
      # 画面は HTTPS からしか API を呼ばない。HTTP で来たリクエストはリダイレクトせずに断る
      viewer_protocol_policy   = "https-only"
      allowed_methods          = ["GET", "HEAD", "OPTIONS", "PUT", "POST", "PATCH", "DELETE"]
      cached_methods           = ["GET", "HEAD"]
      cache_policy_id          = data.aws_cloudfront_cache_policy.caching_disabled.id
      origin_request_policy_id = data.aws_cloudfront_origin_request_policy.all_viewer.id

      function_association {
        event_type   = "viewer-request"
        function_arn = aws_cloudfront_function.basic_auth.arn
      }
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

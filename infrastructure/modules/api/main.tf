# -----------------------------------------------------------------------------
# Lambda Function - relays AgentCore SSE via streaming response
# -----------------------------------------------------------------------------

data "archive_file" "lambda_zip" {
  type        = "zip"
  source_dir  = var.lambda_source_dir
  output_path = "${path.module}/.build/chat.zip"
}

resource "aws_lambda_function" "chat" {
  function_name    = "${var.project_name}-${var.environment}-chat"
  filename         = data.archive_file.lambda_zip.output_path
  source_code_hash = data.archive_file.lambda_zip.output_base64sha256
  handler          = "index.handler"
  runtime          = "nodejs22.x"
  architectures    = ["arm64"]
  timeout          = 300
  memory_size      = 256

  role = aws_iam_role.lambda_exec.arn

  environment {
    variables = {
      AGENTCORE_RUNTIME_ARN = var.agent_runtime_arn != "" ? var.agent_runtime_arn : "PLACEHOLDER"
    }
  }
}

# Lambda Function URL with response streaming
resource "aws_lambda_function_url" "chat" {
  function_name      = aws_lambda_function.chat.function_name
  authorization_type = "AWS_IAM"
  invoke_mode        = "RESPONSE_STREAM"
}

# -----------------------------------------------------------------------------
# Lambda IAM Role + Policies
# -----------------------------------------------------------------------------

resource "aws_iam_role" "lambda_exec" {
  name = "${var.project_name}-${var.environment}-chat-lambda"

  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Action = "sts:AssumeRole"
      Effect = "Allow"
      Principal = {
        Service = "lambda.amazonaws.com"
      }
    }]
  })
}

data "aws_region" "current" {}
data "aws_caller_identity" "current" {}

resource "aws_iam_role_policy" "lambda_logs" {
  name = "cloudwatch-logs"
  role = aws_iam_role.lambda_exec.id

  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect = "Allow"
      Action = [
        "logs:CreateLogGroup",
        "logs:CreateLogStream",
        "logs:PutLogEvents"
      ]
      Resource = "arn:aws:logs:${data.aws_region.current.name}:${data.aws_caller_identity.current.account_id}:log-group:/aws/lambda/${aws_lambda_function.chat.function_name}:*"
    }]
  })
}

resource "aws_iam_role_policy" "agentcore_invoke" {
  count = var.agent_runtime_arn != "" ? 1 : 0
  name  = "agentcore-invoke"
  role  = aws_iam_role.lambda_exec.id

  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect = "Allow"
      Action = "bedrock-agentcore:InvokeAgentRuntime"
      Resource = [
        var.agent_runtime_arn,
        "${var.agent_runtime_arn}/*"
      ]
    }]
  })
}

# Lambda permission for CloudFront OAC
resource "aws_lambda_permission" "cloudfront" {
  statement_id  = "AllowCloudFrontInvoke"
  action        = "lambda:InvokeFunctionUrl"
  function_name = aws_lambda_function.chat.function_name
  principal     = "cloudfront.amazonaws.com"
  source_arn    = aws_cloudfront_distribution.main.arn
}

# -----------------------------------------------------------------------------
# Origin Access Controls
# -----------------------------------------------------------------------------

# OAC for Lambda Function URL - signs requests with SigV4
resource "aws_cloudfront_origin_access_control" "lambda" {
  name                              = "${var.project_name}-${var.environment}-lambda-oac"
  origin_access_control_origin_type = "lambda"
  signing_behavior                  = "always"
  signing_protocol                  = "sigv4"
}

# OAC for S3 frontend bucket
resource "aws_cloudfront_origin_access_control" "s3" {
  name                              = "${var.project_name}-${var.environment}-s3-oac"
  origin_access_control_origin_type = "s3"
  signing_behavior                  = "always"
  signing_protocol                  = "sigv4"
}

# S3 bucket policy - allow CloudFront OAC to read frontend assets
resource "aws_s3_bucket_policy" "frontend_cloudfront" {
  bucket = var.frontend_bucket_id

  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Sid       = "AllowCloudFrontOAC"
      Effect    = "Allow"
      Principal = { Service = "cloudfront.amazonaws.com" }
      Action    = "s3:GetObject"
      Resource  = "${var.frontend_bucket_arn}/*"
      Condition = {
        StringEquals = {
          "AWS:SourceArn" = aws_cloudfront_distribution.main.arn
        }
      }
    }]
  })
}

# CloudFront Function - SPA URL rewriting (only for S3 default behavior)
# Rewrites paths without file extensions to /index.html so React Router works
resource "aws_cloudfront_function" "spa_rewrite" {
  name    = "${var.project_name}-${var.environment}-spa-rewrite"
  runtime = "cloudfront-js-2.0"
  comment = "Rewrite SPA routes to index.html (non-file paths)"
  publish = true

  code = <<-EOF
    function handler(event) {
      var request = event.request;
      var uri = request.uri;
      // If the URI has a file extension, pass through (CSS, JS, images, etc.)
      if (uri.includes('.')) {
        return request;
      }
      // Rewrite all other paths to /index.html for SPA routing
      request.uri = '/index.html';
      return request;
    }
  EOF
}

# CloudFront Function - copy Authorization header before OAC replaces it with SigV4
resource "aws_cloudfront_function" "auth_header" {
  name    = "${var.project_name}-${var.environment}-auth-header"
  runtime = "cloudfront-js-2.0"
  comment = "Copy Authorization to X-Forwarded-Authorization before OAC signing"
  publish = true

  code = <<-EOF
    function handler(event) {
      var request = event.request;
      if (request.headers.authorization) {
        request.headers['x-forwarded-authorization'] = {
          value: request.headers.authorization.value
        };
      }
      return request;
    }
  EOF
}

# -----------------------------------------------------------------------------
# CloudFront Distribution - serves frontend (S3) + API (Lambda Function URL)
# -----------------------------------------------------------------------------

resource "aws_cloudfront_distribution" "main" {
  enabled             = true
  comment             = "${var.project_name} ${var.environment}"
  default_root_object = "index.html"
  web_acl_id          = aws_wafv2_web_acl.main.arn

  # S3 origin for frontend static files
  origin {
    domain_name              = var.frontend_bucket_regional_domain_name
    origin_id                = "s3-frontend"
    origin_access_control_id = aws_cloudfront_origin_access_control.s3.id
  }

  # Lambda Function URL origin for API
  origin {
    domain_name              = trimsuffix(trimprefix(aws_lambda_function_url.chat.function_url, "https://"), "/")
    origin_id                = "lambda-api"
    origin_access_control_id = aws_cloudfront_origin_access_control.lambda.id

    custom_origin_config {
      http_port              = 80
      https_port             = 443
      origin_protocol_policy = "https-only"
      origin_ssl_protocols   = ["TLSv1.2"]
      origin_read_timeout    = 60
    }
  }

  # Default behavior: S3 frontend (cached) with SPA URL rewriting
  default_cache_behavior {
    allowed_methods        = ["GET", "HEAD", "OPTIONS"]
    cached_methods         = ["GET", "HEAD"]
    target_origin_id       = "s3-frontend"
    viewer_protocol_policy = "redirect-to-https"
    compress               = true

    cache_policy_id = "658327ea-f89d-4fab-a63d-7e88639e58f6" # CachingOptimized

    function_association {
      event_type   = "viewer-request"
      function_arn = aws_cloudfront_function.spa_rewrite.arn
    }
  }

  # /chat behavior: Lambda API (not cached, streaming)
  ordered_cache_behavior {
    path_pattern           = "/chat"
    allowed_methods        = ["GET", "HEAD", "OPTIONS", "PUT", "POST", "PATCH", "DELETE"]
    cached_methods         = ["GET", "HEAD"]
    target_origin_id       = "lambda-api"
    viewer_protocol_policy = "https-only"
    compress               = false

    cache_policy_id          = "4135ea2d-6df8-44a3-9df3-4b5a84be39ad" # CachingDisabled
    origin_request_policy_id = "b689b0a8-53d0-40ab-baf2-68738e2966ac" # AllViewerExceptHostHeader

    function_association {
      event_type   = "viewer-request"
      function_arn = aws_cloudfront_function.auth_header.arn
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

# -----------------------------------------------------------------------------
# WAF - Web Application Firewall (CLOUDFRONT scope)
# -----------------------------------------------------------------------------

resource "aws_wafv2_web_acl" "main" {
  name  = "${var.project_name}-${var.environment}-waf"
  scope = "CLOUDFRONT"

  default_action {
    allow {}
  }

  # Known bad inputs (Log4j, path traversal, etc.)
  rule {
    name     = "aws-known-bad-inputs"
    priority = 0

    override_action {
      none {}
    }

    statement {
      managed_rule_group_statement {
        name        = "AWSManagedRulesKnownBadInputsRuleSet"
        vendor_name = "AWS"
      }
    }

    visibility_config {
      cloudwatch_metrics_enabled = true
      metric_name                = "${var.project_name}-known-bad-inputs"
      sampled_requests_enabled   = true
    }
  }

  # Rate limiting - block IPs exceeding 100 requests per 5 minutes
  rule {
    name     = "rate-limit"
    priority = 1

    action {
      block {}
    }

    statement {
      rate_based_statement {
        limit              = 100
        aggregate_key_type = "IP"
      }
    }

    visibility_config {
      cloudwatch_metrics_enabled = true
      metric_name                = "${var.project_name}-rate-limit"
      sampled_requests_enabled   = true
    }
  }

  visibility_config {
    cloudwatch_metrics_enabled = true
    metric_name                = "${var.project_name}-waf"
    sampled_requests_enabled   = true
  }
}

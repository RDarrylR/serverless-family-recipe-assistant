output "api_endpoint" {
  description = "CloudFront URL for the chat API endpoint"
  value       = "https://${aws_cloudfront_distribution.main.domain_name}/chat"
}

output "cloudfront_domain_name" {
  description = "CloudFront distribution domain name"
  value       = aws_cloudfront_distribution.main.domain_name
}

output "cloudfront_distribution_id" {
  description = "CloudFront distribution ID (for cache invalidation)"
  value       = aws_cloudfront_distribution.main.id
}

output "lambda_function_arn" {
  description = "Chat Lambda function ARN"
  value       = aws_lambda_function.chat.arn
}

output "waf_web_acl_arn" {
  description = "WAF Web ACL ARN"
  value       = aws_wafv2_web_acl.main.arn
}

output "knowledge_base_id" {
  description = "Bedrock Knowledge Base ID"
  value       = module.knowledge_base.knowledge_base_id
}

output "data_source_id" {
  description = "Bedrock Knowledge Base Data Source ID"
  value       = module.knowledge_base.data_source_id
}

output "recipe_bucket_name" {
  description = "S3 bucket name for recipe markdown files"
  value       = module.storage.recipe_bucket_name
}

output "frontend_bucket_name" {
  description = "S3 bucket name for frontend static website"
  value       = module.storage.frontend_bucket_name
}

output "cognito_user_pool_id" {
  description = "Cognito User Pool ID"
  value       = module.auth.user_pool_id
}

output "cognito_client_id" {
  description = "Cognito User Pool Client ID"
  value       = module.auth.client_id
}

output "cognito_domain" {
  description = "Cognito hosted UI domain"
  value       = module.auth.domain
}

output "cloudfront_domain_name" {
  description = "CloudFront distribution domain name (serves frontend + API)"
  value       = module.api.cloudfront_domain_name
}

output "cloudfront_distribution_id" {
  description = "CloudFront distribution ID (for cache invalidation)"
  value       = module.api.cloudfront_distribution_id
}

output "cognito_identity_pool_id" {
  description = "Cognito Identity Pool ID (for AWS SDK credentials in browser)"
  value       = module.auth.identity_pool_id
}

output "agentcore_invoke_url" {
  description = "AgentCore runtime invocation URL"
  value       = "https://bedrock-agentcore.${var.aws_region}.amazonaws.com/runtimes/${urlencode(var.agent_runtime_arn)}/invocations"
}

output "aws_region" {
  description = "AWS region where resources are deployed"
  value       = var.aws_region
}

output "agent_name" {
  description = "AgentCore agent name (derived from agent_name_prefix)"
  value       = "${var.agent_name_prefix}_agent"
}

output "memory_name" {
  description = "AgentCore memory name (derived from agent_name_prefix)"
  value       = "${var.agent_name_prefix}_agent_mem"
}

output "cognito_discovery_url" {
  description = "Cognito OIDC discovery URL for AgentCore JWT authorizer"
  value       = "https://cognito-idp.${var.aws_region}.amazonaws.com/${module.auth.user_pool_id}/.well-known/openid-configuration"
}

output "api_endpoint" {
  description = "CloudFront chat API endpoint URL"
  value       = module.api.api_endpoint
}

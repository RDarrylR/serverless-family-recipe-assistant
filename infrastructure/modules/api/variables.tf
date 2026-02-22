variable "project_name" {
  description = "Project name prefix for resource naming"
  type        = string
}

variable "environment" {
  description = "Deployment environment (dev, staging, prod)"
  type        = string
}

variable "agent_runtime_arn" {
  description = "Bedrock AgentCore runtime ARN for Lambda invocation"
  type        = string
}

variable "lambda_source_dir" {
  description = "Path to the Lambda function source directory"
  type        = string
}

variable "frontend_bucket_id" {
  description = "S3 bucket ID for the frontend static assets"
  type        = string
}

variable "frontend_bucket_arn" {
  description = "S3 bucket ARN for the frontend static assets"
  type        = string
}

variable "frontend_bucket_regional_domain_name" {
  description = "S3 bucket regional domain name for CloudFront origin"
  type        = string
}

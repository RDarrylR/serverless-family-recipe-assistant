variable "aws_profile" {
  description = "AWS CLI profile to use for authentication (null uses default credential chain)"
  type        = string
  default     = null
}

variable "project_name" {
  description = "Name of the project, used as a prefix for all resources"
  type        = string
  default     = "family-recipes"
}

variable "aws_region" {
  description = "AWS region to deploy resources"
  type        = string
  default     = "us-east-1"
}

variable "environment" {
  description = "Deployment environment (dev, staging, prod)"
  type        = string
  default     = "dev"
}

variable "alert_email" {
  description = "Email address for SNS alert notifications"
  type        = string
}

variable "cognito_callback_urls" {
  description = "List of allowed callback URLs for Cognito authentication"
  type        = list(string)
  default     = ["http://localhost:5173"]
}

variable "cognito_allow_self_signup" {
  description = "Allow users to sign themselves up via Cognito (false = admin must create users)"
  type        = bool
  default     = false
}

variable "embedding_model_id" {
  description = "Bedrock embedding model ID for the knowledge base"
  type        = string
  default     = "amazon.titan-embed-text-v2:0"
}

variable "unique_bucket_suffix" {
  description = "Append a random suffix to S3 bucket names for global uniqueness (enable for new deployments)"
  type        = bool
  default     = false
}

variable "agent_name_prefix" {
  description = "Prefix for AgentCore agent and memory names (use underscores, e.g. family_recipe)"
  type        = string
  default     = "family_recipe"
}

variable "agent_runtime_arn" {
  description = "Bedrock AgentCore runtime ARN (from agentcore deploy). Leave empty on first pass."
  type        = string
  default     = ""
}

# -----------------------------------------------------------------------------
# Storage Module - S3 buckets for recipes and frontend
# -----------------------------------------------------------------------------
module "storage" {
  source = "./modules/storage"

  project_name         = var.project_name
  environment          = var.environment
  unique_bucket_suffix = var.unique_bucket_suffix
}

# -----------------------------------------------------------------------------
# Knowledge Base Module - Bedrock knowledge base with S3 Vectors
# -----------------------------------------------------------------------------
module "knowledge_base" {
  source = "./modules/knowledge-base"

  project_name       = var.project_name
  environment        = var.environment
  recipe_bucket_arn  = module.storage.recipe_bucket_arn
  embedding_model_id = var.embedding_model_id

}

# -----------------------------------------------------------------------------
# Auth Module - Cognito user pool and client
# -----------------------------------------------------------------------------
module "auth" {
  source = "./modules/auth"

  project_name      = var.project_name
  environment       = var.environment
  callback_urls     = var.cognito_callback_urls
  allow_self_signup = var.cognito_allow_self_signup
}

# -----------------------------------------------------------------------------
# API Module - CloudFront + Lambda Function URL (streaming) + WAF
# -----------------------------------------------------------------------------
module "api" {
  source = "./modules/api"

  project_name                         = var.project_name
  environment                          = var.environment
  agent_runtime_arn                    = var.agent_runtime_arn
  lambda_source_dir                    = "${path.root}/../functions/chat"
  frontend_bucket_id                   = module.storage.frontend_bucket_name
  frontend_bucket_arn                  = module.storage.frontend_bucket_arn
  frontend_bucket_regional_domain_name = module.storage.frontend_bucket_regional_domain_name
  # CORS origin is set automatically from the CloudFront domain inside the module
}

# -----------------------------------------------------------------------------
# Alerting Module - SNS alerts
# -----------------------------------------------------------------------------
module "alerting" {
  source = "./modules/alerting"

  project_name = var.project_name
  environment  = var.environment
  alert_email  = var.alert_email
}

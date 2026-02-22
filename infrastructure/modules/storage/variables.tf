variable "project_name" {
  description = "Name of the project, used as a prefix for resource names"
  type        = string
}

variable "environment" {
  description = "Deployment environment (dev, staging, prod)"
  type        = string
}

variable "unique_bucket_suffix" {
  description = "Append a random suffix to S3 bucket names for global uniqueness"
  type        = bool
  default     = false
}

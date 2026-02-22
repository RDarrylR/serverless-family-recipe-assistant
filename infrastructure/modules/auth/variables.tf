variable "project_name" {
  description = "Name of the project, used as a prefix for resource names"
  type        = string
}

variable "environment" {
  description = "Deployment environment (dev, staging, prod)"
  type        = string
}

variable "callback_urls" {
  description = "List of allowed callback URLs for the Cognito app client"
  type        = list(string)
}

variable "allow_self_signup" {
  description = "Allow users to sign themselves up (false = admin must create users)"
  type        = bool
  default     = false
}

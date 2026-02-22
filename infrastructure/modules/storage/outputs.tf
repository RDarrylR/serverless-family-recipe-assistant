output "recipe_bucket_arn" {
  description = "ARN of the recipe storage S3 bucket"
  value       = aws_s3_bucket.recipes.arn
}

output "recipe_bucket_name" {
  description = "Name of the recipe storage S3 bucket"
  value       = aws_s3_bucket.recipes.bucket
}

output "recipe_bucket_id" {
  description = "ID of the recipe storage S3 bucket"
  value       = aws_s3_bucket.recipes.id
}

output "frontend_bucket_arn" {
  description = "ARN of the frontend S3 bucket"
  value       = aws_s3_bucket.frontend.arn
}

output "frontend_bucket_name" {
  description = "Name of the frontend S3 bucket"
  value       = aws_s3_bucket.frontend.bucket
}

output "frontend_bucket_regional_domain_name" {
  description = "Regional domain name of the frontend S3 bucket (for CloudFront origin)"
  value       = aws_s3_bucket.frontend.bucket_regional_domain_name
}

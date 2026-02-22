data "aws_caller_identity" "current" {}
data "aws_region" "current" {}

# -----------------------------------------------------------------------------
# IAM Role for Bedrock Knowledge Base
# -----------------------------------------------------------------------------
resource "aws_iam_role" "kb_execution" {
  name = "${var.project_name}-${var.environment}-kb-execution"

  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Effect = "Allow"
        Principal = {
          Service = "bedrock.amazonaws.com"
        }
        Action = "sts:AssumeRole"
        Condition = {
          StringEquals = {
            "aws:SourceAccount" = data.aws_caller_identity.current.account_id
          }
        }
      }
    ]
  })

  tags = {
    Name = "${var.project_name}-${var.environment}-kb-execution"
  }
}

resource "aws_iam_role_policy" "kb_s3_read" {
  name = "${var.project_name}-${var.environment}-kb-s3-read"
  role = aws_iam_role.kb_execution.id

  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Effect = "Allow"
        Action = [
          "s3:GetObject",
          "s3:ListBucket"
        ]
        Resource = [
          var.recipe_bucket_arn,
          "${var.recipe_bucket_arn}/*"
        ]
      }
    ]
  })
}

resource "aws_iam_role_policy" "kb_s3_vectors" {
  name = "${var.project_name}-${var.environment}-kb-s3-vectors"
  role = aws_iam_role.kb_execution.id

  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Effect = "Allow"
        Action = [
          "s3vectors:PutVectors",
          "s3vectors:GetVectors",
          "s3vectors:DeleteVectors",
          "s3vectors:QueryVectors",
          "s3vectors:ListIndexes",
          "s3vectors:DescribeIndex",
          "s3vectors:DescribeVectorBucket"
        ]
        Resource = [
          aws_s3vectors_vector_bucket.recipes.vector_bucket_arn,
          "${aws_s3vectors_vector_bucket.recipes.vector_bucket_arn}/*"
        ]
      }
    ]
  })
}

resource "aws_iam_role_policy" "kb_model_invoke" {
  name = "${var.project_name}-${var.environment}-kb-model-invoke"
  role = aws_iam_role.kb_execution.id

  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Effect = "Allow"
        Action = [
          "bedrock:InvokeModel"
        ]
        Resource = [
          "arn:aws:bedrock:${data.aws_region.current.id}::foundation-model/${var.embedding_model_id}"
        ]
      }
    ]
  })
}

# -----------------------------------------------------------------------------
# S3 Vectors - Vector Bucket and Index
# -----------------------------------------------------------------------------
resource "aws_s3vectors_vector_bucket" "recipes" {
  vector_bucket_name = "${var.project_name}-${var.environment}-vectors"

  lifecycle {
    prevent_destroy = true
  }

  tags = {
    Name = "${var.project_name}-${var.environment}-vectors"
  }
}

resource "aws_s3vectors_index" "recipes" {
  index_name         = "${var.project_name}-${var.environment}-recipe-index"
  vector_bucket_name = aws_s3vectors_vector_bucket.recipes.vector_bucket_name

  data_type       = "float32"
  dimension       = 1024
  distance_metric = "cosine"

  metadata_configuration {
    non_filterable_metadata_keys = [
      "AMAZON_BEDROCK_TEXT",
      "AMAZON_BEDROCK_METADATA",
    ]
  }

  tags = {
    Name = "${var.project_name}-${var.environment}-recipe-index"
  }
}

# -----------------------------------------------------------------------------
# Bedrock Knowledge Base with S3 Vectors storage
# -----------------------------------------------------------------------------
resource "aws_bedrockagent_knowledge_base" "recipes" {
  name     = "${var.project_name}-recipes-kb"
  role_arn = aws_iam_role.kb_execution.arn

  knowledge_base_configuration {
    type = "VECTOR"
    vector_knowledge_base_configuration {
      embedding_model_arn = "arn:aws:bedrock:${data.aws_region.current.id}::foundation-model/${var.embedding_model_id}"
      embedding_model_configuration {
        bedrock_embedding_model_configuration {
          dimensions          = 1024
          embedding_data_type = "FLOAT32"
        }
      }
    }
  }

  storage_configuration {
    type = "S3_VECTORS"
    s3_vectors_configuration {
      index_arn = aws_s3vectors_index.recipes.index_arn
    }
  }

}

# -----------------------------------------------------------------------------
# Bedrock Knowledge Base Data Source - S3 with semantic chunking
# -----------------------------------------------------------------------------
resource "aws_bedrockagent_data_source" "recipes" {
  name              = "${var.project_name}-recipes-datasource"
  knowledge_base_id = aws_bedrockagent_knowledge_base.recipes.id

  data_source_configuration {
    type = "S3"

    s3_configuration {
      bucket_arn = var.recipe_bucket_arn
    }
  }

  data_deletion_policy = "RETAIN"

  vector_ingestion_configuration {
    chunking_configuration {
      chunking_strategy = "SEMANTIC"

      semantic_chunking_configuration {
        breakpoint_percentile_threshold = 95
        buffer_size                     = 1
        max_token                       = 300
      }
    }
  }
}

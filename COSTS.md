# Cost Breakdown

Real-world AWS costs for the Family Recipe System. Data pulled from AWS Cost Explorer and CloudWatch metrics.

## Snapshot: Feb 1-16, 2026 (half month, dev usage)

### Usage

| Metric | Value |
|--------|-------|
| Bedrock model invocations | 25,809 |
| Input tokens (LLM + embeddings) | 6,678,037 |
| Output tokens | 706,292 |
| AgentCore vCPU-hours | ~6 |
| S3 stored objects | ~620 recipe markdown files + frontend assets |
| Knowledge Base queries | ~200 (via search_recipes tool) |
| Cognito authenticated users | 1 |

### Costs by Service

| Service | Cost | Notes |
|---------|------|-------|
| **Amazon Bedrock (LLM)** | $0.00 | Free tier - Nova Pro, Titan Embed V2 |
| **Amazon Bedrock AgentCore** | $0.06 | Consumption-based vCPU + memory |
| **S3 (storage + vectors)** | $0.02 | Recipes, frontend, S3 Vectors embeddings |
| **CloudFront** | $0.00 | Free tier (1TB transfer/month) |
| **Lambda** | $0.00 | Free tier (1M requests/month) |
| **WAF** | $0.00 | Within free tier for dev usage |
| **Cognito** | $0.00 | Free tier (< 50,000 MAU) |
| **CloudWatch + X-Ray** | $0.00 | Free tier covers logs, metrics, traces |
| **Project total** | **~$0.08** | Half month |

This project provisions **zero compute resources** - no EC2 instances, no ECS tasks, no ECR repositories. The architecture is fully serverless and managed. Every service has either a generous free tier or pay-per-use pricing with no idle cost.

### What Terraform Provisions

| Resource | Service | Idle Cost |
|----------|---------|-----------|
| Recipe markdown storage | S3 | Pennies/month |
| Frontend static hosting | S3 | Pennies/month |
| Vector embeddings | S3 Vectors | $0 (pay-per-query) |
| Knowledge Base | Bedrock | $0 (pay-per-query) |
| User authentication | Cognito | $0 (free tier: 50K MAU) |
| CloudFront distribution | CloudFront | $0 (free tier: 1TB/month) |
| Lambda Function URL | Lambda | $0 (free tier: 1M requests/month) |
| WAF web ACL | WAF | ~$5/month base + $0.60/M requests |
| Alert notifications | SNS | ~$0 |

Total idle cost of provisioned infrastructure: **~$5/month with WAF** (WAF has a small fixed cost; all other resources are effectively $0 at idle).

## Why So Cheap?

### S3 Vectors - pay-per-query vector storage

Traditional RAG setups use OpenSearch Serverless (~$350/month minimum for 2 OCUs). S3 Vectors provides the same semantic search with **zero idle cost** - you only pay per query.

| Vector Store | Monthly Cost (dev) | Monthly Cost (prod, ~10K queries) |
|-------------|-------------------|----------------------------------|
| OpenSearch Serverless | ~$350 | ~$350+ |
| S3 Vectors | ~$0.00 | ~$0.40 |

S3 Vectors pricing: $0.00004/query + $0.0006/GB-month storage.

### AgentCore - consumption-based runtime

AgentCore is a fully managed serverless runtime. You deploy Python code and AgentCore handles containerization, compute, scaling, and networking. There are no EC2 instances or ECS tasks to provision or manage - AgentCore charges only for vCPU-seconds and memory-seconds while handling requests. Cold starts are absorbed by the platform.

| AgentCore Pricing | Rate |
|-------------------|------|
| vCPU-second | $0.0000342 |
| GB-second (memory) | $0.0000036 |
| Idle | $0.00 |

At ~6 vCPU-hours for the half month: **$0.06**.

### Bedrock LLM - free tier is generous

Nova Pro free tier (per month): 50K input token requests, 300K output tokens. Titan Embed V2 has its own free tier. Our dev usage stays well within these limits.

| Model | Input (per 1M tokens) | Output (per 1M tokens) |
|-------|----------------------|----------------------|
| Nova Pro | $0.80 | $3.20 |
| Nova Lite | $0.06 | $0.24 |
| Claude Sonnet 4 | $3.00 | $15.00 |
| Claude Haiku 3.5 | $0.80 | $4.00 |
| Titan Embed V2 | $0.02 | - |

### Cognito - free for small scale

50,000 monthly active users free. We have 1 user.

## Projected Costs at Scale

Estimates for a production deployment with real usage.

### Light usage (1 user, ~50 queries/day)

| Service | Monthly Est. |
|---------|-------------|
| Bedrock LLM (Nova Pro, ~1.5M tokens) | ~$2.00 |
| AgentCore | ~$0.50 |
| S3 Vectors (~1,500 KB queries) | ~$0.06 |
| S3 storage | ~$0.05 |
| Cognito | $0.00 |
| CloudFront + WAF | ~$6.00 |
| KMS + Route 53 + overhead | ~$3.00 |
| **Total** | **~$11.50/month** |

### Medium usage (10 users, ~500 queries/day)

| Service | Monthly Est. |
|---------|-------------|
| Bedrock LLM (Nova Pro, ~15M tokens) | ~$20.00 |
| AgentCore | ~$5.00 |
| S3 Vectors (~15,000 KB queries) | ~$0.60 |
| S3 storage | ~$0.10 |
| Cognito | $0.00 |
| CloudFront + WAF | ~$10.00 |
| KMS + Route 53 + overhead | ~$3.00 |
| **Total** | **~$39/month** |

### Heavy usage (100 users, ~5,000 queries/day, Claude Sonnet 4)

| Service | Monthly Est. |
|---------|-------------|
| Bedrock LLM (Claude Sonnet 4, ~150M tokens) | ~$900.00 |
| AgentCore | ~$50.00 |
| S3 Vectors (~150,000 KB queries) | ~$6.00 |
| Cognito | $0.00 |
| CloudFront + WAF | ~$15.00 |
| Monitoring (Managed Grafana) | ~$9.00 |
| Overhead | ~$5.00 |
| **Total** | **~$985/month** |

_Model choice is the dominant cost factor at scale. Switching from Claude Sonnet 4 to Nova Pro at the same volume drops the LLM cost from ~$900 to ~$80._

## Cost Optimization Levers

1. **Model selection** - Nova Lite ($0.06/M input) vs Claude Sonnet 4 ($3.00/M input) is a 50x difference. Use cheaper models for simple queries, reserve expensive models for complex reasoning.
2. **Prompt caching** - Bedrock supports prompt caching for repeated system prompts and tool definitions. Can reduce input token costs by up to 90% for the cached portion.
3. **S3 Vectors over OpenSearch** - saves ~$350/month at any scale.
4. **AgentCore over self-managed** - no idle compute costs. An equivalent ECS Fargate setup would cost ~$30-50/month minimum even with zero traffic.
5. **KB chunk optimization** - fewer, better-targeted KB retrievals means fewer embedding queries and less context stuffed into LLM prompts.

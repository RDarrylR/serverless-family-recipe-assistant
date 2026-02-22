#!/usr/bin/env python3
"""Upload processed recipe markdown files to S3 and trigger Knowledge Base ingestion."""

import hashlib
import logging
import os
import sys
import time
from pathlib import Path

import boto3

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
)
logger = logging.getLogger(__name__)

# Configuration
PROCESSED_DIR = Path(os.environ.get("PROCESSED_DIR", "data/processed/"))
RECIPE_BUCKET = os.environ.get("RECIPE_BUCKET", "")
KB_ID = os.environ.get("BEDROCK_KB_ID", "")
DATA_SOURCE_ID = os.environ.get("BEDROCK_DATA_SOURCE_ID", "")
AWS_REGION = os.environ.get("AWS_REGION", "us-east-1")
AWS_PROFILE = os.environ.get("AWS_PROFILE")
S3_PREFIX = "recipes/"

session = (
    boto3.Session(profile_name=AWS_PROFILE, region_name=AWS_REGION)
    if AWS_PROFILE
    else boto3.Session(region_name=AWS_REGION)
)
s3 = session.client("s3")
bedrock_agent = session.client("bedrock-agent")


def file_md5(filepath: Path) -> str:
    """Calculate MD5 hash of a file (matches S3 ETag for simple uploads)."""
    h = hashlib.md5()
    with open(filepath, "rb") as f:
        for chunk in iter(lambda: f.read(8192), b""):
            h.update(chunk)
    return h.hexdigest()


def get_s3_etags() -> dict[str, str]:
    """Get ETags for all objects in the S3 recipes prefix."""
    etags = {}
    paginator = s3.get_paginator("list_objects_v2")
    for page in paginator.paginate(Bucket=RECIPE_BUCKET, Prefix=S3_PREFIX):
        for obj in page.get("Contents", []):
            # ETag has quotes around it
            etags[obj["Key"]] = obj["ETag"].strip('"')
    return etags


def sync_files() -> int:
    """Upload new/changed markdown files to S3. Returns count of files uploaded."""
    if not RECIPE_BUCKET:
        logger.error("RECIPE_BUCKET not set. Run 'terraform output' and set in .env")
        sys.exit(1)

    if not PROCESSED_DIR.exists():
        logger.error(f"Processed directory does not exist: {PROCESSED_DIR}")
        logger.error("Run 'make preprocess' first.")
        sys.exit(1)

    local_files = sorted(PROCESSED_DIR.glob("*.md"))
    if not local_files:
        logger.warning(f"No markdown files found in {PROCESSED_DIR}")
        return 0

    logger.info(f"Found {len(local_files)} local markdown files")

    # Get existing S3 objects
    s3_etags = get_s3_etags()
    logger.info(f"Found {len(s3_etags)} existing files in S3")

    uploaded = 0
    for filepath in local_files:
        s3_key = S3_PREFIX + filepath.name
        local_md5 = file_md5(filepath)

        if s3_key in s3_etags and s3_etags[s3_key] == local_md5:
            continue

        logger.info(f"  Uploading: {filepath.name}")
        s3.upload_file(
            str(filepath),
            RECIPE_BUCKET,
            s3_key,
            ExtraArgs={"ContentType": "text/markdown"},
        )
        uploaded += 1

    logger.info(f"Uploaded {uploaded} files to s3://{RECIPE_BUCKET}/{S3_PREFIX}")
    return uploaded


def trigger_ingestion():
    """Start a KB ingestion job and wait for completion."""
    if not KB_ID or not DATA_SOURCE_ID:
        logger.error("BEDROCK_KB_ID and BEDROCK_DATA_SOURCE_ID must be set.")
        sys.exit(1)

    logger.info(f"Starting ingestion job for KB {KB_ID}, data source {DATA_SOURCE_ID}")

    response = bedrock_agent.start_ingestion_job(
        knowledgeBaseId=KB_ID,
        dataSourceId=DATA_SOURCE_ID,
    )

    job_id = response["ingestionJob"]["ingestionJobId"]
    logger.info(f"Ingestion job started: {job_id}")

    # Poll for completion
    while True:
        status_response = bedrock_agent.get_ingestion_job(
            knowledgeBaseId=KB_ID,
            dataSourceId=DATA_SOURCE_ID,
            ingestionJobId=job_id,
        )
        job = status_response["ingestionJob"]
        status = job["status"]

        if status == "COMPLETE":
            stats = job.get("statistics", {})
            logger.info("Ingestion complete!")
            logger.info(f"  Documents scanned: {stats.get('numberOfDocumentsScanned', 'N/A')}")
            logger.info(f"  Documents indexed: {stats.get('numberOfNewDocumentsIndexed', 'N/A')}")
            logger.info(f"  Documents modified: {stats.get('numberOfModifiedDocumentsIndexed', 'N/A')}")
            logger.info(f"  Documents failed: {stats.get('numberOfDocumentsFailed', 'N/A')}")
            break
        elif status == "FAILED":
            logger.error(f"Ingestion failed: {job.get('failureReasons', 'Unknown')}")
            sys.exit(1)
        else:
            logger.info(f"  Status: {status}...")
            time.sleep(10)


def main():
    uploaded = sync_files()

    if uploaded > 0:
        trigger_ingestion()
    else:
        logger.info("No new files to upload. Skipping ingestion.")
        logger.info("Use --force-ingest to trigger ingestion anyway.")
        if "--force-ingest" in sys.argv:
            trigger_ingestion()


if __name__ == "__main__":
    main()
